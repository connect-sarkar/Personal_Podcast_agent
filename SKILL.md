---
name: personal-podcast
description: >-
  Generate and deliver a personalised daily news podcast. Researches fresh news on the
  user's chosen topics, writes a two-host script, renders it to an MP3, and sends it to
  Telegram. Use this whenever the user wants to run or schedule a podcast episode, change
  their podcast topics, hosts, voices, tone, or delivery time, check how much they have
  spent on podcasts, or debug a failed or missing episode.
allowed-tools: Bash Read Edit
---

# Personal Podcast

A daily two-host news podcast delivered to Telegram. Three AI agents research → curate →
write; plain Python renders the audio and delivers it. It runs unattended on a schedule
and costs about **$0.03 an episode**.

**The Python does the work, not you.** Do not research the news or write the script
yourself — that removes the whole point (it runs unattended and cheaply on DeepSeek).
Your job is to operate the pipeline: run it, change the user's settings, read back
results, and fix problems. Run everything from this skill's directory
(`${CLAUDE_SKILL_DIR}`), which is where the code and the user's `.env` live.

## First, is it set up?

If `${CLAUDE_SKILL_DIR}/.env` does not exist, the project has never been configured — the
user needs API keys and a virtual environment before anything runs. Walk them through
`references/setup.md`. Do not try to run an episode until `.env` exists.

## Run an episode now

```bash
cd "${CLAUDE_SKILL_DIR}" && venv/Scripts/python main.py
```

Costs ~$0.03, takes ~2 minutes, and delivers the MP3 to the user's Telegram. The command
streams `[STEP] ...` progress lines and prints a final token+cost summary. If it aborts,
see "When something breaks" below.

## Change the user's taste

All preferences live in `${CLAUDE_SKILL_DIR}/state/prefs.json`. **Edit that file, never
`config.py`** — `config.py` holds defaults for a fresh install, not this user's choices.
Editable keys:

- `interests` — list of topics, e.g. `["Indian fintech regulation", "AI chips"]`
- `vibe` — how the script is *written* (tone/humour/pace). It does **not** change the
  voices; it is fed to the scriptwriter.
- `host_a` / `host_b` — each `{"name": ..., "voice": ...}`. Valid voices are in
  `references/tuning.md`; using an unlisted voice will fail at render time.
- `story_count` — 2 to 6 stories per episode.
- `delivery_time` — see below; change it with `schedule.py`, not by hand.

After editing, changes take effect on the next run. No restart needed.

## Change the delivery time

The daily time is one value: `delivery_time` in `prefs.json`. Do not edit it directly —
run the helper, which updates the preference **and** re-registers the Windows task together
so they cannot drift apart:

```bash
cd "${CLAUDE_SKILL_DIR}" && venv/Scripts/python schedule.py 08:00
```

24-hour `HH:MM`, in the PC's local time. The PC must be awake then (a missed start is
caught up on wake if that Task Scheduler option is ticked — see `references/setup.md`).

## Check spend

Every run appends a line to `${CLAUDE_SKILL_DIR}/state/usage_log.jsonl` with real token and
dollar cost. Read it to answer "how much have I spent" — sum `cost_usd`, filter by `date`.
Typical run is ~$0.03; TTS is ~75% of it.

## Costs and guardrails

A layered budget guard makes runaway spend structurally hard: per-run and per-day cost
caps, a token cap, a script-length cap, and a mid-run abort — all configurable in `.env`
(`MAX_COST_PER_RUN_USD` etc.). If a run is stopped by the guard, the user still gets a
Telegram message saying why. A failed run is never silent.

## When something breaks

Common failures and their real causes are in `references/troubleshooting.md`. The two most
frequent: a Telegram 403 means the user never pressed `/start` on their own bot, and "no
news found" means DuckDuckGo is rate-limiting (it retries, then backs off).

## Deeper reference

- `references/setup.md` — first-time setup: keys, venv, scheduling, the Telegram trap.
- `references/tuning.md` — prefs schema, the full voice list, model routing, cost levers.
- `references/troubleshooting.md` — every failure mode and its cause.
