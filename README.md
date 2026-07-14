# 🎙 Your Personalised Podcast

A CrewAI crew that reads the morning news the way you'd want it read: two hosts,
real arguments, no filler. Runs at 09:45 IST, lands in Telegram as an MP3.

Three LLM agents research → curate → script. Audio and delivery are plain Python.
Everything runs on **one API key** and costs about **$0.03 an episode** (~$0.85/month,
measured — not estimated).

---

## HOW TO RUN

### 1. Install

```bash
cd e:\HUSTLE\CLAUDE\CREWAI\agent1
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Get your keys

Copy `.env.example` to `.env` and fill in three values.

**`OPENROUTER_API_KEY`** — https://openrouter.ai/keys
Powers DeepSeek V3, DeepSeek R1 *and* text-to-speech. Load ~$5 of credit.

> ⚠️ **Do this now, not later.** On that same page, set a **credit limit on the
> key** (\$5 is plenty). This is the only spending ceiling that a bug in this code
> physically cannot cross. Every other guardrail here is code, and code can be wrong.

**`TELEGRAM_BOT_TOKEN`** — message [@BotFather](https://t.me/botfather), send
`/newbot`, follow the prompts, copy the token.

**`TELEGRAM_CHAT_ID`** — message [@userinfobot](https://t.me/userinfobot), it
replies with your numeric ID.

> ⚠️ **Open your new bot and press `/start`.** A Telegram bot cannot message a
> user who has never started a chat with it. Skip this and delivery fails with a 403.

### 3. Verify before you spend

```bash
python guardrails\budget.py   # proves the cost guardrails actually fire
python tools\ddg_search.py    # proves search works (free, no key needed)
python audio\tts.py           # renders output/demo.mp3 — costs ~$0.01
python audio\deliver.py       # sends demo.mp3 to your phone
```

### 4. Run it

```bash
python main.py            # full pipeline, delivers to Telegram
streamlit run app.py      # UI: set your taste, run on demand, watch spend
```

### 5. Schedule it for 09:45 daily

```bash
schtasks /create /tn "PodcastAgent" /tr "e:\HUSTLE\CLAUDE\CREWAI\agent1\run_daily.bat" /sc daily /st 09:45
```

Then open Task Scheduler → PodcastAgent → Settings → tick **"Run task as soon as
possible after a scheduled start is missed"**, so a sleeping PC still gets you the
episode when it wakes. (The daily-spend guardrail is what makes that safe — a
catch-up storm can't run the job ten times and bill you for it.)

---

## REQUIRED API KEYS

```
OPENROUTER_API_KEY=your_key_here      # DeepSeek V3 + R1 + TTS — all of it
TELEGRAM_BOT_TOKEN=your_key_here      # from @BotFather
TELEGRAM_CHAT_ID=your_chat_id_here    # from @userinfobot
MAX_COST_PER_RUN_USD=0.15
MAX_COST_PER_DAY_USD=0.30
MAX_TOKENS_PER_RUN=60000
MAX_SCRIPT_CHARS=3500
```

---

## How the cost guardrails work

A normal run costs ~$0.06. The caps sit at ~2.5x that, so they trip on genuine
runaway, not on an unlucky day. Five layers, ordered by how early they stop the spend:

| Layer | Where | What it stops |
|---|---|---|
| 1. Structural caps | `crew.py` | `max_iter=4` on the Scout — a stuck ReAct loop re-sending its context 15 times is the #1 cause of surprise bills. Plus `max_tokens` per model and search-result truncation in the tool. |
| 2. Live abort | `guardrails/budget.py` | Checks cumulative spend after **every task** and kills the run before the next one starts. A runaway costs you one task, not three. |
| 3. TTS char cap | `audio/tts.py` | TTS is ~78% of the bill, so the real risk is a scriptwriter that decides to write a 20-minute epic. Checked **before** the first TTS call. |
| 4. Daily ledger | `state/usage_log.jsonl` | Refuses to start if today's budget is already gone. This is what saves you from a Task Scheduler catch-up storm. |
| 5. Key credit limit | OpenRouter dashboard | The backstop. The only ceiling a bug in this code cannot cross. **You must set this by hand.** |

**Failures are loud.** If any layer stops a run, you still get a Telegram message
saying why. A silently missing podcast is worse than a failed one — you wouldn't
know if the job ran, ran out of money, or never fired.

To watch a guardrail actually fire, set `MAX_COST_PER_RUN_USD=0.001` and run
`python main.py`. It should abort mid-run and text you.

---

## ASSUMPTIONS MADE

1. **TTS routes through OpenRouter, not OpenAI** — one key covers LLM *and* voice.
   The model is **`x-ai/grok-voice-tts-1.0`** (7 voices, native MP3). Note that
   OpenRouter does **not** serve `gpt-4o-mini-tts`, whatever its docs suggest; the
   nine speech models it really has were enumerated from the live API.
   Set `TTS_MODEL=hexgrad/kokoro-82m` in `.env` to cut the voice bill ~24x.
2. **The `vibe` setting steers the *writing*, not the voice.** No speech model on
   OpenRouter accepts an `instructions` field, so tone cannot be applied at render
   time. It is fed to the scriptwriter instead, so the vibe lives in word choice and
   rhythm. A wry script read plainly beats a bland script read wryly.
3. **Machine clock is IST.** `schtasks /st 09:45` uses local time. If you travel,
   the episode follows your clock, not India.
4. **Episode length is 2–3 min** (380–460 words). This is the main cost lever —
   TTS is ~75% of the bill, so a 5-minute show costs roughly double a 3-minute one.
5. **`ddgs`, not `duckduckgo-search`.** The latter was frozen in July 2025 and
   renamed. CrewAI has no native DuckDuckGo tool, so `tools/ddg_search.py` is a
   custom `BaseTool` — the paid `SerperDevTool` is its only built-in web search.
6. **Crew memory is OFF.** CrewAI memory injects retrieved context into every call,
   which fights the token budget. "Don't repeat yesterday's stories" is handled
   deterministically instead, via a 7-day headline list in
   `state/covered_stories.json` fed to the Scout as a do-not-cover block. Exact,
   free, and it can't hallucinate having remembered something.
7. **Sequential, not hierarchical**, despite 4 named agents. The 4th (audio) is
   deterministic code — no judgement to make, so paying an LLM for it buys nothing.
   That leaves 3 agents on a linear pipeline, where a hierarchical manager would
   just re-reason about every task and multiply the bill.
8. **Model routing:** V3 for the Scout (better at tool-calling than R1, and it's the
   only agent that must call a tool correctly) and the Writer (cheap, good enough at
   450 words). R1 only for the Curator — the one step that is genuinely judgement.
9. **Audio is stitched with ffmpeg directly, not pydub.** pydub shells out to
   *ffprobe*, and the `imageio-ffmpeg` package ships ffmpeg only. Driving ffmpeg
   ourselves means nothing to install by hand.
10. **Prices drift.** `PRICING` in `guardrails/budget.py` and `TTS_USD_PER_CHAR` in
    `config.py` are the ledger's cost model. OpenRouter is a marketplace; if the
    ledger stops matching your real bill, update them.

---

## Troubleshooting

| Symptom | Cause |
|---|---|
| Telegram 403 | You never pressed `/start` on your own bot. |
| "No news found" | DuckDuckGo is throttling you. It backs off and retries 3x; wait a minute. |
| Script has stage directions | The parser drops any line that isn't `NAME: text`, so they're never spoken — but if it happens a lot, tighten the Writer's `expected_output` in `crew.py`. |
| Ledger cost ≠ OpenRouter bill | Update `PRICING` in `guardrails/budget.py`. |
| No episode, no message | The job never fired. Check Task Scheduler history, and `state/run.log`. |
