# Troubleshooting

These are the real failure modes, with the actual cause — not generic advice.

| Symptom | Cause and fix |
|---|---|
| **Telegram `403` on delivery** | The user never pressed `/start` on their own bot. A bot cannot message a user who has not started a chat with it. Open the bot in Telegram, send `/start`, retry. Looks like a permissions bug; is not. |
| **"No news found" / search returns nothing** | DuckDuckGo is rate-limiting. The tool retries with backoff three times, then reports it. Wait a minute and rerun. Not a key problem — DDG search needs no key. |
| **Scout invents headlines instead of searching** | DeepSeek tool-calling flakiness. Confirm in the verbose log whether the search tool was actually invoked. Fix: route the Scout to a stronger tool-calling model in `crew.py` (see `tuning.md`). |
| **Run stops with "budget guardrail" / aborted** | Working as designed — a cost cap in `.env` was hit (`MAX_COST_PER_RUN_USD`, `MAX_COST_PER_DAY_USD`, `MAX_TOKENS_PER_RUN`, `MAX_SCRIPT_CHARS`). The user got a Telegram message saying which. Raise the relevant cap in `.env` only if the limit is genuinely too low. |
| **Vibe change did nothing to the voices** | Expected. `vibe` steers the *script's wording*, not the voice — no OpenRouter TTS model accepts a delivery-instruction field. To change how it *sounds*, change the `voice` per host; to change tone/humour, change `vibe`. |
| **Render fails with a 404 on the voice** | The `voice` in prefs is not valid for the current `TTS_MODEL`. Grok voices: `Eve Ara Iris Rex Leo Sal Gork`. Kokoro uses `af_*`/`am_*`/`bf_*` names. See `tuning.md`. |
| **Ledger cost does not match the OpenRouter bill** | OpenRouter is a marketplace and prices drift. Update `PRICING` in `guardrails/budget.py` and `TTS_USD_PER_CHAR` in `config.py`. |
| **No episode arrived, and no Telegram message at all** | The scheduled task never fired — this is not a pipeline failure. Check Task Scheduler history for `PodcastAgent`, and `state/run.log`. Common causes: PC asleep at the scheduled time (tick the missed-start catch-up option), or the task was never registered (`python schedule.py`). |
| **`schedule.py` "Failed to schedule task"** | `schtasks` returned an error, printed below the message. Usually a bad time format (use 24-hour `HH:MM`) or, rarely, a group-policy restriction on Task Scheduler. |
| **charmap / emoji errors in the console** | Cosmetic. CrewAI prints emoji the Windows console codepage cannot encode; `main.py` forces UTF-8, but stray library lines may still warn. Does not affect the episode. |

## Where to look

- `state/run.log` — full output of scheduled runs (the unattended ones).
- `state/usage_log.jsonl` — one line per run: status, tokens, cost. `status` is
  `delivered`, `aborted`, `skipped`, or `failed`, with a `note` on the last three.
- Verbose console output — whether each agent actually called its tools, live.
