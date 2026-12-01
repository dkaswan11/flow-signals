# Claude Code ideas from David's bookmarks (2026-11-30)

These are proposals only. Nothing in this document was installed. No hooks, MCP servers, skills or plugins were added, and `.claude/` and `watcher/` were not touched. Each item needs David's yes before anything is installed.

## 1. slow-turn-retro Stop hook (@shinboson, 2026-11-26)
Source: https://x.com/shinboson/status/2125979023331189057 (read through the public fxtwitter mirror).

**What it does.** A stdlib-only Python Stop hook. When an interactive turn has taken 10 or more minutes of active time, it continues the turn with a retro prompt. The prompt asks the agent to diagnose what was slow, ship safe default-path speedups (a cache, a parallel runner, a narrower test target, a `PreToolUse` guard against hanging shell patterns), timebox the work to about 3 minutes with a revert-and-exit rule, and log ROI telemetry to a local JSONL file.

**The design, as proposed:**
- **Active time.** Measured from the last real user prompt. It subtracts approvals, sleeps, idle subagent waits and CI watchers (`gh run watch`, `--follow`, with overlapping intervals merged), and excludes local read/edit/write tools.
- **Skip gates.** The hook skips:
  - turns with less than 600 s of active time;
  - non-interactive or subagent runs;
  - thinking-only turns (slowest tool under 30 s and sleep under 60 s);
  - turns where provider latency is high (median step of 45 s or more).
- **Once per turn.** A capped FIFO of fired turn ids, a closing `decision: complete` record with `retro_s`, and a guard that rescues the answer when the UI collapses the reply before the Stop.
- **Testing.** A `--dry-run` that replays real transcripts; unit tests for every gate; a target of under 100 ms per Stop.

**Fit for us.** Good. Our slowest turns were memory-bound jobs and re-runs, which are exactly the "fix the default path" kind of slowness: the chunked state machine in ADR, foreground chunked fetches, year-by-year loads.

**Risks.**
- It writes into `.claude/settings.json`, which is off limits without David.
- A Stop hook that continues turns can fight the existing `watcher/` Stop hook (the RESUME_PROMPT watcher), and two continuation hooks could loop.
- It reads session transcripts, which are local only, but they do contain paths.

**Recommendation.** Adopt the rule now (done: the "Slowness is a bug" section in `CLAUDE.md`). Build the hook only after David approves, and only after checking how it interacts with the watcher hook. Ship it with the `--dry-run` replay first and enable it later.

## 2. quantstats-pro (diegoalvarezmgl), for DSR, PBO and stationary-bootstrap CIs
Source: https://x.com/diegoalvarezmgl/status/2126031484460859733. PyPI `quantstats-pro` 0.6.0, Apache-2.0, a fork of Ran Aroussi's QuantStats. GitHub: 30 stars, created 2026-06. Version 0.5.0 → 0.6.0 shipped three releases on 2026-11-24.

**What it offers.** `validity/core.py` has:
- PSR and DSR, with the Bailey & López de Prado formula on raw kurtosis;
- the expected max Sharpe;
- minimum track-record length;
- a Politis–Romano stationary bootstrap;
- IS/OOS split degradation;
- an alpha-decay HAC regression;
- PBO by CSCV.

**Decision: not installed. We implement in-repo.** Reasons:
- It installs a top-level package named `quantstats`, which would shadow upstream QuantStats.
- It pulls in matplotlib, seaborn, arch, scipy and yfinance, a large dependency set for functions we already have.
- It is a young project with a single maintainer.
- `flow_signals.validation` already has the same DSR formula (PSR against the expected max Sharpe, raw kurtosis) and PBO by CSCV. Our studies add circular block bootstraps and paired Sharpe-difference CIs. The ADR report used these.

**Worth porting later (Apache-2.0 allows it with attribution), as small pure functions:**
- `min_track_record_length`: how many days a Sharpe needs before PSR reaches 0.95. It would tell us early when a paper ledger can't possibly answer its question in time.
- A stationary bootstrap (random block lengths) as an option beside our fixed-block circular bootstrap.

