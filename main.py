import os
import json
import requests
import hmac
import hashlib
import mimetypes
from datetime import datetime
from pydub import AudioSegment
from google.cloud import texttospeech, storage
from twilio.rest import Client

# Config
TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN")
TWILIO_PHONE_NUMBER = os.environ.get("TWILIO_PHONE_NUMBER")
RECIPIENT_PHONE_NUMBER = os.environ.get("RECIPIENT_PHONE_NUMBER")

WA_VERIFY_TOKEN = os.environ.get("WA_VERIFY_TOKEN")
WA_ACCESS_TOKEN = os.environ.get("WA_ACCESS_TOKEN")
WA_PHONE_NUMBER_ID = os.environ.get("WA_PHONE_NUMBER_ID")
WA_APP_SECRET = os.environ.get("WA_APP_SECRET")
WA_GRAPH_API_VERSION = os.environ.get("WA_GRAPH_API_VERSION")
WA_GRAPH_API_BASE_URL = os.environ.get("WA_GRAPH_API_BASE_URL", "https://graph.facebook.com")

ANNOUNCEMENT_TEXT = os.environ.get("ANNOUNCEMENT_TEXT", "You have a new audio message.")
GCS_BUCKET_NAME = os.environ.get("GCS_BUCKET_NAME")
FFMPEG_PATH = os.environ.get("FFMPEG_PATH")

if FFMPEG_PATH:
    AudioSegment.converter = FFMPEG_PATH

REQUIRED_ENV = {
    "TWILIO_ACCOUNT_SID": TWILIO_ACCOUNT_SID,
    "TWILIO_AUTH_TOKEN": TWILIO_AUTH_TOKEN,
    "TWILIO_PHONE_NUMBER": TWILIO_PHONE_NUMBER,
    "RECIPIENT_PHONE_NUMBER": RECIPIENT_PHONE_NUMBER,
    "WA_VERIFY_TOKEN": WA_VERIFY_TOKEN,
    "WA_ACCESS_TOKEN": WA_ACCESS_TOKEN,
    "WA_GRAPH_API_VERSION": WA_GRAPH_API_VERSION,
    "GCS_BUCKET_NAME": GCS_BUCKET_NAME,
}

# Clients
tts_client = texttospeech.TextToSpeechClient()
storage_client = storage.Client()
twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

MIME_EXTENSION_OVERRIDES = {
    "audio/ogg": ".ogg",
    "audio/opus": ".opus",
}


def get_missing_env():
    return [name for name, value in REQUIRED_ENV.items() if not value]


def upload_to_gcs(source_file_name, destination_blob_name):
    """Uploads a file to the GCS bucket and makes it public."""
    try:
        bucket = storage_client.bucket(GCS_BUCKET_NAME)
        blob = bucket.blob(destination_blob_name)
        blob.upload_from_filename(source_file_name)
        blob.make_public()
        print(f"Uploaded {destination_blob_name} to GCS.")
        return blob.public_url
    except Exception as exc:
        print(f"Error uploading to GCS: {exc}")
        return None


def log_call_to_gcs(call_sid, to_number, status):
    """Logs call details to a file in GCS."""
    try:
        bucket = storage_client.bucket(GCS_BUCKET_NAME)
        log_blob_name = f"logs/{call_sid}.json"
        blob = bucket.blob(log_blob_name)

        log_data = {
            "timestamp_utc": datetime.utcnow().isoformat(),
            "call_sid": call_sid,
            "to_number": to_number,
            "status": status
        }

        blob.upload_from_string(
            json.dumps(log_data, indent=4),
            content_type="application/json"
        )
        print(f"Logged call {call_sid} to GCS.")
    except Exception as exc:
        print(f"Error logging call to GCS: {exc}")


def convert_to_mp3(source_filename):
    """Converts an audio file to MP3 format."""
    try:
        target_filename = os.path.splitext(source_filename)[0] + ".mp3"
        audio = AudioSegment.from_file(source_filename)
        audio.export(target_filename, format="mp3")
        print(f"Converted {source_filename} to {target_filename}")
        return target_filename
    except Exception as exc:
        print(f"Error converting to MP3: {exc}")
        return None


def _normalize_mime_type(mime_type):
    if not mime_type:
        return None
    return mime_type.split(";")[0].strip().lower()


def _guess_extension(mime_type):
    normalized = _normalize_mime_type(mime_type)
    if not normalized:
        return ".bin"
    if normalized in MIME_EXTENSION_OVERRIDES:
        return MIME_EXTENSION_OVERRIDES[normalized]
    extension = mimetypes.guess_extension(normalized)
    return extension or ".bin"


