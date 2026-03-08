# WhatsApp Voice Call Notifier

This app listens for incoming WhatsApp voice notes, adds a short default message, and then calls a phone number to play the default message followed by the voice note.

## What it does (simple flow)
1. WhatsApp voice note arrives.
2. Cloud Function downloads the audio.
3. Audio is converted to MP3.
4. Text-to-Speech generates a short intro message.
5. Both MP3s are uploaded to GCS.
6. Twilio places a call and plays intro + voice note.
7. Call details are logged to GCS.

## What you need
- **Google Cloud** project with:
  - Cloud Functions (Gen2)
  - Cloud Storage
  - Text-to-Speech
- **Meta WhatsApp Cloud API**
- **Twilio Voice** (for outbound calls)

## Step-by-step setup

### 1) Meta WhatsApp Cloud API
1. Create a Meta App and connect it to a WhatsApp Business Account.
2. Add a phone number to the app.
3. Create a **verify token** (any secret string you choose).
4. Generate an **access token** (recommended: system user token).
5. Configure the Webhook callback URL to your Cloud Function URL and use the verify token.

You’ll need these values:
- `WA_VERIFY_TOKEN`
- `WA_ACCESS_TOKEN`
- `WA_PHONE_NUMBER_ID`
- `WA_APP_SECRET` (optional, but recommended to verify signatures)
- `WA_GRAPH_API_VERSION` (example: `v20.0`)

### 2) Twilio Voice
1. Create a Twilio account.
2. Get a phone number enabled for voice calls.
3. Grab your **Account SID** and **Auth Token**.

You’ll need:
- `TWILIO_ACCOUNT_SID`
- `TWILIO_AUTH_TOKEN`
- `TWILIO_PHONE_NUMBER`

### 3) Google Cloud
1. Create a project.
2. Enable APIs: **Cloud Functions**, **Cloud Storage**, **Text-to-Speech**.
3. Create a GCS bucket (this stores audio and logs).

You’ll need:
- `GCS_BUCKET_NAME`

### 4) Set your environment variables
Required:
- `TWILIO_ACCOUNT_SID`
- `TWILIO_AUTH_TOKEN`
- `TWILIO_PHONE_NUMBER`
- `RECIPIENT_PHONE_NUMBER` (use `+E.164` format, multiple numbers separated by `;`)
- `WA_VERIFY_TOKEN`
- `WA_ACCESS_TOKEN`
- `WA_GRAPH_API_VERSION`
- `GCS_BUCKET_NAME`

Optional but recommended:
- `WA_PHONE_NUMBER_ID` (filters to your phone number)
- `WA_APP_SECRET` (verifies webhook signatures)
- `ANNOUNCEMENT_TEXT` (custom intro message)
- `FFMPEG_PATH` (path to ffmpeg if needed)

### 5) Deploy (Cloud Shell)
Use this if you want quick manual deployment:

```bash
gcloud functions deploy audio-notifier-function \
  --gen2 \
  --runtime=python311 \
  --region=us-central1 \
  --source=. \
  --entry-point=whatsapp_webhook \
  --trigger-http \
  --allow-unauthenticated \
  --set-env-vars=TWILIO_ACCOUNT_SID="YOUR_TWILIO_ACCOUNT_SID",TWILIO_AUTH_TOKEN="YOUR_TWILIO_AUTH_TOKEN",TWILIO_PHONE_NUMBER="YOUR_TWILIO_PHONE_NUMBER",RECIPIENT_PHONE_NUMBER="YOUR_PHONE_NUMBER",WA_VERIFY_TOKEN="YOUR_WA_VERIFY_TOKEN",WA_ACCESS_TOKEN="YOUR_WA_ACCESS_TOKEN",WA_PHONE_NUMBER_ID="YOUR_WA_PHONE_NUMBER_ID",WA_APP_SECRET="YOUR_WA_APP_SECRET",WA_GRAPH_API_VERSION="YOUR_WA_GRAPH_API_VERSION",GCS_BUCKET_NAME="YOUR_GCS_BUCKET_NAME"
```

### 6) Deploy (GitHub + Cloud Build)
If you want CI/CD:
1. Connect your GitHub repo to Cloud Build.
2. Create a trigger on your main branch.
3. Add substitution variables in the trigger:
   - `_TWILIO_ACCOUNT_SID`
   - `_TWILIO_AUTH_TOKEN`
   - `_TWILIO_PHONE_NUMBER`
   - `_RECIPIENT_PHONE_NUMBER`
   - `_WA_VERIFY_TOKEN`
   - `_WA_ACCESS_TOKEN`
   - `_WA_PHONE_NUMBER_ID`
   - `_WA_APP_SECRET`
   - `_WA_GRAPH_API_VERSION`
   - `_GCS_BUCKET_NAME`

## Logs
Real-time logs:
```bash
gcloud functions logs read audio-notifier-function --region=us-central1 --limit=100 --gen2
```

Call log files in GCS:
```bash
gsutil ls gs://YOUR_GCS_BUCKET_NAME/logs/
gsutil cat gs://YOUR_GCS_BUCKET_NAME/logs/<CALL_SID>.json
```

## Quick test
If you want to confirm the Graph API token is working:
```bash
python test_connection.py
```

## Notes / gotchas
- WhatsApp voice notes are usually OGG/OPUS. `pydub` needs **ffmpeg** to convert them. If conversion fails, add ffmpeg and set `FFMPEG_PATH`.
- Audio files are made public in GCS so Twilio can play them. If you want tighter security, switch to signed URLs.
- Twilio trial accounts can only call verified numbers.
- If you use a service account key locally, keep it outside this repo and set `GOOGLE_APPLICATION_CREDENTIALS` to its path.

That’s it. Once the webhook is set, sending a WhatsApp voice note to your number should trigger a call.
