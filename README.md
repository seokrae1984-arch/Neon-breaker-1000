# NEON BREAKER 1000 — Android (WebView + AdMob)

`downloads/neon_breaker_1000_bug_free_edition.html` 게임을 안드로이드 앱으로 감싼 프로젝트입니다.
게임 파일은 앱 안에 그대로 들어 있고, 인터넷 없이도 동작합니다(Tailwind·폰트 내장). 광고만 네트워크를 씁니다.

| 항목 | 값 |
| --- | --- |
| applicationId | `com.seokrae.neonbreaker1000` |
| versionName / versionCode | 1.0.5 / 6 |
| compileSdk / targetSdk / minSdk | 36 / 36 / 24 (Android 7.0+) |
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
python3 tools/verify_exit_and_back.py      # EXIT GAME 버튼 + 안드로이드 뒤로가기 연동
python3 tools/verify_hud_width.py          # 상단 HUD가 좁은 화면에서 잘리지 않는지
python3 tools/verify_lives_hud.py          # ❤️ ×N 목숨 배지
python3 tools/verify_ball_brick_collision.py  # 도트 보너스 공-벽돌 충돌(터널링) 방지
python3 tools/verify_render_perf.py        # 발열 최적화: shadowBlur 0건, 60fps 상한, 유휴 렌더, 파티클 상한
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

**이 프로젝트는 로컬 Gradle 빌드로 실제 컴파일·패키징까지 검증했습니다** (JDK 17.0.21 + Android SDK 36 + Gradle 8.9).

| 산출물 | 크기 | SHA-256 |
| --- | --- | --- |
| `app-debug.apk` (서명됨, 폰에 바로 설치) — `1.0.5 / vc6` | 7,189,930 B (6.9 MB) | `3513f370b2b528a73b9d959ed3d5481ed690c2a26dbdd587cd31c7acfa32a487` |
| `app-release.aab` (서명됨, R8 적용) — `1.0.5 / vc6` | 4,353,478 B (4.2 MB) | `d00c320a10e340506d29279e9d2856f7e8d91aba4c0c7608e5800e8774e5d449` |

확인한 항목:

- `aapt dump badging`: package `com.seokrae.neonbreaker1000`, versionCode 6 / versionName 1.0.5, minSdk 24,
  targetSdk 36(Android 16), launcher activity `MainActivity`, label `NEON BREAKER 1000`
- APK 안에 `assets/index.html`, `js/tailwind.min.js`, `css/fonts.css`, 폰트 4종이 모두 포함됨
- `apksigner verify`: debug 인증서로 서명됨
- AAB: 업로드 키스토어로 서명됨, `jarsigner -verify` → `jar verified.` (인증서 만료 2054-04-16)
- APK·AAB 모두 같은 `assets/index.html`(168,849 B, sha256 `1fa4875f…`)을 담고 있고 `shadowBlur` 0건
- R8(코드·리소스 축소) release 빌드 통과

## 7. 발열 최적화 (1.0.3)

사용자 폰에서 발열이 보고되어 넣은 변경입니다. 네온 비주얼은 유지하면서 GPU 작업을 줄였습니다.

- **`ctx.shadowBlur` 전면 제거(0건)** — 벽돌·공·패들·캡슐·실드·메테오·파티클·플로팅 텍스트·안내 문구의
  가우시안 블러를 반투명 굵은 stroke / 2겹 원/사각형 / 오프셋 텍스트로 대체했습니다.
- **60fps 상한** — 120Hz 화면에서 초당 120번 그리던 것을 `1000/60ms` 간격으로 제한했습니다.
- **정지 화면 절전** — `MENU`·`PAUSED`·`STAGE_CLEAR`·`GAME_OVER` 에서는 상태가 바뀔 때 1회만 그리고
  이후 250ms(4fps) 저주기로만 갱신합니다. `document.hidden` 이면 update·render 를 모두 멈춥니다.
- **풀 상한** — `particles` 80개, `shockwaves` 12개. 27구 공이 도트 벽을 한 번에 깨도 부하가 폭증하지 않습니다.
- **해상도 배율** — `dpr` 상한을 2 → 1.5 로 낮춰 3x 기기에서 픽셀 연산량을 약 34% 줄였습니다.

## 8. 난이도 곡선과 그랜드 피날레 (1.0.5)

"1단계부터 너무 어렵다"는 테스터 피드백에 맞춰 난이도를 다시 그었습니다.

- **`DIFFICULTY_CURVE`** — `[스테이지, 공 속도, 가속도/초, 최대 배속, 패들 폭, 아이템 드랍률]` 앵커 18개를
  스테이지 단위로 선형 보간합니다. 섹터는 이제 스테이지 선택 화면의 구간 이름만 담당합니다.
