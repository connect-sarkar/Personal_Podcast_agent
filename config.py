"""Shared paths, environment and user-preference loading."""
import json
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).parent
STATE = ROOT / "state"
OUTPUT = ROOT / "output"
STATE.mkdir(exist_ok=True)
OUTPUT.mkdir(exist_ok=True)

PREFS_FILE = STATE / "prefs.json"
COVERED_FILE = STATE / "covered_stories.json"
USAGE_LOG = STATE / "usage_log.jsonl"

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

# OpenRouter does NOT serve gpt-4o-mini-tts, whatever its docs imply - the live
# model list has nine speech models and that is not one of them. Grok Voice is the
# pick: natively MP3, expressive, seven voices, ~$0.000015/char (~4c an episode).
# Kokoro is ~24x cheaper and still decent if you want the bill to round to zero.
# Voice lists below were enumerated by probing the live API, not from docs.
TTS_MODEL = os.getenv("TTS_MODEL", "x-ai/grok-voice-tts-1.0")

VOICES_BY_MODEL = {
    "x-ai/grok-voice-tts-1.0": ["Eve", "Ara", "Iris", "Rex", "Leo", "Sal", "Gork"],
    "hexgrad/kokoro-82m": [
        "af_heart", "af_bella", "af_nicole", "af_sarah", "af_sky",
        "am_michael", "am_adam", "am_echo", "am_onyx",
        "bf_emma", "bf_isabella", "bm_george", "bm_lewis",
    ],
}
VOICES = VOICES_BY_MODEL.get(TTS_MODEL, VOICES_BY_MODEL["x-ai/grok-voice-tts-1.0"])

# USD per character, per the OpenRouter model list. Used by the cost guardrail.
TTS_USD_PER_CHAR = {
    "x-ai/grok-voice-tts-1.0": 0.000015,
    "hexgrad/kokoro-82m": 0.00000062,
}.get(TTS_MODEL, 0.000015)

DEFAULT_PREFS = {
    "interests": [
        "Wordlcup football",
        "Indian startups and funding",
        "Indian markets and economic policy",
        "Global AI and machine learning",
        "Big tech business moves",
    ],
    "host_a": {"name": "ARJUN", "voice": "Rex"},
    "host_b": {"name": "MAYA", "voice": "Eve"},
    # No TTS model on OpenRouter accepts an `instructions` field, so the vibe
    # cannot steer delivery. It steers the WRITING instead - it is handed to the
    # scriptwriter, so the tone is baked into the words rather than the voice.
    "vibe": (
        "Wry, fast-paced and conversational, like two smart friends arguing "
        "over coffee. Dry humour, short sentences, never announcer-like."
    ),
    "story_count": 4,
    # 24-hour HH:MM in the machine's local time. schedule.py registers the daily
    # Windows task at this time; it is the single source of truth for delivery time.
    "delivery_time": "09:45",
    "verbose": True,
}


def load_prefs() -> dict:
    """User prefs from the Streamlit app, falling back to defaults."""
    if not PREFS_FILE.exists():
        return dict(DEFAULT_PREFS)
    prefs = dict(DEFAULT_PREFS)
    prefs.update(json.loads(PREFS_FILE.read_text(encoding="utf-8")))
    return prefs


def save_prefs(prefs: dict) -> None:
    PREFS_FILE.write_text(json.dumps(prefs, indent=2), encoding="utf-8")


def require_env() -> None:
    """Fail early and clearly rather than deep inside an API call."""
    missing = [
        name for name in ("OPENROUTER_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
        if not os.getenv(name)
    ]
    if missing:
        raise SystemExit(
            f"Missing in .env: {', '.join(missing)}\n"
            f"Copy .env.example to .env and fill it in."
        )