## 3. Skill repositories (read only; nothing installed)
| Repo | What it is | License | What we'd adopt | Risks |
| --- | --- | --- | --- | --- |
| [tradermonty/claude-trading-skills](https://github.com/tradermonty/claude-trading-skills) (about 9.3k stars) | About 60 skills for equity research: regime, screeners, earnings, dividends. Its Strategy Research set has `backtest-expert`, `edge-strategy-reviewer` and `strategy-pivot-designer`. | MIT | `backtest-expert`'s decision gates (see below); `edge-strategy-reviewer`'s required bias checklist (survivorship, look-ahead, curve-fit) before a draft can pass; `strategy-pivot-designer`'s rule that when tuning stalls you should change the structure, not the parameters. | Many skills need the paid FMP API. LLM-scored "plausibility" is soft, so our frozen numeric bars stay authoritative. |
| [Jakeschincariol/day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) (about 10.3k stars) | 11 stdlib-Python skills chained through a `trader/` folder: scanner, news, entry, exit, time machine, budget, risk, broker, alerts, analyst, Pelosi tracker. | MIT | The **risk gate pattern**: one tool returns PASS or BLOCK per order (max loss, daily loss, trades per day, R:R, entry window, size) before any ticket exists, plus a typed "yes" per order and paper by default. That's the right shape for any future paper alert path (OVERNIGHT_PLAN P1.4). Also the "Time Machine": replay the same rule on the last N sessions before acting. That's a cheap check, though not a substitute for pre-registered OOS. | The broker skill can reach live accounts through Alpaca MCP if it's configured that way, which our hard limits forbid. Data comes from unofficial Yahoo endpoints. |
| [HKUDS/Vibe-Trading](https://github.com/HKUDS/Vibe-Trading) (about 39k stars) | A full agent app (web UI, CLI, MCP server): research reports, natural-language backtests, a 478-alpha "alpha zoo", paper portfolios, and 19 broker connectors with live-trading mandates. | MIT | Versioned research artifacts (dated conclusions you can diff and revise). We already get this from git plus DECISIONS.md. Also its "Ground" step: print the data source and dates on every run card. Our reports carry `data_window`; we could add the source URL. | It's a large surface (Docker, frontend, LLM keys, broker connectors with live execution). Natural-language backtests invite the unregistered, many-trial searching our protocol exists to stop. Not for us. |
| [mvanhorn/last30days-skill](https://github.com/mvanhorn/last30days-skill) (about 78k stars) | Researches a topic across Reddit, X, YouTube, HN, Polymarket and the web over the last 30 days, then writes a cited brief. | MIT | A quick way to collect what traders are saying before a pre-registration. Context only, never evidence. | It's already installed user-wide here (the SessionStart message says it has no keys). It needs a ScrapeCreators or OpenAI key, and its reranker sends topics and snippets to whichever LLM key is in the shell. Keep keys out; no change proposed. |
| [aitmpl.com](https://www.aitmpl.com/) (davila7/claude-code-templates, about 31k stars) | A catalog of about 2,100 Claude Code components (agents, commands, hooks, settings, MCPs, skills), installed with `npx claude-code-templates@latest --agent …`. | open source; no license stated on the page | Nothing specific to trading. Possibly the `secret-scanner` hook idea, but CI already runs gitleaks. | `npx …@latest` runs unpinned third-party code with your permissions. Don't install from it without reading the component first. |

**`backtest-expert` gates worth copying into our study verdicts, as code rather than prose:**
- `NOT_EVALUABLE` below 30 trades;
- `VALIDATION_REQUIRED` when there's no slippage stress, the test is under 5 years, or the result is "too good";
- `REJECT` on negative expectancy.

Our GO bars already cover most of this. A `too_good` flag (say, Sharpe above 3 on daily data) that forces a look-ahead audit before anyone celebrates would be a cheap addition.

## Proposed next steps (each needs David's yes)
1. Install the slow-turn-retro hook in dry-run mode, after checking how it interacts with the watcher hook.
2. Port `min_track_record_length` into `validation.py`, with a test. It's small and needs no approval beyond a PR; I'll do it if asked.
3. Add a `too_good` audit flag to the shared report builder.