- **1~10단계(무난한 입문)** — 공 250 → 270px/s(1.0.4는 325), 패들 29%(24.5%), 드랍 35%(29%),
  첫 기하 벽 5줄·도트 벽 10줄(14줄). 첫 5스테이지는 고양이·강아지 실루엣과 도트라 벽 자체가 얇습니다.
- **11~949단계(점진 상승)** — 한 스테이지당 공 속도 최대 1.5px/s, 패들 최대 0.05%p씩만 움직입니다.
  500스테이지 500px/s·패들 20.7%, 900스테이지 726px/s·16%.
- **950~1,000단계(엔드게임)** — 949→950에서 공 800→850px/s로 꺾이고, 1,000스테이지 1,080px/s(최대 배속 2.2배),
  패들 11.5%, 가속 24/s. 벽돌 기본 HP도 950부터 +2(9 → 최대 16), 기하 16줄·도트 24줄.
- **그랜드 피날레** — 1,000스테이지를 깨면 일반 클리어 카드 대신 `#finaleModal`이 뜹니다.
  `🏆 GRAND FINALE · ALL 1,000 STAGES CLEARED!` + 최종 점수 + 그랜드 보너스(+250,000 PT 포함) + 총 PT,
  캔버스 네온 폭죽(파티클 20개/0.25초, 기존 상한 80개 안에서), Web Audio 팡파르(`sfx.grandFinale()`),
  `PLAY AGAIN (STAGE 1)` / `STAGE SELECT` 버튼. 1,001스테이지로 넘어가는 경로는 없습니다
  (`resolveStageClear()`가 1,000 이상이면 `nextStage: null`).
- **검증** — `tools/verify_difficulty_105.py`가 `getStageDifficulty(1/10/11/500/949/950/1000)` 수치와
  1~1,000 전 구간 단조 증가(점프 없음)를 확인하고, 가짜 DOM에서 `showGrandFinale()`를 실제로 실행해
  상태 전환·카드 표시·보너스 문구·폭죽 상한(80/12)·`PLAY AGAIN` 복귀까지 확인합니다.

## 9. 스테이지 모양 다양화 (1.0.4)

퀘스트 벽돌이 직사각형 위주로 단조롭다는 요청에 맞춰 1~1,000 스테이지를 다시 짰습니다.

- **24가지 실루엣** — 고양이(CAT)·강아지(DOG)·물병(BOTTLE)·별(STAR)·인형(DOLL)·로켓·하트·왕관·나비·물고기·사과·우산·나무·유령·초승달·번개·트로피·보석·스마일·인베이더·꽃·버섯·아이스크림·돛단배.
  `'#'`은 일반 벽돌, `'@'`는 강조 벽돌(HP +1, 네온 핑크)로 눈·코·병뚜껑·목줄이 드러납니다.
- **스테이지 배분(결정적)** — 3스테이지와 5의 배수는 도트 보너스, `stage % 5 ∈ {1,2,4}`는 실루엣, `% 5 == 3`은 기존 기하 패턴(DIAMOND·PYRAMID·WAVE·SPIRAL 등 10종)이 5스테이지 간격으로 돌아갑니다.
- **초반 배치** — 1 CAT, 2 DOG, 4 BOTTLE, 6 STAR, 7 DOLL, 9 ROCKET, 11 HEART, 12 CROWN. 첫 25스테이지는 컴팩트(8~9줄) 마스크만 씁니다.
- **줄 수 성장** — 기하 5→16줄(8스테이지 6줄, 38스테이지 8줄, 898스테이지 16줄), 실루엣 9→15~16줄(받침대 포함), 도트 14→24줄. 650스테이지부터 받침 양끝에 방어용 `unbreakable` 벽돌 2개가 붙습니다.
- **후반 난이도** — 900스테이지 기준 공 속도 994px/s(1스테이지 325), 패들 12%(24%), 평균 벽돌 HP 8.3(1.7), 최대 HP 16. `getStageDifficulty`에 751~1000 구간 추가 가속(`lateT`)을 넣었습니다.
- **검증** — `tools/verify_stage_shapes.py`가 1~1,000 전 구간을 320×520 / 390×660 / 412×780 세 화면 크기에서 돌려 깰 수 있는 벽돌 1개 이상, 겹침 0, 화면 이탈 0, 패들 위 여백 78px 이상, 벽돌 최소 8px을 확인합니다. 미리보기는 `tools/render_stage_preview.py`.

## 10. 알려진 제약

- 전면광고는 **캐시된 광고가 없으면 건너뜁니다.** 네트워크가 없거나 광고 재고가 없어도 게임은 항상 이어집니다.
- 배너는 화면 하단 고정이며 게임 화면과 겹치지 않습니다(세로 모드 기준 약 50~60dp 차지).
- 저장 데이터(localStorage)는 앱 삭제 시 사라집니다. 기기 백업/이전에는 포함됩니다.
