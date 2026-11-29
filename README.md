# NEON BREAKER 1000 — Android (WebView + AdMob)

`downloads/neon_breaker_1000_bug_free_edition.html` 게임을 안드로이드 앱으로 감싼 프로젝트입니다.
게임 파일은 앱 안에 그대로 들어 있고, 인터넷 없이도 동작합니다(Tailwind·폰트 내장). 광고만 네트워크를 씁니다.

| 항목 | 값 |
| --- | --- |
| applicationId | `com.seokrae.neonbreaker1000` |
| versionName / versionCode | 1.0.0 / 1 |
| compileSdk / targetSdk / minSdk | 35 / 35 / 24 (Android 7.0+) |
| AGP / Gradle / Kotlin / JDK | 8.7.3 / 8.9 / 2.0.21 / 17 |
| 광고 SDK | `com.google.android.gms:play-services-ads:23.6.0` |
| 방향 | 세로 고정(portrait), 전체화면(immersive) |

## 폴더 구성

```
neon_breaker_android/
├─ app/src/main/
│  ├─ assets/
│  │  ├─ index.html              ← 게임 본체(원본에서 CDN만 로컬로 바꾼 버전)
│  │  ├─ js/tailwind.min.js      ← Tailwind CDN 런타임 내장(오프라인)
│  │  ├─ css/fonts.css           ← Orbitron / Rajdhani 로컬 @font-face
│  │  └─ fonts/*.woff2
│  ├─ java/com/seokrae/neonbreaker1000/MainActivity.kt
│  ├─ res/values/strings.xml     ← ★ AdMob ID 3개 (출시 전 여기만 수정)
│  ├─ res/layout/activity_main.xml
│  └─ AndroidManifest.xml
├─ app/build.gradle              ← 서명 설정(환경변수 기반)
├─ app/proguard-rules.pro
├─ .github/workflows/build.yml   ← APK·AAB 자동 빌드
├─ docs/privacy-policy.html      ← 스토어 제출용 개인정보처리방침(한/영)
├─ docs/PLAY_STORE_CHECKLIST.md  ← Play Console 제출 체크리스트
├─ docs/play-store-icon-512.png  ← 스토어 아이콘 512×512
├─ tools/build_index_html.py     ← assets/index.html 재생성 스크립트
└─ tools/gen_icons.py            ← 런처 아이콘 재생성 스크립트
```

## 1. 빌드

### GitHub Actions (권장)
`main` 브랜치에 push하면 `.github/workflows/build.yml`이 자동으로 실행됩니다.

```
./gradlew assembleDebug bundleRelease   # 워크플로우가 실행하는 명령
```

산출물(실행 화면 하단 **Artifacts**에서 내려받기):

| 아티팩트 | 파일 |
| --- | --- |
| `neon-breaker-1000-debug-apk` | `app/build/outputs/apk/debug/app-debug.apk` — 폰에 바로 설치 가능 |
| `neon-breaker-1000-release-aab` | `app/build/outputs/bundle/release/app-release.aab` — Play Console 업로드용 (키스토어 시크릿이 있으면 서명됨) |
| `neon-breaker-1000-release-apk` | `app/build/outputs/apk/release/app-release.apk` — 키스토어 있을 때만 |

> 첫 실행에서 `KEYSTORE_PATH`가 없으면 AAB는 **unsigned**입니다. Play Console은 첫 업로드 시
> "Play 앱 서명"을 쓰면 unsigned AAB도 받아주지만, 이후 업데이트를 위해 릴리스 키스토어를
> 만들어 두는 것을 권장합니다(아래 3번).

### 로컬
Android Studio에서 이 폴더를 열거나:

```bash
# local.properties 에 sdk.dir 필요
echo "sdk.dir=$ANDROID_HOME" > local.properties
./gradlew assembleDebug
```

## 2. AdMob ID 교체 (출시 전 필수)

`app/src/main/res/values/strings.xml`의 3개 값만 바꾸면 됩니다. 현재 값은 **Google 공식 테스트 ID**라서
실제 수익이 발생하지 않습니다.

```xml
<string name="admob_app_id">ca-app-pub-3940256099942544~3347511713</string>
<string name="admob_banner_unit_id">ca-app-pub-3940256099942544/6300978111</string>
<string name="admob_interstitial_unit_id">ca-app-pub-3940256099942544/1033173712</string>
```

광고 지점:
- **배너** — 화면 맨 아래 고정(Adaptive Anchored Banner, WebView와 겹치지 않음)
- **전면광고** — 스테이지 전환(`stage_transition`)과 재시도(`retry_game`) 시. 광고가 없거나 실패하면
  게임을 멈추지 않고 즉시 `window.__onAdClosedCallback()`을 호출해 계속 진행합니다.