def verify_whatsapp_signature(request):
    """Verify X-Hub-Signature-256 if WA_APP_SECRET is set."""
    if not WA_APP_SECRET:
        return True
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not signature.startswith("sha256="):
        return False
    expected = hmac.new(
        WA_APP_SECRET.encode("utf-8"),
        request.get_data(),
        hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(signature, f"sha256={expected}")


def get_whatsapp_media_url(media_id):
    """Retrieve a temporary media URL and mime type from WhatsApp Cloud API."""
    if not WA_ACCESS_TOKEN or not WA_GRAPH_API_VERSION:
        print("Missing WA_ACCESS_TOKEN or WA_GRAPH_API_VERSION.")
        return None, None
    url = f"{WA_GRAPH_API_BASE_URL}/{WA_GRAPH_API_VERSION}/{media_id}"
    headers = {"Authorization": f"Bearer {WA_ACCESS_TOKEN}"}
    params = {}
    if WA_PHONE_NUMBER_ID:
        params["phone_number_id"] = WA_PHONE_NUMBER_ID
    try:
        response = requests.get(url, headers=headers, params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
        return data.get("url"), data.get("mime_type")
    except Exception as exc:
        print(f"Error retrieving media URL: {exc}")
        return None, None


def download_whatsapp_media(media_url):
    """Download media bytes from a WhatsApp Cloud API media URL."""
    if not WA_ACCESS_TOKEN:
        print("Missing WA_ACCESS_TOKEN.")
        return None, None
    headers = {"Authorization": f"Bearer {WA_ACCESS_TOKEN}"}
    try:
        response = requests.get(media_url, headers=headers, timeout=60)
        response.raise_for_status()
        return response.content, response.headers.get("Content-Type")
    except Exception as exc:
        print(f"Error downloading media: {exc}")
        return None, None


def parse_recipient_numbers(raw_numbers):
    if not raw_numbers:
        return []
    cleaned = raw_numbers.replace("\\,", ";")
    return [num.strip() for num in cleaned.split(";") if num.strip()]


def find_audio_media_id(payload):
    if payload.get("object") != "whatsapp_business_account":
        return None

    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            if WA_PHONE_NUMBER_ID:
                incoming_phone_number_id = value.get("metadata", {}).get("phone_number_id")
                if incoming_phone_number_id and incoming_phone_number_id != WA_PHONE_NUMBER_ID:
                    print(f"Ignoring message for phone_number_id: {incoming_phone_number_id}")
                    continue

            for message in value.get("messages", []):
                if message.get("type") != "audio":
                    continue
                audio = message.get("audio", {})
                media_id = audio.get("id")
                if media_id:
                    return media_id
    return None


def build_twiml(announcement_url, audio_url):
    return (
        f"<Response><Play>{announcement_url}</Play>"
        f"<Play>{audio_url}</Play><Hangup/></Response>"
    )


def whatsapp_webhook(request):
    """Main entry point for the Cloud Function."""
    if request.method == "GET":
        mode = request.args.get("hub.mode")
        token = request.args.get("hub.verify_token")
        challenge = request.args.get("hub.challenge")
        if mode == "subscribe" and token == WA_VERIFY_TOKEN:
            return challenge, 200
        return "Unauthorized", 403

    missing_env = get_missing_env()
    if missing_env:
        print(f"Missing env vars: {', '.join(missing_env)}")
        return "Missing environment configuration", 500

    if not verify_whatsapp_signature(request):
        print("Invalid X-Hub-Signature-256 signature.")
        return "Unauthorized", 401

    payload = request.get_json(silent=True) or {}
    print(f"Received payload: {json.dumps(payload)}")

    media_id = find_audio_media_id(payload)
    if not media_id:
        print("No audio messages found in payload.")
        return "No audio messages to process", 200

    media_url, media_mime_type = get_whatsapp_media_url(media_id)
    if not media_url:
        return "Failed to retrieve media URL", 500

    media_bytes, content_type = download_whatsapp_media(media_url)
    if not media_bytes:
        return "Failed to download media", 500

    mime_type = media_mime_type or content_type
    file_extension = _guess_extension(mime_type)
    local_voice_filename = f"/tmp/{media_id}{file_extension}"
    with open(local_voice_filename, "wb") as file_handle:
        file_handle.write(media_bytes)
    print(f"Media message downloaded to {local_voice_filename}")

    mp3_filename = convert_to_mp3(local_voice_filename)
    if not mp3_filename:
        return "Failed to convert audio to MP3", 500

    synthesis_input = texttospeech.SynthesisInput(text=ANNOUNCEMENT_TEXT)
    voice_params = texttospeech.VoiceSelectionParams(
        language_code="en-US",
        ssml_gender=texttospeech.SsmlVoiceGender.NEUTRAL
    )
    audio_config = texttospeech.AudioConfig(
        audio_encoding=texttospeech.AudioEncoding.MP3
    )
    tts_response = tts_client.synthesize_speech(
        input=synthesis_input,
        voice=voice_params,
        audio_config=audio_config
    )

    local_announcement_filename = "/tmp/announcement.mp3"
    with open(local_announcement_filename, "wb") as out_file:
        out_file.write(tts_response.audio_content)
    print("Announcement audio generated.")

    gcs_announcement_url = upload_to_gcs(local_announcement_filename, "announcement.mp3")
    destination_blob_name = os.path.basename(mp3_filename)
    gcs_voice_url = upload_to_gcs(mp3_filename, destination_blob_name)

    if not gcs_announcement_url or not gcs_voice_url:
        return "Failed to upload audio to GCS", 500

    recipients = parse_recipient_numbers(RECIPIENT_PHONE_NUMBER)
    if not recipients:
        print("No recipient phone numbers configured.")
        return "No recipients configured", 500

    twiml = build_twiml(gcs_announcement_url, gcs_voice_url)

    for number in recipients:
        try:
            call = twilio_client.calls.create(
                twiml=twiml,
                to=number,
                from_=TWILIO_PHONE_NUMBER
            )
            print(f"Call initiated to {number} with SID: {call.sid}")
            log_call_to_gcs(call.sid, number, "initiated")
        except Exception as exc:
            print(f"Failed to initiate call to {number}: {exc}")

    return "Calls initiated successfully", 200
