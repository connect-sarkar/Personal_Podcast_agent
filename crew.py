# ── CREW OVERVIEW ──────────────────────────────────────────────────────────────
# Agent 1: Senior News Scout, Wordlcup football"  & Global Tech Desk
#          Model: deepseek-chat (V3)  | Tools: duckduckgo_news_search | Task: gather
# Agent 2: Ruthless Morning-Show Editor
#          Model: deepseek-r1         | Tools: none                   | Task: curate
# Agent 3: Head Writer, Two-Host Morning Tech Show
#          Model: deepseek-chat (V3)  | Tools: none                   | Task: script
#
# Process: sequential. Three LLM agents on a linear pipeline - a hierarchical
# manager would re-reason about every task and multiply token spend for nothing.
# Audio + delivery are deterministic Python (see audio/), not agents: they involve
# no judgement, so paying an LLM to make them would be paying for nothing.
#
# Memory is OFF by design. CrewAI memory injects retrieved context into every
# call, which fights the token budget. The one thing it would buy us - "don't
# repeat yesterday's stories" - is done deterministically via covered_stories.
# ───────────────────────────────────────────────────────────────────────────────
from crewai import LLM, Agent, Crew, Process, Task

from config import OPENROUTER_API_KEY, OPENROUTER_BASE_URL
from guardrails.budget import BudgetGuard
from tools.ddg_search import DuckDuckGoNewsTool


def _llm(model: str, max_tokens: int, temperature: float = 0.7) -> LLM:
    return LLM(
        model=f"openrouter/{model}",
        base_url=OPENROUTER_BASE_URL,
        api_key=OPENROUTER_API_KEY,
        temperature=temperature,
        max_tokens=max_tokens,  # Layer 1: hard ceiling on completion tokens
    )


