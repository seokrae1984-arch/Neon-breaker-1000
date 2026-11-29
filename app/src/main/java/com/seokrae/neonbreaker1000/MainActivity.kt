package com.seokrae.neonbreaker1000

import android.annotation.SuppressLint
import android.graphics.Color
import android.media.AudioManager
import android.os.Build
import android.os.Bundle
import android.util.Log
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.webkit.JavascriptInterface
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.widget.FrameLayout
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.webkit.WebViewAssetLoader
import androidx.webkit.WebViewClientCompat
import com.google.android.gms.ads.AdError
import com.google.android.gms.ads.AdRequest
import com.google.android.gms.ads.AdSize
import com.google.android.gms.ads.AdView
import com.google.android.gms.ads.FullScreenContentCallback
import com.google.android.gms.ads.LoadAdError
import com.google.android.gms.ads.MobileAds
import com.google.android.gms.ads.interstitial.InterstitialAd
import com.google.android.gms.ads.interstitial.InterstitialAdLoadCallback

/**
 * NEON BREAKER 1000 — single-screen WebView host.
 *
 * The whole game is bundled in `assets/` and served through [WebViewAssetLoader] on a real
 * https origin, which keeps `localStorage` (stage unlocks, best score) working reliably —
 * unlike a `file://` page, where some WebView builds block DOM storage.
 *
 * Ads:
 *  - Bottom anchored banner ([AdView] below the WebView, never overlapping the game).
 *  - Interstitials driven by the page: `window.AndroidAdMob.showInterstitial(placement, cb)`.
 *    Every path (shown → dismissed, failed to load, failed to show, no fill, exception)
 *    calls `window.<cb>()` exactly once so the game never stalls on a missing ad.
 *
 * Exit / Back:
 *  - `window.AndroidApp.exitApp()` finishes the task (the page asks for confirmation first).
 *  - The hardware Back key is handed to the page (`window.onAndroidBackPressed()`), which
 *    pauses a running stage, closes a sheet, or raises the "EXIT GAME?" dialog. The activity
 *    only closes itself when the page cannot handle the press.
 */
class MainActivity : ComponentActivity() {

    private lateinit var webView: WebView
    private lateinit var adContainer: FrameLayout

    private var bannerView: AdView? = null
    private var interstitial: InterstitialAd? = null
    private var interstitialLoading = false
    private var interstitialOnScreen = false
    private var adsInitialized = false

    private val gameUrl: String
        get() = "https://${WebViewAssetLoader.DEFAULT_DOMAIN}/assets/index.html"

