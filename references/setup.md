# First-time setup

Do these once. After this, episodes run on their own.

## 1. Virtual environment and dependencies

```bash
cd "${CLAUDE_SKILL_DIR}"
python -m venv venv
venv/Scripts/python -m pip install -r requirements.txt
```

(On non-Windows, the interpreter is `venv/bin/python`. This project targets Windows because
the scheduler uses Task Scheduler.)

## 2. API keys

Copy `.env.example` to `.env` and fill in three values. Everything runs on **one provider**,
OpenRouter — it serves the LLMs *and* the text-to-speech.

- **`OPENROUTER_API_KEY`** — from https://openrouter.ai/keys. Load ~$5 of credit.
  **On that same page, set a credit limit on the key (~$5).** That dashboard limit is the
  only ceiling a bug in this code physically cannot cross; every in-code guardrail is still
  code, and code can be wrong.
- **`TELEGRAM_BOT_TOKEN`** — message [@BotFather](https://t.me/botfather), send `/newbot`,
  follow the prompts, copy the token.
- **`TELEGRAM_CHAT_ID`** — message [@userinfobot](https://t.me/userinfobot); it replies with
  your numeric ID.

### The Telegram trap

**Open your new bot in Telegram and press `/start` before the first run.** A bot cannot
message a user who has never started a chat with it. Skip this and delivery fails with a
`403` that looks like a permissions bug but is not.

## 3. Prove it works before spending

```bash
venv/Scripts/python guardrails/budget.py   # guardrail self-test, free
venv/Scripts/python tools/ddg_search.py    # live news search, free
venv/Scripts/python audio/tts.py           # renders a demo MP3, ~$0.01
venv/Scripts/python audio/deliver.py       # sends the demo to Telegram
```

If the last one lands on the user's phone, the whole pipe works.

## 4. Schedule the daily run

```bash
venv/Scripts/python schedule.py 09:45
```

This registers a per-user Windows task (`PodcastAgent`) at the given 24-hour local time and
saves it as `delivery_time` in `state/prefs.json`. Re-running with a different time re-times
it — no need to delete anything first. No admin rights required.

Then, once, in Task Scheduler → `PodcastAgent` → Settings, tick **"Run task as soon as
possible after a scheduled start is missed"** so a sleeping PC still produces the episode
when it wakes. The daily-spend guardrail is what makes that safe from a catch-up storm.

## Cost expectations

~$0.03 per episode, ~$0.90/month at one a day. TTS is ~75% of it, so episode length is the
real cost lever — not the LLM tokens.
