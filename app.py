"""Streamlit front end: set your taste, run an episode, watch the spend."""
import re
import subprocess
import sys
from datetime import date

import streamlit as st

from config import OUTPUT, ROOT, TTS_MODEL, VOICES, load_prefs, save_prefs
from guardrails.budget import read_ledger, spent_today

st.set_page_config(
    page_title="Your Personalised Podcast", page_icon="🎙", layout="centered"
)
st.title("🎙 Your Personalised Podcast")
st.caption("Fresh news, two hosts, in your inbox by 9:45am. Set your taste below.")

prefs = load_prefs()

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
        "verbose": prefs.get("verbose", True),
    })
    st.success("Saved. Tomorrow's 9:45 episode will use these.")

st.divider()

# ── Run now ───────────────────────────────────────────────────────────────────
st.subheader("Run an episode now")
st.caption("Takes about two minutes. Costs roughly three cents.")

# The pipeline stages, in order. main.py and crew.py emit "[STEP] ..." lines as
# they go; we tail stdout live and tick these off. Blocking on subprocess.run and
# dumping the log afterwards would mean two minutes of a frozen spinner.
STEPS = [
    ("research", "Scouting the news"),
    ("task", "Agent finished"),
    ("audio", "Recording the episode"),
    ("deliver", "Sending to Telegram"),
    ("done", "Delivered"),
]


def run_episode() -> int:
    proc = subprocess.Popen(
        [sys.executable, "-u", "main.py"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )

    progress = st.empty()
    log_lines: list[str] = []
    done: list[str] = []

    with st.expander("Full log", expanded=False):
        log_box = st.empty()

    for line in proc.stdout:
        log_lines.append(line.rstrip())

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

        # Keep the tail cheap to render; the file log has everything.
        log_box.code("\n".join(log_lines[-40:]), language="text")

    proc.wait()

    if done and done[-1].startswith("⏳"):
        done[-1] = done[-1].replace("⏳", "✅").replace("...", "")
        progress.markdown("\n\n".join(done[-8:]))
    return proc.returncode


if st.button("▶️ Generate today's episode", type="primary", use_container_width=True):
    with st.status("Running the crew...", expanded=True) as status:
        code = run_episode()
        if code == 0:
            status.update(label="Delivered to Telegram", state="complete")
        else:
            status.update(
                label="Stopped — check the log (budget guardrail, or an error)",
                state="error",
            )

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