def build_crew(prefs: dict, covered: list[str], guard: BudgetGuard) -> Crew:
    verbose = prefs.get("verbose", True)
    interests = ", ".join(prefs["interests"])
    story_count = prefs.get("story_count", 4)
    host_a, host_b = prefs["host_a"]["name"], prefs["host_b"]["name"]

    # V3 for tool-calling and writing (cheap, and better at tool calls than R1);
    # R1 only for the one step that is genuinely judgement.
    v3 = _llm("deepseek/deepseek-chat", max_tokens=900)
    r1 = _llm("deepseek/deepseek-r1", max_tokens=1200, temperature=0.4)
    guard.track(v3, r1)  # Layer 2 meters these directly; see budget._collect_usage

    covered_block = (
        "\n".join(f"- {h}" for h in covered)
        if covered
        else "(nothing covered yet - this is the first episode)"
    )

    # ── Agents ────────────────────────────────────────────────────────────────
    scout = Agent(
        role="Senior News Scout, World cup football,  Global Tech Desk",
        goal=(
            f"Surface 10-14 genuinely fresh news stories from the last 24 hours "
            f"that match this listener's interests: {interests}."
        ),
        backstory=(
            "You have run a wire desk for twenty years and you can smell a "
            "recycled press release through a screen. You file only stories that "
            "actually happened in the last day, each with a real source URL. "
            "Bad output, which you never produce: vendor press releases dressed "
            "as news, listicles, 'top 10 tools' SEO filler, opinion columns with "
            "no new fact, and anything you cannot attach a source link to. If a "
            "search comes back thin, you run one better-targeted query rather "
            "than padding the file with junk."
        ),
        tools=[DuckDuckGoNewsTool()],
        llm=v3,
        verbose=verbose,
        max_iter=4,             # Layer 1: the single most important cost line here
        max_rpm=15,             # DDG throttles hard
        max_execution_time=180,
        allow_delegation=False,
    )

    curator = Agent(
        role="Ruthless Morning-Show Editor",
        goal=(
            f"Cut the day's story pool down to the {story_count} that actually "
            f"matter to this listener, each with an angle worth talking about."
        ),
        backstory=(
            "You have killed more stories than most editors have run. Your rule: "
            "a story with no angle is dead air. If you cannot say why a listener "
            "should care in one sentence, it does not make the show. You are "
            "sceptical of hype, allergic to 'X announces Y' with no consequence, "
            "and you actively hunt the non-obvious read - the second-order effect "
            "everyone else missed. Bad output, which you never produce: a ranked "
            "list that is just the headlines reordered, or 'this could be huge' "
            "with no number attached."
        ),
        llm=r1,
        verbose=verbose,
        max_iter=2,
        max_execution_time=180,
        allow_delegation=False,
    )

    writer = Agent(
        role="Head Writer, Two-Host Morning Tech Show",
        goal=(
            "Write a two-host script so good the listener forgets it was "
            "assembled by software."
        ),
        backstory=(
            "You write for radio, not for the page. You know that the first ten "
            "seconds decide whether anyone hears the next two minutes, so you "
            "open cold - straight into the strongest story, mid-thought. Your "
            "hosts are people, not narrators: they interrupt, they disagree, they "
            "get things wrong and get corrected. Bad output, which you find "
            "physically painful to read: 'Welcome back to the show!', two voices "
            "who agree with each other about everything, and anything that sounds "
            "like a news bulletin read by a hostage."
        ),
        llm=v3,
        verbose=verbose,
        max_iter=2,
        max_execution_time=180,
        allow_delegation=False,
    )

    # ── Tasks ─────────────────────────────────────────────────────────────────
    gather = Task(
        description=(
            f"Find the freshest news from the last 24 hours on these topics:\n"
            f"{interests}\n\n"
            f"Run 3-4 focused searches (one per topic area), not one broad one.\n\n"
            f"CRITICAL - these stories were already covered in recent episodes. "
            f"Do NOT include them or any story that is only a follow-up to them:\n"
            f"{covered_block}\n\n"
            f"Discard anything you cannot attach a source URL to."
        ),
        expected_output=(
            "A Markdown bullet list of 10-14 stories. Each bullet must be exactly:\n"
            "- **<headline>** | <source> | <date>\n"
            "  <one-sentence gist of what actually happened>\n"
            "  <source URL>\n"
            "No preamble, no commentary, no closing summary. Just the list."
        ),
        agent=scout,
    )

    curate = Task(
        description=(
            f"Take the story pool from the News Scout and cut it to exactly "
            f"{story_count} stories worth two minutes of a busy person's morning.\n\n"
            f"The listener cares about: {interests}\n\n"
            f"Rank by consequence, not by noise. For each survivor, give the "
            f"non-obvious angle - the thing a smart listener would not already "
            f"have guessed from the headline - and one hard number or concrete "
            f"fact to anchor it. Kill anything that is hype without substance."
        ),
        expected_output=(
            f"Exactly {story_count} stories, ranked, in this format:\n\n"
            "## 1. <headline>\n"
            "- **What happened:** <one sentence>\n"
            "- **Why it matters:** <one sentence, listener-specific>\n"
            "- **The angle:** <the non-obvious read - one or two sentences>\n"
            "- **Hard fact:** <a number, date or concrete detail>\n\n"
            "No introduction, no conclusion. Just the ranked stories."
        ),
        agent=curator,
        context=[gather],
    )

    script = Task(
        description=(
            f"Turn the editor's ranked stories into a two-host podcast script.\n\n"
            f"The hosts are {host_a} and {host_b}. They are peers who like each "
            f"other and argue anyway.\n\n"
            f"TONE - write to this, exactly:\n{prefs['vibe']}\n\n"
            f"(The voice model cannot be told how to perform, so the tone has to "
            f"live in the words themselves. Word choice and rhythm ARE the "
            f"delivery here.)\n\n"
            f"Rules:\n"
            f"- Open COLD on the strongest story. No greeting, no 'welcome back', "
            f"no 'today we're covering'. Start mid-thought, as if the mic caught "
            f"them already talking.\n"
            f"- The hosts must genuinely react: one of them should disagree with "
            f"or push back on the other at least once.\n"
            f"- Use the editor's angles and hard facts. Say the numbers out loud.\n"
            f"- Land one callback near the end to something said earlier.\n"
            f"- Close with a short sign-off, not a summary.\n"
            f"- 380-460 words TOTAL. This is a 2-3 minute show. Going long is a "
            f"failure, not generosity.\n"
            f"- Write for the ear: contractions, short sentences, no semicolons, "
            f"no bullet points, nothing unpronounceable.\n"
            f"- Spell out numbers and symbols as a person would say them "
            f"('twelve billion dollars', not '$12B')."
        ),
        expected_output=(
            f"ONLY dialogue lines, nothing else. Every single line must be exactly:\n"
            f"{host_a}: <what they say>\n"
            f"{host_b}: <what they say>\n\n"
            f"No title, no scene directions, no stage notes, no markdown headers, "
            f"no asterisks, no bracketed sound cues, no closing notes. Every line "
            f"starts with '{host_a}:' or '{host_b}:' and nothing else does. "
            f"A parser reads this output literally - any other line breaks it.\n"
            f"Total 380-460 words."
        ),
        agent=writer,
        context=[curate],
    )

    def on_task_done(output) -> None:
        """Enforce the budget, then report progress.

        Order matters: the guard runs first, so a breach aborts the run rather
        than announcing a step it is about to kill. The `[STEP]` line is what
        app.py tails to drive its live progress display.
        """
        guard.task_callback(output)  # Layer 2: raises BudgetExceeded to abort
        who = getattr(output, "agent", "") or "agent"
        # Leading newline: CrewAI's console output does not reliably end its
        # lines, and a marker glued to a box-drawing character is unreadable.
        print(
            f"\n[STEP] task|{who}|{guard.tokens} tokens|${guard.total_cost:.4f}",
            flush=True,
        )

    crew = Crew(
        agents=[scout, curator, writer],
        tasks=[gather, curate, script],
        process=Process.sequential,
        memory=False,           # see header
        verbose=verbose,
        task_callback=on_task_done,
    )
    guard.crew = crew
    return crew
