"""Script -> two-voice MP3, via OpenRouter's TTS endpoint.

OpenRouter exposes an OpenAI-compatible /audio/speech endpoint, so the OpenAI SDK
works unchanged once its base_url is repointed. That keeps the whole project on
one API key.

Each speaker turn is rendered separately (a different voice per host) and the
turns are concatenated with ffmpeg, which comes from the imageio-ffmpeg pip
package - nothing to install by hand, nothing to put on PATH.

We drive ffmpeg directly rather than using pydub: pydub shells out to *ffprobe*
to inspect every clip, and imageio-ffmpeg ships ffmpeg only. Calling ffmpeg
ourselves is both fewer dependencies and fewer surprises.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import imageio_ffmpeg
from openai import OpenAI

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import (  # noqa: E402
    OPENROUTER_API_KEY,
    OPENROUTER_BASE_URL,
    OUTPUT,
    TTS_MODEL,
    load_prefs,
)
from guardrails.budget import BudgetGuard  # noqa: E402

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
GAP_MS = 140      # a beat between turns, so the hosts don't trample each other
BITRATE = "64k"   # ~1.5MB for 3 minutes; Telegram's bot limit is 50MB

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    """Built on first use, not at import: the SDK raises on a missing key, and a
    cryptic SDK error is a worse greeting than our own 'fill in your .env'."""
    global _client
    if _client is None:
        _client = OpenAI(base_url=OPENROUTER_BASE_URL, api_key=OPENROUTER_API_KEY)
    return _client


def parse_script(script: str, host_a: str, host_b: str) -> list[tuple[str, str]]:
    """Pull (speaker, line) turns out of the model's script.

    The scriptwriter is told to emit nothing but 'NAME: text' lines, but models
    garnish. Anything that is not a recognised speaker line is dropped rather
    than spoken - a stray '[Intro music fades]' read aloud would ruin the episode.
    """
    speakers = {host_a.upper(), host_b.upper()}
    turns: list[tuple[str, str]] = []

    for raw in script.splitlines():
        line = raw.strip().lstrip("*# ").strip()
        if not line or ":" not in line:
            continue
        name, _, text = line.partition(":")
        name = name.strip().upper().lstrip("*").strip()
        if name not in speakers:
            continue
        text = re.sub(r"[\*_#\[\]]", "", text).strip()
        if text:
            turns.append((name, text))

    if not turns:
        raise ValueError(
            "No speaker lines found in the script. Expected lines like "
            f"'{host_a}: ...'. Got:\n{script[:400]}"
        )
    return turns


def _speak(text: str, voice: str) -> bytes:
    """One speaker turn -> MP3 bytes.

    No `instructions` here: none of OpenRouter's speech models accept it, so tone
    is carried by the script's wording instead (the `vibe` pref is fed to the
    scriptwriter). Passing it would be silently ignored.
    """
    resp = _get_client().audio.speech.create(
        model=TTS_MODEL, input=text, voice=voice, response_format="mp3"
    )
    return resp.read()


def _run(args: list[str]) -> None:
    proc = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", *args],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {proc.stderr.strip()[:300]}")


def _stitch(clips: list[bytes], out_path: Path) -> None:
    """Concatenate MP3 turns with a short silence between each."""
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)

        gap = tmpdir / "gap.mp3"
        _run(["-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
              "-t", f"{GAP_MS / 1000}", "-b:a", BITRATE, str(gap)])

        parts = []
        for i, clip in enumerate(clips):
            turn = tmpdir / f"turn_{i:03d}.mp3"
            turn.write_bytes(clip)
            parts.append(turn)
            if i < len(clips) - 1:
                parts.append(gap)

        listing = tmpdir / "concat.txt"
        listing.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in parts), encoding="utf-8"
        )

        out_path.parent.mkdir(parents=True, exist_ok=True)
        _run(["-f", "concat", "-safe", "0", "-i", str(listing),
              "-b:a", BITRATE, "-y", str(out_path)])


def render(script: str, prefs: dict, guard: BudgetGuard, out_path: Path) -> Path:
    host_a, host_b = prefs["host_a"], prefs["host_b"]
    turns = parse_script(script, host_a["name"], host_b["name"])

    # Layer 3: price the whole script before spending a single TTS call.
    guard.check_script("".join(text for _, text in turns))

    voices = {
        host_a["name"].upper(): host_a["voice"],
        host_b["name"].upper(): host_b["voice"],
    }

    clips = []
    for i, (speaker, text) in enumerate(turns, 1):
        print(f"  [{i}/{len(turns)}] {speaker} ({voices[speaker]}): {text[:58]}...")
        clips.append(_speak(text, voices[speaker]))
        guard.charge_tts(len(text))

    _stitch(clips, out_path)

    # Duration from filesize, since we have no ffprobe to ask.
    seconds = out_path.stat().st_size * 8 / 64_000
    print(f"\n  Rendered ~{seconds:.0f}s -> {out_path.name} "
          f"(TTS cost ~${guard.tts_cost:.4f})")
    return out_path


def _demo() -> None:
    prefs = load_prefs()
    a, b = prefs["host_a"]["name"], prefs["host_b"]["name"]
    script = (
        f"{a}: Okay, but you cannot say a twelve billion dollar valuation is "
        f"normal. That is not normal.\n"
        f"{b}: I did not say normal. I said predictable. Those are very "
        f"different words, and you know it.\n"
        f"{a}: Predictable. Right. So you predicted it, did you?\n"
        f"{b}: I am predicting it now, retroactively. That still counts.\n"
    )
    print(f"Rendering demo with {TTS_MODEL}...\n")
    render(script, prefs, BudgetGuard(), OUTPUT / "demo.mp3")
    print("\nPlay output/demo.mp3 - the two voices should sound clearly different.")


if __name__ == "__main__":
    _demo()
