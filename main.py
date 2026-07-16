"""Daily run: research -> curate -> script -> audio -> Telegram.

This is what Windows Task Scheduler fires each day, at the time in
state/prefs.json (`delivery_time`, set via schedule.py or the Streamlit app).

Every exit path writes to the ledger and tells you on Telegram what happened.
A silently missing podcast is worse than a failed one - you would not know
whether the job ran, ran out of money, or never fired at all.
"""
import json
import re
import sys
from datetime import date, datetime, timedelta

# CrewAI's console output is full of emoji, and the default Windows console
# codepage (cp1252) cannot encode them - which spams the log with charmap errors
# during every run. Force UTF-8 before anything prints.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

from config import COVERED_FILE, OUTPUT, load_prefs, require_env  # noqa: E402
from crew import build_crew  # noqa: E402
from guardrails.budget import BudgetExceeded, BudgetGuard  # noqa: E402
from audio import deliver, tts  # noqa: E402

COVERED_DAYS = 7


def load_covered() -> list[str]:
    """Headlines from the last week - fed to the Scout as a 'do not repeat' list.

    This is the deterministic replacement for CrewAI memory: exact, free, and
    it cannot hallucinate that it remembered something.
    """
    if not COVERED_FILE.exists():
        return []
    entries = json.loads(COVERED_FILE.read_text(encoding="utf-8"))
    cutoff = (date.today() - timedelta(days=COVERED_DAYS)).isoformat()
    return [h for e in entries if e["date"] >= cutoff for h in e["headlines"]]


def save_covered(headlines: list[str]) -> None:
    entries = (
        json.loads(COVERED_FILE.read_text(encoding="utf-8"))
        if COVERED_FILE.exists()
        else []
    )
    cutoff = (date.today() - timedelta(days=COVERED_DAYS)).isoformat()
    entries = [e for e in entries if e["date"] >= cutoff]
    entries.append({"date": date.today().isoformat(), "headlines": headlines})
    COVERED_FILE.write_text(json.dumps(entries, indent=2), encoding="utf-8")


def extract_headlines(curated: str) -> list[str]:
    """Pull '## 1. Headline' lines out of the editor's output."""
    return [
        re.sub(r"^\d+\.\s*", "", m).strip()
        for m in re.findall(r"^##\s*(.+)$", curated, flags=re.MULTILINE)
    ]


def step(message: str) -> None:
    """Announce a pipeline stage.

    The `[STEP]` marker is a contract with app.py, which tails this process's
    stdout and drives its live progress display off these lines.

    The leading newline is load-bearing: CrewAI's rich console output does not
    always terminate its lines, so without it a marker gets glued onto the tail
    of a box-drawing character and the reader never sees it.
    """
    print(f"\n[STEP] {message}", flush=True)


def run() -> int:
    require_env()
    prefs = load_prefs()
    guard = BudgetGuard()
    today = date.today().isoformat()

    try:
        guard.preflight()  # Layer 4: today's budget may already be gone
    except BudgetExceeded as exc:
        guard.record("skipped", str(exc))
        deliver.send_message(f"⏭ <b>No episode today.</b>\nBudget guardrail: {exc}")
        print(f"Skipped: {exc}")
        return 1

    covered = load_covered()
    print(f"Excluding {len(covered)} headlines covered in the last {COVERED_DAYS} days.\n")

    try:
        crew = build_crew(prefs, covered, guard)

        step("research|Scouting the news")
        result = crew.kickoff()
        script = str(result)

        curated = str(crew.tasks[1].output) if crew.tasks[1].output else ""
        headlines = extract_headlines(curated)

        script_path = OUTPUT / f"{today}-script.md"
        script_path.write_text(script, encoding="utf-8")

        step("audio|Recording the episode")
        mp3 = tts.render(script, prefs, guard, OUTPUT / f"{today}.mp3")

        step("deliver|Sending to Telegram")
        caption = "<b>Your morning brief</b>\n" + "\n".join(
            f"• {h}" for h in headlines[: prefs.get("story_count", 4)]
        )
        deliver.send_audio(mp3, caption)

        save_covered(headlines)
        entry = guard.record("delivered")
        step("done|Delivered")
        print(
            f"\nDone. {entry['tokens']:,} tokens, "
            f"${entry['llm_cost_usd']:.4f} LLM + ${entry['tts_cost_usd']:.4f} TTS "
            f"= ${entry['cost_usd']:.4f}"
        )
        return 0

    except BudgetExceeded as exc:
        guard.record("aborted", str(exc))
        deliver.send_message(
            f"⏭ <b>Episode aborted.</b>\nBudget guardrail: {exc}\n"
            f"Spent ${guard.total_cost:.4f} before stopping."
        )
        print(f"\nAborted by guardrail: {exc}")
        return 1

    except Exception as exc:  # noqa: BLE001 - the job must always report back
        guard.record("failed", str(exc))
        deliver.send_message(f"⚠️ <b>Episode failed.</b>\n{type(exc).__name__}: {exc}")
        print(f"\nFailed: {exc}")
        raise


if __name__ == "__main__":
    print(f"=== Your Personalised Podcast | {datetime.now():%Y-%m-%d %H:%M} ===\n")
    sys.exit(run())
