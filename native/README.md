# CreceRank Native

React Native shell that loads [https://app.crecerank.com](https://app.crecerank.com) in a full-screen WebView on iOS, Android, macOS, and Windows.

## Prerequisites

- Node.js >= 20
- npm
- **iOS**: Xcode, CocoaPods (`bundle exec pod install` in `ios/` on first setup)
- **Android**: Android Studio, SDK, emulator or device
- **macOS**: Xcode, CocoaPods (`pod install --project-directory=macos` on first setup)
- **Windows**: Visual Studio 2022 with the “Desktop development with C++” and UWP workloads (run on Windows only)

## Install

```sh
npm install
```

If you use `react-native-windows` / `react-native-macos` together with the default React version, you may need:

```sh
npm install --legacy-peer-deps
```

## Start Metro

**Required for Debug builds.** In one terminal (keep it running):

```sh
npm start
```

If the macOS window is blank, Metro is usually not running. Start it, then reload the app in Xcode (**⌘R**) or use the dev menu (**⌘D** → Reload).

## Run the app

### iOS

```sh
npm run ios
```

First time (or after native dep changes):

```sh
cd ios && bundle exec pod install && cd ..
```

### Android

```sh
npm run android
```

Package name (Play Store): **`com.crecerank.app`**. Guía de publicación: [`docs/PLAY_STORE.md`](../docs/PLAY_STORE.md).

Primera vez: Android Studio + SDK. Para release firmado, creá el keystore según la guía y ejecutá `./gradlew bundleRelease` en `android/`.

### macOS

```sh
pod install --project-directory=macos
npm run macos
```

Open **`macos/CreceRankNative.xcworkspace`** in Xcode (Debug). The WebView loads:

- **Debug:** `http://localhost:5173/?crece_native=macos` (Vite dev server)
- **Release / Archive:** `https://app.crecerank.com/?crece_native=macos`

### Local dev (macOS app + frontend)

Three processes:

```sh
# Terminal 1 — API (optional for login)
cd .. && source venv/bin/activate && uvicorn app.main:app --reload --port 8000

# Terminal 2 — SPA
cd ../frontend && npm run dev

# Terminal 3 — Metro (RN shell, port 8081)
cd native && npm start
```

Then **Run** in Xcode (scheme `CreceRankNative-macOS`, **Debug**).

If `npm start` says port 8081 in use, Metro is already running — use it or run `lsof -ti :8081 | xargs kill`.

**Browser-only test** (same macOS UI rules): open `http://localhost:5173/?crece_native=macos` — login should hide Google and billing should point to the web.

### App Store (macOS)

The Mac app uses email login only (no Google OAuth) and opens **app.crecerank.com** for subscriptions (no in-app Polar checkout). See `frontend/src/utils/macosApp.js` and `native/config/appUrl.ts`.

### Windows

From a Windows machine with the RN Windows toolchain installed:

```sh
npm run windows
```

Or:

```sh
npx @react-native-community/cli run-windows
```

## Test

```sh
npm test
```

## Versions

- React Native `0.81.2`
- `react-native-windows` `0.81.22`
- `react-native-macos` (matched to RN 0.81.x, see `package.json`)
- `react-native-webview` (see `package.json`)
