# Render Cloud Deployment Guide — SpendWise AI

Follow these exact steps to run **SpendWise AI** 24/7 in the cloud on **Render + Cloud Firestore**, completely independent of your laptop (works on mobile data & Wi-Fi even when your laptop is switched off).

## 1. Initialize & Push to a Private GitHub Repository

Before pushing, confirm no secrets are tracked:
```powershell
cd C:\Users\ADMIN\Music\SpendWise
git init
git add .
git status   # Confirm .env, google-services.json, *.sqlite3, and secrets/ are NOT listed!
git commit -m "SpendWise AI cloud-ready backend, Flutter app, and Render config"
```

Create a **private** repository on GitHub (e.g., `spendwise-ai`), then push:
```powershell
git branch -M main
git remote add origin https://github.com/<YOUR_USERNAME>/spendwise-ai.git
git push -u origin main
```

## 2. Deploy on Render Using `render.yaml` Blueprint

1. Sign in to https://dashboard.render.com and click **New → Blueprint**.
2. Connect your GitHub account and select the private `spendwise-ai` repository.
3. Render automatically reads `render.yaml` at the repo root:
   - **Service:** `spendwise-ai-backend` (Singapore region, `free` plan)
   - **Root Directory:** `backend`
   - **Build Command:** `pip install --upgrade pip && pip install -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'`
   - **Health Check:** `/api/v1/health`
   - **Environment Defaults:** `APP_ENV=production`, `STORAGE_BACKEND=firestore`, `ALLOW_DEV_AUTH=false`, `FIREBASE_PROJECT_ID=spendwise-ai-fin2026`
4. Fill in the two secret environment variables marked `sync: false` in Render Dashboard → **Environment**:
   - `FIREBASE_CREDENTIALS_JSON`: Paste the entire contents of your Firebase Service Account JSON key (generated from Firebase Console → `spendwise-ai-fin2026` → Project Settings → Service Accounts).
   - `GEMINI_API_KEY`: Your Google AI Studio Gemini API key.
   *(Never commit either secret to GitHub or Flutter.)*
5. Click **Apply** to deploy. Once live, copy your HTTPS URL (e.g., `https://spendwise-ai-backend.onrender.com`).

## 3. Verify the Live Cloud Backend

Open in any browser or phone (even on mobile data):
```text
https://<YOUR-SERVICE>.onrender.com/api/v1/health
```
Confirm the JSON shows:
- `"status": "ok"`
- `"environment": "production"`
- `"storage_backend": "firestore"`
- `"firebase_configured": true`
- `"ml_categorizer_loaded": true`

## 4. Build the Cloud-Connected Android APK

Replace `<YOUR-SERVICE>` with your actual deployed Render service name:
```powershell
cd frontend
flutter build apk --release `
  --dart-define=API_ENV=production `
  --dart-define=API_BASE_URL=https://<YOUR-SERVICE>.onrender.com/api/v1
```
*(Or use `--debug` during testing; `API_ENV=production` still enforces HTTPS and rejects localhost.)*

## 5. Free-Tier Hosting Limitations (Transparent Disclosure)
- **Cold Starts:** Render's free tier spins down after ~15 minutes of idle traffic. The first request after sleep takes ~30–60 seconds; SpendWise AI's Flutter `ApiClient` uses a 65s timeout + automatic exponential-backoff retries on safe GET/health requests.
- **RAM Limit (512 MB):** `paddlepaddle` / `paddleocr` are intentionally commented out in `backend/requirements.txt` because OCR models exceed 512 MB RAM. Digital PDFs (PyMuPDF), CSV statements (SBI, HDFC, ICICI, Axis, Generic), and OpenCV preprocessing work on the free tier. Upgrade to a paid instance (>=2 GB RAM) only if you need server-side scanned-image OCR.
- **Firebase Storage:** Requires the paid Firebase Blaze plan; PDF reports are generated dynamically in memory via ReportLab without requiring Firebase Storage.
- **Firebase Auth:** Remember to enable **Authentication → Sign-in method → Email/Password** in the `spendwise-ai-fin2026` console, and use verified Firebase ID tokens (since `ALLOW_DEV_AUTH=false` is strictly enforced in production).
