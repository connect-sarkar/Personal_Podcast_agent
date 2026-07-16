"""Register (or re-time) the daily Windows task that produces the podcast.

One source of truth for delivery time: `delivery_time` in state/prefs.json. This
helper reads it (or takes HH:MM as an argument) and points Windows Task Scheduler
at run_daily.bat.

    python schedule.py            # use the time saved in prefs
    python schedule.py 08:00      # set a new time (also saved back to prefs)

`schtasks /f` is create-or-replace: the same command registers the task the first
time and re-times it every time after, so there is no "does the task exist yet"
branch to get wrong. A per-user daily task needs no admin rights.
"""
import re
import subprocess
import sys

from config import ROOT, load_prefs, save_prefs

TASK_NAME = "PodcastAgent"
RUN_BAT = ROOT / "run_daily.bat"


def valid_time(value: str) -> str:
    """Accept H:MM or HH:MM, 24-hour, and normalise to HH:MM for schtasks."""
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", value.strip())
    if not m:
        raise SystemExit(f"Invalid time '{value}'. Use 24-hour HH:MM, e.g. 08:00 or 21:30.")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def set_schedule(hhmm: str) -> None:
    time_str = valid_time(hhmm)

    prefs = load_prefs()
    if prefs.get("delivery_time") != time_str:
        prefs["delivery_time"] = time_str
        save_prefs(prefs)

    result = subprocess.run(
        ["schtasks", "/create", "/tn", TASK_NAME, "/tr", str(RUN_BAT),
         "/sc", "daily", "/st", time_str, "/f"],
        capture_output=True, text=True,
    )
    out = (result.stdout + result.stderr).strip()
    if result.returncode != 0:
        raise SystemExit(f"Failed to schedule task:\n{out}")

    print(f"Scheduled '{TASK_NAME}' daily at {time_str} (local time).")
    print(out)
    print(
        "\nTip: in Task Scheduler, tick 'Run task as soon as possible after a "
        "scheduled start is missed' so a sleeping PC still gets the episode on wake."
    )


if __name__ == "__main__":
    when = sys.argv[1] if len(sys.argv) > 1 else load_prefs().get("delivery_time", "09:45")
    set_schedule(when)
