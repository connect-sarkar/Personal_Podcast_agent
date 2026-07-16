# Tuning the podcast

## Preferences: `state/prefs.json`

This file is the user's control panel. Edit it directly (or via the Streamlit app). Never
put a user's preference in `config.py` — that file only holds defaults for a fresh install.

```json
{
  "interests": ["Indian startups and funding", "Global AI and machine learning"],
  "vibe": "Wry, fast-paced, like two smart friends arguing over coffee.",
  "host_a": {"name": "ARJUN", "voice": "Rex"},
  "host_b": {"name": "MAYA", "voice": "Eve"},
  "story_count": 4,
  "delivery_time": "09:45",
  "verbose": true
}
```

- **`interests`** — be specific. "Indian fintech regulation" yields a better episode than
  "business". These become the search queries.
- **`vibe`** — shapes how the script is *written* (word choice, rhythm, humour). It does
  **not** change the voices. No TTS model on OpenRouter accepts a delivery-instruction
  field, so tone has to live in the words. A wry script read plainly beats a bland script
  read wryly.
- **`story_count`** — 2 to 6. More stories means a longer episode and a higher TTS bill.
- **`delivery_time`** — change via `schedule.py HH:MM`, not by hand, so the Windows task
  stays in sync.

## Voices

Default TTS model is `x-ai/grok-voice-tts-1.0`. Its seven voices:

```
Eve   Ara   Iris   Rex   Leo   Sal   Gork
```

Pick two that sound clearly different for the two hosts. An unlisted voice fails at render
time with a 404 from the provider.

**Cheaper alternative:** set `TTS_MODEL=hexgrad/kokoro-82m` in `.env` to cut the voice bill
~24x (to a fraction of a cent per episode). Kokoro uses different voice names
(`af_heart`, `am_michael`, `bf_emma`, ...) and sounds flatter — the trade is money for
expressiveness.

## Model routing (`crew.py`)

Per-agent, not global:

- **News Scout** → `deepseek/deepseek-chat` (V3). It is the only agent that must call the
  search tool, and V3 is more reliable at tool-calling than R1.
- **Editorial Curator** → `deepseek/deepseek-r1`. The one genuine judgement step (ranking,
  killing filler). R1 costs ~3x V3 per token, so it is confined to this small step.
- **Scriptwriter** → `deepseek/deepseek-chat` (V3). Creative writing at ~450 words; cheap
  and good enough.

If DeepSeek ever gets flaky at tool-calling and the Scout starts inventing headlines instead
of searching, that is the knob: give the Scout a stronger tool-calling model.

## The honest cost lever

TTS is ~75% of the bill and is priced per character, so **episode length** moves the number,
not LLM token micro-optimisation. A 5-minute show costs roughly double a 3-minute one.
Shortening via `story_count` or a terser `vibe` saves real money; shaving LLM tokens saves
fractions of a cent.
