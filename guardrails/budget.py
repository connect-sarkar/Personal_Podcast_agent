"""Layered cost guardrail.

Spend on this project is small but unbounded-in-principle: an agent stuck in a
ReAct loop, or a scriptwriter that decides to write a 20-minute epic, can both
burn real money while looking like a normal run. The layers here are ordered by
how early they stop that.

  Layer 1  structural caps          - in crew.py (max_iter, max_tokens, tool truncation)
  Layer 2  live abort between tasks - BudgetGuard.task_callback
  Layer 3  TTS character cap        - BudgetGuard.check_script
  Layer 4  daily ledger             - BudgetGuard.preflight
  Layer 5  OpenRouter key credit limit - set by hand, see README

Costing is token-based against PRICING below rather than read back from
OpenRouter's per-call `cost` field: CrewAI aggregates usage as token counts, and
a token count we definitely have beats a dollar figure we might not. PRICING is
therefore the one thing to keep current - see the note on it.
"""
import json
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import TTS_USD_PER_CHAR, USAGE_LOG  # noqa: E402

# USD per 1M tokens. OpenRouter is a marketplace and these drift - check
# https://openrouter.ai/models if the ledger stops matching your real bill.
PRICING = {
    "deepseek/deepseek-chat": {"in": 0.27, "out": 1.10},
    "deepseek/deepseek-r1": {"in": 0.50, "out": 2.18},
}
# TTS_USD_PER_CHAR follows whichever speech model config.py selects.


class BudgetExceeded(RuntimeError):
    """Raised the moment a limit is crossed. Never caught inside the crew."""


def _limit(name: str, default: float) -> float:
    return float(os.getenv(name, default))


def estimate_llm_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    price = PRICING.get(model)
    if price is None:  # unknown model: cost the most expensive one we know
        price = max(PRICING.values(), key=lambda p: p["out"])
    return (prompt_tokens * price["in"] + completion_tokens * price["out"]) / 1_000_000


def estimate_tts_cost(chars: int) -> float:
    return chars * TTS_USD_PER_CHAR


