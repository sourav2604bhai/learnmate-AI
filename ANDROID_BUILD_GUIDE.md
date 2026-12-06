# LearnMate AI 2.0 — Native Android Build Guide

## 1. Project Overview
The native Android client lives in `android/` and is built with:
- **Language:** Kotlin 2.0.21
- **UI:** Jetpack Compose + Material 3 (`compose-bom:2024.10.01`)
- **Networking:** Retrofit 2.11 + OkHttp 4.12 + Gson (`Authorization: Bearer <token>`)
- **Persistence:** Jetpack DataStore Preferences (`TokenStore.kt`)
- **SDK Targets:** `minSdk = 26`, `compileSdk = 35`, `targetSdk = 35`, Java 17

---

## 2. Build Environment Requirements
- **Android Studio** (Ladybug 2024.2+ or newer)
- **JDK 17**
- **Android SDK 35** & Build-Tools 35.0.0
- **Gradle 8.9** (configured in `android/gradle/wrapper/gradle-wrapper.properties`)

---

## 3. Building the Debug APK

### Option A: Android Studio (Recommended)
1. Open the `android/` folder in Android Studio.
2. Allow Gradle sync to download dependencies.
3. Select **Build > Build Bundle(s) / APK(s) > Build APK(s)**.
4. Locate the generated APK at `android/app/build/outputs/apk/debug/app-debug.apk`.

### Option B: Command Line
```powershell
cd android
.\gradlew assembleDebug
```

---

## 4. Connecting to the Shared FastAPI Backend

1. Start the FastAPI backend on your host machine:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
   ```
2. **Android Emulator:** Uses the built-in `DEFAULT_BASE_URL` (`http://10.0.2.2:8000/`), which maps to host `127.0.0.1:8000`.
3. **Physical Android Device:**
   - Ensure phone and PC are on the same Wi-Fi network.
   - Find your PC's LAN IP (`ipconfig`), e.g. `192.168.1.42`.
   - On the app's **Login** or **Settings** screen, update the Server URL to `http://192.168.1.42:8000/`.
   - `android:usesCleartextTraffic="true"` is enabled in `AndroidManifest.xml` for local HTTP development.
