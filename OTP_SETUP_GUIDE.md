# Rovana — Email (Gmail SMTP) & SMS (MSG91) OTP Setup Guide

Rovana sends real verification OTP codes via **SMTP** (Email OTP) and **MSG91 Flow API v5** (Mobile SMS OTP — India DLT & international numbers).  
Both channels fail closed (`HTTP 503`) if credentials are missing or invalid—never simulating external delivery in production.

---

## 1. Gmail SMTP Setup (Email OTP)

Gmail requires a **16-character App Password** (your regular Gmail login password will be rejected with `SMTPAuthenticationError`).

### Step 1: Enable 2-Step Verification
1. Open your Google Account: `https://myaccount.google.com/security`.
2. Under **How you sign in to Google**, select **2-Step Verification** and follow the prompts to turn it on.

### Step 2: Generate a Gmail App Password
1. Go to `https://myaccount.google.com/apppasswords` (or search **App passwords** inside Google Account Security).
2. Enter an app name such as `Rovana Mobility` and click **Create**.
3. Copy the generated 16-character password (spaces are handled automatically by Rovana).

### Step 3: Populate `.env` (local) or `.env.deploy` (Docker)
```env
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-real-address@gmail.com
SMTP_PASSWORD=your-16-char-app-password
SMTP_FROM_EMAIL=your-real-address@gmail.com
SMTP_TLS=true
SMTP_SSL=false
ALLOW_DEV_CONSOLE_OTP=false
```

### Step 4: Test Email OTP Delivery
1. Start the backend + frontend (or `docker compose --env-file .env.deploy up`).
2. Check startup logs: confirm `[ROVANA CONFIG] ... email_otp=CONFIGURED`.
3. Open `http://localhost:3000/signup` -> **Email OTP** tab, enter a real recipient email address, click **Send verification code**, and enter the 6-digit PIN delivered to your inbox.

---

## 2. MSG91 Setup (India + International SMS OTP)

Rovana integrates directly with MSG91's official **Flow API v5** (`https://control.msg91.com/api/v5/flow/`) using header authentication (`authkey`).

### Step 1: Access MSG91 & Retrieve Your Auth Key
1. Sign up or sign in at `https://control.msg91.com/`.
2. Open **Settings / Authkey** in the MSG91 dashboard and copy your active **Auth Key**.

### Step 2: Configure DLT Sender ID & OTP Template (Required for India)
For delivery to Indian `+91` numbers, TRAI DLT rules apply:
1. Register your entity & **6-character Sender ID** (e.g., `ROVANA`) on your telecom DLT portal and link it in MSG91.
2. Create a **DLT-approved OTP SMS template** containing an OTP variable placeholder, e.g.:  
   `Your Rovana verification code is ##var1##. Valid for 10 minutes. Do not share this code with anyone.`
3. In MSG91 **OTP / Campaigns -> Flow / Templates**, create a Flow mapping variable `var1` (Rovana sends `var1`, `otp`, and `OTP`) and copy the generated **Flow / Template ID** (`MSG91_TEMPLATE_ID`).

### Step 3: Populate `.env` (local) or `.env.deploy` (Docker)
```env
SMS_PROVIDER=msg91
MSG91_AUTH_KEY=your-actual-msg91-authkey
MSG91_TEMPLATE_ID=your-actual-msg91-template-id
MSG91_SENDER_ID=ROVANA
SMS_ENABLED=true
```
*(Optional international fallback: set `SMS_PROVIDER=twilio` with `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_FROM_NUMBER`.)*

### Step 4: Test SMS OTP Delivery
1. Confirm backend startup logs print `[ROVANA CONFIG] ... sms_otp=CONFIGURED (provider=MSG91)`.
2. Open `http://localhost:3000/signup` -> **Mobile SMS** tab, select country code (`+91` or international), enter a real phone number, and click **Send verification code**.
3. Enter the 6-digit SMS PIN received on your handset to verify your number and create your session.

---

## 3. Running Locally vs Docker

### Local Development
1. Copy `.env.example` to `.env` and populate `JWT_SECRET_KEY` (64 hex chars), `SMTP_*`, and `MSG91_*`.
2. Run database migrations once:
   ```bash
   cd backend && alembic upgrade head
   ```
3. Start servers (`uvicorn backend.app.main:app --host 127.0.0.1 --port 8000` and `cd frontend && npm run dev`).

### Docker Compose
1. Copy `.env.deploy.example` to `.env.deploy` and fill in real domain, TLS, `JWT_SECRET_KEY`, `SMTP_*`, and `MSG91_*` values.
2. Validate env propagation without secrets leaking:
   ```bash
   docker compose --env-file .env.deploy config
   docker compose --env-file .env.deploy up --build -d
   ```
