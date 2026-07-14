"""Telegram delivery.

Bots can send audio up to 50MB; a 3-minute 64kbps MP3 is ~1.5MB, so size is a
non-issue. The one real gotcha is that a bot cannot message a user who has never
pressed /start on it - that failure looks like a 403 and is documented in the
README rather than handled here, because no code can fix it.
"""
import sys
from datetime import date
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID  # noqa: E402

API = "https://api.telegram.org/bot{token}/{method}"
TIMEOUT = 60


def send_audio(mp3_path: Path, caption: str) -> None:
    with mp3_path.open("rb") as audio:
        resp = requests.post(
            API.format(token=TELEGRAM_BOT_TOKEN, method="sendAudio"),
            data={
                "chat_id": TELEGRAM_CHAT_ID,
                "caption": caption[:1024],  # Telegram truncates past this anyway
                "parse_mode": "HTML",
                "title": f"Your Personalised Podcast - {date.today():%d %b %Y}",
                "performer": "Your Personalised Podcast",
            },
            files={"audio": (mp3_path.name, audio, "audio/mpeg")},
            timeout=TIMEOUT,
        )
    _raise_for_telegram(resp)
    print(f"  Delivered {mp3_path.name} to Telegram.")


def send_message(text: str) -> None:
    """Used to report a skipped run. A missing podcast should never be silent."""
    resp = requests.post(
        API.format(token=TELEGRAM_BOT_TOKEN, method="sendMessage"),
        data={"chat_id": TELEGRAM_CHAT_ID, "text": text[:4096], "parse_mode": "HTML"},
        timeout=TIMEOUT,
    )
    _raise_for_telegram(resp)


def _raise_for_telegram(resp: requests.Response) -> None:
    if resp.ok:
        return
    detail = resp.json().get("description", resp.text)
    if resp.status_code == 403:
        raise RuntimeError(
            f"Telegram refused: {detail}\n"
            f"Open your bot in Telegram and press /start - a bot cannot message "
            f"you until you have started a chat with it."
        )
    raise RuntimeError(f"Telegram error {resp.status_code}: {detail}")


if __name__ == "__main__":
    from config import OUTPUT

    demo = OUTPUT / "demo.mp3"
    if not demo.exists():
        raise SystemExit("Run `python audio/tts.py` first to create output/demo.mp3")
    print("Sending demo.mp3 to Telegram...")
    send_audio(demo, "<b>Test delivery</b>\nIf you can hear this, the pipe works.")