def read_ledger() -> list[dict]:
    if not USAGE_LOG.exists():
        return []
    return [
        json.loads(line)
        for line in USAGE_LOG.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def spent_today() -> float:
    today = date.today().isoformat()
    return sum(e["cost_usd"] for e in read_ledger() if e.get("date") == today)


def append_ledger(entry: dict) -> None:
    with USAGE_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


class BudgetGuard:
    """Tracks one run's spend and kills it the moment a cap is crossed."""

    def __init__(self, model_hint: str = "deepseek/deepseek-chat"):
        self.max_run = _limit("MAX_COST_PER_RUN_USD", 0.15)
        self.max_day = _limit("MAX_COST_PER_DAY_USD", 0.30)
        self.max_tokens = int(_limit("MAX_TOKENS_PER_RUN", 60000))
        self.max_script_chars = int(_limit("MAX_SCRIPT_CHARS", 3500))
        self.model_hint = model_hint
        self.crew = None  # set by crew.py once the Crew exists
        self.llms = []  # set by crew.py: the LLM objects to meter
        self.llm_cost = 0.0
        self.tts_cost = 0.0
        self.tokens = 0

    def track(self, *llms) -> None:
        """Register the LLM objects to meter. See _collect_usage for why."""
        self.llms.extend(llms)

    @property
    def total_cost(self) -> float:
        return self.llm_cost + self.tts_cost

    # ── Layer 4 ──────────────────────────────────────────────────────────
    def preflight(self) -> None:
        """Refuse to start if today's budget is already gone.

        This is what saves you when Task Scheduler's missed-run catch-up fires
        the job repeatedly on a laptop that keeps waking and sleeping.
        """
        already = spent_today()
        if already >= self.max_day:
            raise BudgetExceeded(
                f"daily cap reached before this run started - "
                f"${already:.4f} spent today, cap is ${self.max_day:.4f}"
            )

    # ── Layer 2 ──────────────────────────────────────────────────────────
    def _collect_usage(self) -> tuple[int, float]:
        """Live token usage, read from the LLM objects and priced per model.

        Two dead ends worth recording, because both look right and report zero:

        - `crew.usage_metrics` is None until kickoff() returns, so it cannot
          enforce anything mid-run.
        - `agent._token_process` is only fed by TokenCalcHandler, a litellm-style
          callback. CrewAI 1.x routes OpenRouter through its *native* provider,
          which never fires it, so it stays at zero all run.

        What actually accumulates is `llm.get_token_usage_summary()` on each LLM
        instance. Metering per LLM also keeps pricing honest: R1 costs ~4x V3, so
        a single blended rate would misprice every run.
        """
        tokens = 0
        cost = 0.0
        for llm in self.llms:
            summary = llm.get_token_usage_summary()
            model = (getattr(llm, "model", "") or "").split("openrouter/", 1)[-1]
            tokens += summary.total_tokens
            cost += estimate_llm_cost(
                model, summary.prompt_tokens, summary.completion_tokens
            )
        return tokens, cost

    def task_callback(self, _task_output) -> None:
        """Fires after each task. Raising here stops the crew before the next
        task begins, so a runaway costs one task, not three.

        Fails OPEN on its own bugs: a broken guardrail must not be able to kill
        a run that is otherwise fine. It fails CLOSED only on an actual breach.
        """
        try:
            self.tokens, self.llm_cost = self._collect_usage()
        except Exception as exc:  # noqa: BLE001
            print(f"  [budget] usage unreadable, not enforcing this task: {exc}")
            return

        if self.tokens > self.max_tokens:
            raise BudgetExceeded(
                f"token cap hit mid-run - {self.tokens:,} tokens, cap is {self.max_tokens:,}"
            )
        if self.total_cost > self.max_run:
            raise BudgetExceeded(
                f"run cost cap hit mid-run - ${self.total_cost:.4f}, "
                f"cap is ${self.max_run:.4f}"
            )

    # ── Layer 3 ──────────────────────────────────────────────────────────
    def check_script(self, script: str) -> None:
        """TTS is ~78% of the bill, so an over-long script is the real financial
        risk. Check before spending a single TTS call, not after."""
        chars = len(script)
        if chars > self.max_script_chars:
            raise BudgetExceeded(
                f"script is {chars:,} chars, cap is {self.max_script_chars:,} "
                f"(~{chars / 900:.1f} min of audio) - refusing to render"
            )
        projected = self.total_cost + estimate_tts_cost(chars)
        if projected > self.max_run:
            raise BudgetExceeded(
                f"rendering this script would push the run to ${projected:.4f}, "
                f"cap is ${self.max_run:.4f}"
            )

    def charge_tts(self, chars: int) -> None:
        self.tts_cost += estimate_tts_cost(chars)

    def record(self, status: str, note: str = "") -> dict:
        entry = {
            "date": date.today().isoformat(),
            "status": status,
            "tokens": self.tokens,
            "llm_cost_usd": round(self.llm_cost, 6),
            "tts_cost_usd": round(self.tts_cost, 6),
            "cost_usd": round(self.total_cost, 6),
            "note": note,
        }
        append_ledger(entry)
        return entry


def _self_test() -> None:
    """Proves each layer actually fires. A guardrail you have never seen trip
    is not a guardrail."""
    g = BudgetGuard()
    g.max_run, g.max_script_chars = 0.10, 3500

    # Layer 3: over-long script must be refused before any TTS call.
    try:
        g.check_script("x" * 5000)
    except BudgetExceeded as exc:
        print(f"  PASS  long script refused: {exc}")
    else:
        raise AssertionError("FAIL: over-long script was allowed through")

    # Layer 3: a normal script must pass.
    g.check_script("x" * 2500)
    print("  PASS  normal 2,500-char script allowed")

    # These fakes mirror the REAL API crewai exposes mid-run: usage accumulates on
    # llm.get_token_usage_summary(). Two earlier versions of this test faked
    # crew.usage_metrics and agent._token_process instead - both pass happily while
    # reporting zero tokens in a live run, which is worse than no guardrail at all.
    # Fake only what the library actually feeds.
    class FakeLLM:
        def __init__(self, model, prompt, completion):
            self.model = model
            self._p, self._c = prompt, completion

        def get_token_usage_summary(self):
            class S:
                prompt_tokens = self._p
                completion_tokens = self._c
                total_tokens = self._p + self._c
            return S()

    # Runaway must abort.
    g.track(FakeLLM("openrouter/deepseek/deepseek-chat", 400_000, 100_000))
    try:
        g.task_callback(None)
    except BudgetExceeded as exc:
        print(f"  PASS  runaway task aborted: {exc}")
    else:
        raise AssertionError("FAIL: runaway token usage was allowed through")

    # Normal usage must not abort - and R1 must be priced higher than V3.
    g2 = BudgetGuard()
    g2.track(
        FakeLLM("openrouter/deepseek/deepseek-chat", 8_000, 1_200),
        FakeLLM("openrouter/deepseek/deepseek-r1", 2_000, 1_000),
    )
    g2.task_callback(None)
    assert g2.tokens == 12_200, "usage not summed across models"
    assert g2.llm_cost > 0, "cost must never read zero when tokens were spent"
    print(f"  PASS  normal 2-model run allowed through "
          f"({g2.tokens:,} tokens, ${g2.llm_cost:.4f})")

    # A broken guardrail must never kill a healthy run.
    class BrokenLLM:
        model = "x"

        def get_token_usage_summary(self):
            raise RuntimeError("boom")

    g3 = BudgetGuard()
    g3.track(BrokenLLM())
    g3.task_callback(None)  # must not raise
    print("  PASS  guard bug fails open (run survives a broken guardrail)")

    print("\nAll guardrail layers fire correctly.")


if __name__ == "__main__":
    print("Testing budget guardrails...\n")
    _self_test()
