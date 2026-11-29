# --- NEON BREAKER 1000 (R8 / ProGuard) ---

# The game calls into the app through window.AndroidAdMob.*; those methods are entered
# from JavaScript (reflection on the Java side), so they must survive shrinking.
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}
-keepclassmembers class com.seokrae.neonbreaker1000.MainActivity$NeonAdBridge {
    public *;
}
-keepattributes JavascriptInterface
-keepattributes *Annotation*

# Keep line numbers so a Play Console crash report stays readable.
-keepattributes SourceFile,LineNumberTable
-renamesourcefileattribute SourceFile

# Google Mobile Ads SDK ships its own consumer rules; nothing extra needed here.
-dontwarn com.google.android.gms.ads.**
