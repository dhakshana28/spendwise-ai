# Setup, Security & Deployment Guide

## 1. Environment Variables (`backend/.env`)
Copy `backend/.env.example` to `backend/.env` and configure:

| Variable | Development (no cloud creds) | Production |
|---|---|---|
| `APP_ENV` | `development` | `production` |
| `STORAGE_BACKEND` | `local` | `firestore` |
| `ALLOW_DEV_AUTH` | `true` | `false` |
| `FIREBASE_CREDENTIALS_PATH` | *(blank)* | Path to service account JSON (or use ADC) |
| `FIREBASE_PROJECT_ID` | *(blank)* | Your Firebase project ID |
| `GEMINI_API_KEY` | Optional | Required for Gemini explanations |

**Never commit `.env`, `serviceAccountKey.json`, `google-services.json`, or `firebase_options.dart`.**

## 2. Firebase Activation Checklist
1. Select or create a Firebase project (`npx -y firebase-tools@latest projects:list`).
2. Add `firebase.json` and `.firebaserc`.
3. Enable Email/Password Authentication, Cloud Firestore, and Storage (if billing permits).
4. Deploy rules and indexes:
   ```powershell
   npx -y firebase-tools@latest deploy --only firestore:rules,firestore:indexes,storage
   ```
5. Reconcile `firebase/firestore.rules` field lists against final client direct writes and test with `@firebase/rules-unit-testing`.

## 3. Known Limitations
- **Flutter state/networking packages:** In this build environment, Dart's TLS client rejected the sandbox proxy certificate for `pub.dev`. To deliver a fully analyzed and tested app immediately without bypassing security checks, the Flutter frontend uses locally cached `provider` (`6.1.5+1`), `http` (`1.6.0`), and native `Navigator` routing alongside `fl_chart`, `intl`, `flutter_secure_storage`, `shared_preferences`, `file_picker`, `google_fonts`, `path_provider`, `share_plus`, and `uuid`. You may migrate to Riverpod/GoRouter/Dio if desired once running `flutter pub get` online.
- **OCR for scanned statements:** OpenCV preprocessing is implemented; `paddleocr` is optional because Python 3.13 Windows wheels are not always available. Digital PDF and CSV statements work out of the box.
- **Firebase Auth UI:** Login screen supports both local dev auth (when `ALLOW_DEV_AUTH=true`) and pasting a verified Firebase ID token. Integrating `firebase_auth` native sign-in flows requires linking a Firebase project and downloading `google-services.json`.
- **Android Release APK:** Requires `key.properties` signing configuration and online Gradle/Maven resolution when building outside an offline environment.