## 3. 릴리스 서명 키스토어 (권장)

```bash
keytool -genkeypair -v -keystore release.keystore -alias neonbreaker \
  -keyalg RSA -keysize 2048 -validity 10000
base64 -w0 release.keystore > release.keystore.b64     # macOS: base64 -i release.keystore -o ...
```

GitHub → Settings → Secrets and variables → Actions 에 4개 등록:

| Secret | 내용 |
| --- | --- |
| `ANDROID_KEYSTORE_BASE64` | `release.keystore.b64` 파일 내용 전체 |
| `ANDROID_KEYSTORE_PASSWORD` | 키스토어 비밀번호 |
| `ANDROID_KEY_ALIAS` | `neonbreaker` |
| `ANDROID_KEY_PASSWORD` | 키 비밀번호 |

`release.keystore`와 `.b64` 파일은 절대 커밋하지 마세요(`.gitignore`에 등록되어 있음).

## 4. 게임 원본이 바뀌면

```bash
python3 tools/build_index_html.py    # downloads/...html → assets/index.html 재생성
python3 tools/gen_icons.py           # 아이콘 다시 만들기(선택)

# 검증 (asset과 MainActivity를 읽어서 자체 점검)
python3 tools/verify_exit_and_back.py  # EXIT GAME 버튼 + 안드로이드 뒤로가기 연동
python3 tools/verify_hud_width.py      # 상단 HUD가 좁은 화면에서 잘리지 않는지
python3 tools/verify_lives_hud.py      # ❤️ ×N 목숨 배지
```

`build_index_html.py`가 하는 일은 3가지뿐입니다: CDN → 로컬 파일, HTML 하단 광고 자리 제거(네이티브 배너가 대신함),
WebView용 스타일 몇 줄. 게임 로직은 손대지 않습니다.

## 5. 개인정보처리방침 배포

`docs/privacy-policy.html`을 공개 URL로 올려야 Play Console에 등록할 수 있습니다.

- **GitHub Pages**: 저장소를 public으로 두고 Settings → Pages → Source `Deploy from a branch` → `/docs`
  → URL 예: `https://seokrae1984-arch.github.io/neon-breaker-1000/privacy-policy.html`
  (private 저장소의 Pages는 GitHub Pro 필요)
- 또는 아무 정적 호스팅(Netlify drop, Cloudflare Pages, Notion 공개 페이지)에 올려도 됩니다.

## 6. 검증 상태

**이 프로젝트는 로컬 Gradle 빌드로 실제 컴파일·패키징까지 검증했습니다** (JDK 17.0.21 + Android SDK 35 + Gradle 8.9).

| 산출물 | 크기 | SHA-256 |
| --- | --- | --- |
| `app-debug.apk` (서명됨, 폰에 바로 설치) | 6,693,880 B (6.4 MB) | `f1bc6ef5ce2aa5d92c2cc89131ecb0d435fc178bc4a562be0e43b3af78ff65e1` |
| `app-release.aab` (unsigned, R8 적용) | 3,854,547 B (3.7 MB) | `1e4cd7f7420aec5642a82ce22b2fcc00cc5dc9252e26a58ee4d6acf95843458d` |

확인한 항목:

- `aapt dump badging`: package `com.seokrae.neonbreaker1000`, versionCode 1 / versionName 1.0.0, minSdk 24,
  targetSdk 35, launcher activity `MainActivity`, label `NEON BREAKER 1000`
- APK 안에 `assets/index.html`, `js/tailwind.min.js`, `css/fonts.css`, 폰트 4종이 모두 포함됨
- `apksigner verify`: debug 인증서로 서명됨
- AAB: 서명 엔트리 없음(의도된 unsigned), `base/manifest` + `base/assets` 포함 174 엔트리
- R8(코드·리소스 축소) release 빌드 통과

참고: 이 작업 환경은 메모리가 작아 `-Xmx3072m`에서 R8 중 OOM이 발생했고, `-Xmx2048m`으로 낮춰 성공했습니다
(현재 `gradle.properties` 값). GitHub Actions 러너(7 GB)에서도 그대로 동작합니다.

## 7. 알려진 제약

- 전면광고는 **캐시된 광고가 없으면 건너뜁니다.** 네트워크가 없거나 광고 재고가 없어도 게임은 항상 이어집니다.
- 배너는 화면 하단 고정이며 게임 화면과 겹치지 않습니다(세로 모드 기준 약 50~60dp 차지).
- 저장 데이터(localStorage)는 앱 삭제 시 사라집니다. 기기 백업/이전에는 포함됩니다.