    private val assetLoader: WebViewAssetLoader by lazy {
        WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this))
            .build()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        // The game plays sound effects; route the hardware volume keys to media volume.
        volumeControlStream = AudioManager.STREAM_MUSIC

        webView = findViewById(R.id.gameWebView)
        adContainer = findViewById(R.id.adContainer)

        applyImmersiveMode()
        keepBannerAboveSystemBars()
        configureWebView()
        webView.loadUrl(gameUrl)

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                dispatchBackToPage()
            }
        })

        MobileAds.initialize(this) {
            adsInitialized = true
            Log.d(TAG, "Mobile Ads SDK initialized")
            loadInterstitial()
            loadBanner()
        }
    }

    // ---------------------------------------------------------------- WebView setup

    @SuppressLint("SetJavaScriptEnabled")
    private fun configureWebView() {
        webView.setBackgroundColor(Color.parseColor("#04060E"))
        webView.overScrollMode = View.OVER_SCROLL_NEVER
        webView.isVerticalScrollBarEnabled = false
        webView.isHorizontalScrollBarEnabled = false
        webView.isLongClickable = false
        webView.setLayerType(View.LAYER_TYPE_HARDWARE, null)

        with(webView.settings) {
            javaScriptEnabled = true          // the game is a JS canvas app
            domStorageEnabled = true          // localStorage: unlocks + best score
            databaseEnabled = true
            mediaPlaybackRequiresUserGesture = false // WebAudio SFX should start on first tap
            cacheMode = WebSettings.LOAD_DEFAULT
            allowFileAccess = false           // assets are served by WebViewAssetLoader
            allowContentAccess = false
            javaScriptCanOpenWindowsAutomatically = false
            setSupportMultipleWindows(false)
            setSupportZoom(false)
            builtInZoomControls = false
            displayZoomControls = false
            useWideViewPort = false           // the page is already responsive
            loadWithOverviewMode = false
            textZoom = 100
            defaultTextEncodingName = "utf-8"
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                safeBrowsingEnabled = true
            }
        }

        webView.webViewClient = object : WebViewClientCompat() {

            override fun shouldInterceptRequest(
                view: WebView,
                request: WebResourceRequest
            ): WebResourceResponse? = assetLoader.shouldInterceptRequest(request.url)

            override fun shouldOverrideUrlLoading(
                view: WebView,
                request: WebResourceRequest
            ): Boolean {
                val url = request.url
                val internal = url.scheme == "https" && url.host == WebViewAssetLoader.DEFAULT_DOMAIN
                if (!internal) Log.w(TAG, "blocked navigation to $url")
                return !internal
            }

            override fun onRenderProcessGone(
                view: WebView?,
                detail: RenderProcessGoneDetail?
            ): Boolean {
                // The WebView renderer died (usually OOM on a low-end device). Rebuilding the
                // activity is cheaper and safer than letting the process crash.
                Log.e(TAG, "WebView renderer gone (crashed=${detail?.didCrash()})")
                if (!isFinishing && !isDestroyed) recreate()
                return true
            }
        }

        // window.AndroidAdMob — the exact object the game probes before calling an interstitial.
        webView.addJavascriptInterface(NeonAdBridge(), "AndroidAdMob")
        // window.AndroidApp — "EXIT GAME" in the Pause / main menu.
        webView.addJavascriptInterface(NeonAppBridge(), "AndroidApp")
    }

    /** Contract used by assets/index.html: `window.AndroidApp.exitApp()`. */
    private inner class NeonAppBridge {

        /** The page asked for termination already ("EXIT GAME?" → EXIT). */
        @JavascriptInterface
        fun exitApp() {
            Log.d(TAG, "exitApp requested by the page")
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                finishAndRemoveTask()
            }
        }
    }

    /**
     * Hardware Back key. The page owns the decision (pause the stage, close a sheet, ask
     * "EXIT GAME?"); the activity only closes itself when the page returns anything but true,
     * which covers the WebView still loading and an older asset without the hook.
     */
    private fun dispatchBackToPage() {
        if (!this::webView.isInitialized) {
            finish()
            return
        }
        webView.evaluateJavascript(BACK_DISPATCH_JS) { raw ->
            val handled = raw?.trim()?.trim('"') == "true"
            if (!handled) finish()
        }
    }

    /** Contract used by assets/index.html: `AndroidAdMob.showInterstitial(placement, callbackName)`. */
    private inner class NeonAdBridge {

        @JavascriptInterface
        fun showInterstitial(placement: String?, callbackName: String?) {
            val callback = callbackName.orEmpty()
            if (!CALLBACK_PATTERN.matches(callback)) {
                Log.w(TAG, "showInterstitial: rejected callback name '$callback'")
                return
            }
            val placementName = placement ?: "unknown"
            runOnUiThread { presentInterstitial(placementName, callback) }
        }

        /** Reserved for a future "hide the banner during gameplay" toggle. */
        @JavascriptInterface
        fun hideBanner() {
            runOnUiThread { adContainer.visibility = View.GONE }
        }

        @JavascriptInterface
        fun showBanner() {
            runOnUiThread { adContainer.visibility = View.VISIBLE }
        }
    }

    // ---------------------------------------------------------------- Ads

    private fun presentInterstitial(placement: String, callbackName: String) {
        Log.d(TAG, "interstitial requested: placement=$placement")

        if (interstitialOnScreen) {
            // Already showing one: don't stack ads, just let the game continue.
            notifyGame(callbackName)
            return
        }

        val ad = interstitial
        if (ad == null) {
            // Nothing cached yet. Never stall the game: continue immediately and preload.
            Log.d(TAG, "no cached interstitial — continuing without an ad")
            notifyGame(callbackName)
            loadInterstitial()
            return
        }

        var callbackDelivered = false

        fun finishAd(reason: String) {
            if (callbackDelivered) return
            callbackDelivered = true
            interstitialOnScreen = false
            interstitial = null
            Log.d(TAG, "interstitial closed ($reason) -> window.$callbackName()")
            notifyGame(callbackName)
            loadInterstitial() // have the next one ready before the next stage transition
        }

        interstitialOnScreen = true
        ad.fullScreenContentCallback = object : FullScreenContentCallback() {

            override fun onAdShowedFullScreenContent() {
                Log.d(TAG, "interstitial displayed: placement=$placement")
            }

            override fun onAdDismissedFullScreenContent() = finishAd("dismissed")

            override fun onAdFailedToShowFullScreenContent(error: AdError) =
                finishAd("failed-to-show code=${error.code} msg=${error.message}")
        }

        runCatching { ad.show(this) }
            .onFailure { finishAd("show-threw ${it.message}") }
    }

    private fun notifyGame(callbackName: String) {
        if (!this::webView.isInitialized) return
        webView.post {
            // Same call the brief specifies: window.<callbackName>()
            webView.evaluateJavascript("window.$callbackName && window.$callbackName();", null)
        }
    }

    private fun loadInterstitial() {
        if (!adsInitialized || interstitialLoading || interstitial != null) return
        interstitialLoading = true
        InterstitialAd.load(
            this,
            getString(R.string.admob_interstitial_unit_id),
            AdRequest.Builder().build(),
            object : InterstitialAdLoadCallback() {
                override fun onAdLoaded(ad: InterstitialAd) {
                    interstitialLoading = false
                    interstitial = ad
                    Log.d(TAG, "interstitial loaded")
                }

                override fun onAdFailedToLoad(error: LoadAdError) {
                    interstitialLoading = false
                    interstitial = null
                    Log.w(TAG, "interstitial load failed: code=${error.code} msg=${error.message}")
                }
            }
        )
    }

    private fun loadBanner() {
        if (bannerView != null) return
        adContainer.post {
            if (isFinishing || isDestroyed) return@post

            val density = resources.displayMetrics.density
            val widthDp = (adContainer.width / density).toInt().coerceAtLeast(320)
            val adSize = AdSize.getCurrentOrientationAnchoredAdaptiveBannerAdSize(this, widthDp)
                ?: AdSize.BANNER

            val adView = AdView(this).apply {
                adUnitId = getString(R.string.admob_banner_unit_id)
                setAdSize(adSize)
            }
            val params = FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.CENTER_HORIZONTAL or Gravity.BOTTOM
            )
            adContainer.addView(adView, params)
            bannerView = adView
            adView.loadAd(AdRequest.Builder().build())
            Log.d(TAG, "banner requested (${adSize.width}x${adSize.height} dp)")
        }
    }

    // ---------------------------------------------------------------- Window / lifecycle

    private fun applyImmersiveMode() {
        WindowCompat.setDecorFitsSystemWindows(window, false)
        val controller = WindowCompat.getInsetsController(window, window.decorView)
        controller.systemBarsBehavior =
            WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        controller.hide(WindowInsetsCompat.Type.systemBars())
    }

    private fun keepBannerAboveSystemBars() {
        ViewCompat.setOnApplyWindowInsetsListener(adContainer) { view, insets ->
            val bars = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
            )
            view.setPadding(0, 0, 0, bars.bottom)
            insets
        }
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) applyImmersiveMode()
    }

    override fun onResume() {
        super.onResume()
        if (this::webView.isInitialized) webView.onResume()
        bannerView?.resume()
        applyImmersiveMode()
    }

    override fun onPause() {
        if (this::webView.isInitialized) webView.onPause()
        bannerView?.pause()
        super.onPause()
    }

    override fun onDestroy() {
        if (this::webView.isInitialized) {
            webView.removeJavascriptInterface("AndroidAdMob")
            webView.removeJavascriptInterface("AndroidApp")
            webView.destroy()
        }
        bannerView?.destroy()
        bannerView = null
        interstitial = null
        super.onDestroy()
    }

    companion object {
        private const val TAG = "NeonBreaker"

        /** Only a plain JS identifier is ever interpolated into evaluateJavascript(). */
        private val CALLBACK_PATTERN = Regex("^[A-Za-z_][A-Za-z0-9_]*$")

        /** Asks the page to handle the Back key; `true` means it did. */
        private const val BACK_DISPATCH_JS =
            "(function(){try{return (typeof window.onAndroidBackPressed === 'function')" +
                " && window.onAndroidBackPressed() === true;}catch(e){return false;}})()"
    }
}
