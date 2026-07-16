"""Streamlit front end: set your taste, run an episode, watch the spend."""
import re
import subprocess
import sys
from datetime import date, datetime, time

import streamlit as st

from config import OUTPUT, ROOT, TTS_MODEL, VOICES, load_prefs, save_prefs
from guardrails.budget import read_ledger, spent_today


def _venv_python() -> str:
    """The interpreter the child processes must use.

    main.py/schedule.py need the venv, which has crewai. We must NOT trust
    sys.executable: if the app was launched with a global `streamlit` (which
    resolves to the user-site Python, not the venv), sys.executable is that
    crewai-less Python and every run would ModuleNotFoundError. Prefer the venv
    interpreter explicitly, and only fall back if it is somehow missing.
    """
    for candidate in (ROOT / "venv/Scripts/python.exe", ROOT / "venv/bin/python"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


PYTHON = _venv_python()

st.set_page_config(
    page_title="Your Personalised Podcast", page_icon="🎙", layout="wide"
)
st.title("🎙 Your Personalised Podcast")

prefs = load_prefs()
delivery = prefs.get("delivery_time", "09:45")
st.caption(f"Fresh news, two hosts, in your inbox by {delivery}. Set your taste below.")


def _parse_time(hhmm: str) -> time:
    try:
        return datetime.strptime(hhmm, "%H:%M").time()
    except ValueError:
        return time(9, 45)

# ── Taste ─────────────────────────────────────────────────────────────────────
st.subheader("What do you want to hear about?")
interests = st.text_area(
    "Interests — one per line",
    value="\n".join(prefs["interests"]),
    height=120,
    help="Be specific. 'Indian fintech regulation' beats 'business'.",
)

vibe = st.text_area(
    "Vibe",
    value=prefs["vibe"],
    height=80,
    help="This shapes how the script is *written* — word choice, rhythm, humour. "
         "(The voice models can't be told how to perform, so tone has to live in "
         "the words.) Try 'deadpan and sarcastic' or 'warm and curious'.",
)

story_count = st.slider("Stories per episode", 2, 6, prefs.get("story_count", 4))

# ── Hosts ─────────────────────────────────────────────────────────────────────
st.subheader("Your hosts")
st.caption(f"Voices from `{TTS_MODEL}`. Pick two that sound clearly different.")


def _voice_index(saved: str, fallback: int) -> int:
    """Saved prefs may name a voice from a previous TTS model — don't crash on it."""
    return VOICES.index(saved) if saved in VOICES else fallback


col_a, col_b = st.columns(2)
with col_a:
    name_a = st.text_input("Host A name", value=prefs["host_a"]["name"])
    voice_a = st.selectbox(
        "Host A voice", VOICES, index=_voice_index(prefs["host_a"]["voice"], 0)
    )
with col_b:
    name_b = st.text_input("Host B name", value=prefs["host_b"]["name"])
    voice_b = st.selectbox(
        "Host B voice", VOICES, index=_voice_index(prefs["host_b"]["voice"], 1)
    )

if st.button("💾 Save preferences", use_container_width=True):
    save_prefs({
        "interests": [i.strip() for i in interests.splitlines() if i.strip()],
        "vibe": vibe.strip(),
        "story_count": story_count,
        "host_a": {"name": name_a.strip().upper(), "voice": voice_a},
        "host_b": {"name": name_b.strip().upper(), "voice": voice_b},
        "delivery_time": delivery,  # preserved; changed in the schedule section below
        "verbose": prefs.get("verbose", True),
    })
    st.success(f"Saved. Your next {delivery} episode will use these.")

st.divider()

# ── Delivery time ─────────────────────────────────────────────────────────────
st.subheader("When should it arrive?")
st.caption("Daily, in this PC's local time. The PC must be awake then (a missed "
           "start is caught up on wake).")

picked = st.time_input("Delivery time", value=_parse_time(delivery), step=300)
new_time = picked.strftime("%H:%M")

if st.button(f"⏰ Schedule daily at {new_time}", use_container_width=True):
    # schedule.py is the single source of truth: it writes delivery_time into
    # prefs AND registers the Windows task, so the two can never drift apart.
    proc = subprocess.run(
        [PYTHON, "schedule.py", new_time],
        cwd=ROOT, capture_output=True, text=True,
    )
    if proc.returncode == 0:
        st.success(f"Scheduled. Your episode will arrive daily at {new_time}.")
        st.code(proc.stdout.strip(), language="text")
    else:
        st.error("Could not update the Windows task — see below.")
        st.code((proc.stdout + proc.stderr).strip() or "no output", language="text")

st.divider()

# ── Run now ───────────────────────────────────────────────────────────────────
st.subheader("Run an episode now")
st.caption("Takes about two minutes. Costs roughly three cents.")

# main.py and crew.py emit "[STEP] ..." lines as they go; we tail stdout live,
# tick off a clean step list on the left, and stream a cleaned terminal-style log
# on the right. Blocking on subprocess.run and dumping the log afterwards would
# mean two minutes of a frozen spinner.

# Box-drawing / framing characters CrewAI wraps its output in. Stripped from the
# edges of kept lines so "│ Agent: Scout │" reads as "Agent: Scout".
_BORDER = "│┃|╭╮╰╯┌┐└┘─━═║▏▕╔╗╚╝ \t"


def _clean_log_line(raw: str) -> str | None:
    """One raw stdout line -> a display line, or None to drop it.

    Drops pure decoration (rule/box lines have no word characters) and unwraps the
    framing from real content. This is the 'cleaned but detailed' view: agent
    messages, tool calls, results and [STEP] markers survive; the ASCII frames that
    make the raw log unreadable do not.
    """
    s = raw.rstrip()
    if not re.search(r"\w", s):      # no letters/digits => pure decoration
        return None
    s = s.strip(_BORDER).strip()
    return s or None


def run_episode(progress, log_box) -> tuple[int, list[str]]:
    """Run main.py, driving the left step tracker and the right log panel.

    Returns (exit_code, full_raw_log) so the caller can offer the untruncated log
    for debugging.
    """
    proc = subprocess.Popen(
        [PYTHON, "-u", "main.py"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )

    raw_lines: list[str] = []    # everything, for the debug expander
    clean_lines: list[str] = []  # filtered, for the live right panel
    done: list[str] = []         # high-level ticks, for the left tracker

    for line in proc.stdout:
        raw_lines.append(line.rstrip())

        # Search, don't match on the prefix: CrewAI's rich output can leave a line
        # unterminated, so a marker sometimes trails box-drawing characters.
        marker = re.search(r"\[STEP\]\s*(.+)", line)
        if marker:
            parts = [p.strip() for p in marker.group(1).split("|")]
            key = parts[0]
            if key == "task":
                # task|<agent role>|<tokens>|<cost>
                who = parts[1] if len(parts) > 1 else "agent"
                meta = " · ".join(parts[2:])
                done.append(f"✅ **{who}** — {meta}")
            else:
                label = parts[1] if len(parts) > 1 else key
                done.append(f"⏳ {label}...")
            progress.markdown("\n\n".join(done[-8:]))

        cleaned = _clean_log_line(line)
        if cleaned:
            clean_lines.append(cleaned)
            # Render the tail only: keeps each update cheap and keeps the newest
            # line pinned to the bottom, like a terminal.
            log_box.code("\n".join(clean_lines[-40:]), language="text")

    proc.wait()

    if done and done[-1].startswith("⏳"):
        done[-1] = done[-1].replace("⏳", "✅").replace("...", "")
        progress.markdown("\n\n".join(done[-8:]))
    return proc.returncode, raw_lines


if st.button("▶️ Generate today's episode", type="primary"):
    col_ctrl, col_log = st.columns([1, 1.6], gap="medium")
    with col_ctrl:
        status = st.status("Running the crew...", expanded=True)
        progress = st.empty()                      # left: high-level step tracker
    with col_log:
        st.caption("Live agent log")
        log_box = st.container(height=460).empty()  # right: terminal-style panel

    code, raw_log = run_episode(progress, log_box)

    if code == 0:
        status.update(label="Delivered to Telegram", state="complete")
    else:
        status.update(
            label="Stopped — check the log (budget guardrail, or an error)",
            state="error",
        )

    with st.expander("Full raw log", expanded=False):
        st.code("\n".join(raw_log) or "no output", language="text")

    # Play it right here rather than st.rerun()-ing, which would wipe the log the
    # user just watched. The spend metrics below refresh on the next interaction.
    fresh = OUTPUT / f"{date.today().isoformat()}.mp3"
    if code == 0 and fresh.exists():
        st.audio(str(fresh))

# ── Today's episode ───────────────────────────────────────────────────────────
mp3 = OUTPUT / f"{date.today().isoformat()}.mp3"
script = OUTPUT / f"{date.today().isoformat()}-script.md"
if mp3.exists():
    st.subheader("Today's episode")
    st.audio(str(mp3))
    if script.exists():
        with st.expander("Read the script"):
            st.text(script.read_text(encoding="utf-8"))

st.divider()

# ── Spend ─────────────────────────────────────────────────────────────────────
st.subheader("Spend")
ledger = read_ledger()
month = date.today().strftime("%Y-%m")
month_total = sum(e["cost_usd"] for e in ledger if e["date"].startswith(month))

c1, c2, c3 = st.columns(3)
c1.metric("Today", f"${spent_today():.3f}")
c2.metric("This month", f"${month_total:.2f}")
c3.metric("Episodes", str(sum(1 for e in ledger if e["status"] == "delivered")))

if ledger:
    with st.expander("Run history"):
        st.dataframe(
            [
                {
                    "Date": e["date"],
                    "Status": e["status"],
                    "Tokens": f"{e['tokens']:,}",
                    "Cost": f"${e['cost_usd']:.4f}",
                    "Note": e.get("note", "")[:60],
                }
                for e in reversed(ledger[-30:])
            ],
            use_container_width=True,
            hide_index=True,
        )
