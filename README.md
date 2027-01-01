# Sreemathi Subhikshaa (పొరుగింటి పుల్లకూర)

Web app (HTML, CSS, JavaScript + Python + SQLite) that can be packaged for Google Play.
No Python packages to install.

## 1. Run on your computer

First start needs the owner's mobile number and a password.

Windows PowerShell:

    $env:OWNER_MOBILE="10-digit number"
    $env:OWNER_PASSWORD="a strong password"
    python app.py

Mac or Linux:

    OWNER_MOBILE="10-digit number" OWNER_PASSWORD="a strong password" python3 app.py

Open http://127.0.0.1:8000. Test with `python3 test_app.py`.

## 2. Payment and FSSAI

Payment is cash on delivery only.

Prices: a seller enters their own price. The product appears in the shop only after the owner
sets the shop price (seller price plus commission). The owner can change it later from the
Owner screen. The app records the commission but does not collect or pay it.

Every seller, including home food sellers, needs FSSAI registration (foscos.fssai.gov.in).
The marketplace owner needs an FSSAI licence too; confirm which one with a consultant.

## 3. Put it on the internet

Ask a developer to host it with a domain and HTTPS (the Dockerfile helps). Keep the `/data`
folder on permanent storage and back it up. Use a proper reverse proxy in front, with request limits.

## 4. Put it on Google Play

1. Open https://www.pwabuilder.com, enter your HTTPS address, choose Android, download the package.
   Keep the signing key and passwords safe.
2. Make a Google Play Console account. Upload the `.aab` file.
3. Copy the package name and the SHA-256 fingerprint from Play Console (app signing) into
   `static/.well-known/assetlinks.json` and redeploy. This removes the browser address bar.
4. Fill in the store listing, screenshots, Data safety form, privacy policy link
   (`/privacy.html`, fill in the brackets) and account deletion link (`/privacy.html`).
5. New personal accounts must run a closed test with 12 testers for 14 days before release.

## Not included yet

Online payment, OTP and "forgot password", delivery tracking,
push notifications. Check FSSAI, GST and refund rules with a professional before selling.
