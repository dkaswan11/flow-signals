# AI decision layer: design

Status: design plus a tested harness (2026-11-28). Paper only: no broker, no orders.
Pre-registered baselines: `meta_logit_tr`, `meta_gbm_tr` (`preregister.META_FILTER`).

## Goal
David asked: "what if we incorporate AI decision making into the bot?" The honest version
of that question is narrow. Given a candidate trade that our own rules produced, can a model
decide take / skip / size better than the rule alone, **out of sample, after costs**? AI
earns a place only by beating a simpler baseline on that test.

## Data shape (typed records, `flow_signals.ai.records`)
- `DecisionInput`: `asof` (decision time, UTC), `strategy`, `symbol`, `side`, `features`
  (name → number or bool, all known at `asof`), `context` (short text, optional, also
  point-in-time), `rule_action` (what the rule alone would do).
- `Decision`: `action` (`take` | `skip`), `size_mult` (0–1, never above the rule's size),
  `confidence` (0–1), `rationale` (short text), `model_id`.
- `CallRecord`: one per model call. Timestamp, model, the full input, the raw output, the
  parsed decision, token usage, cost in USD, and errors. Appended to
  `data/ai/calls.jsonl` (gitignored). Keys are never logged.

## Candidate roles, ranked
1. **(a) Meta-filter over existing signals** (rank 1). Input: one candidate trade from a
   rule plus regime features (score items, VWAP z, relative volume, CVD, ATR, GEX and VIX
   percentiles). Output: take / skip / size. The cheapest to test honestly, because the
   candidates and features already exist and a non-LLM baseline can be walk-forwarded over
   eight years. Ranked first because it can be falsified now.
2. **(b) LLM forecaster for Kalshi/event markets from point-in-time news** (rank 2). The
   highest ceiling (language is where LLMs add information our numeric rules can't), but it
   needs a point-in-time news archive and is fully exposed to look-ahead. It goes to forward
   paper only.
3. **(c) LLM risk reviewer that vetoes rule-breaking trades** (rank 3). Useful as a safety
   net, but our rules are already enforced in code (risk limits, kill switches), so its
   marginal value is small. Cheap to run forward next to (a) as a second opinion.

## The core risk: look-ahead
An LLM has read the future in its training data. Backtesting it on 2018–2025 bars asks it
to "predict" events it may remember. So:
- **Backtests of an LLM use only data dated after the model's training cutoff plus a
  buffer** (`ai.guard.BUFFER_DAYS`, 60). The guard raises `LookaheadError` otherwise.
- A model with no recorded, sourced cutoff in `ai.guard.TRAINING_CUTOFFS` cannot be
  backtested at all: forward paper only.
- Forward paper decisions must be made at or after `asof`, never back-filled.
- Prompts carry no future-dated text, and features are the same point-in-time values the
  rule used.

## Order of work
1. **Non-LLM baseline first** (pre-registered). L2 logistic and a small gradient-boosted
   tree over the PB-TR candidates, walk-forward by the confluence blocks, 1× costs. Bars:
   Sharpe ≥ 0.7, beats the unfiltered candidates by ≥ 0.3, DSR ≥ 0.95 over all 53 trials.
2. **LLM meta-filter**: it has to beat the better baseline, and only on post-cutoff data or
   forward paper.
3. **Forward paper test** (`scripts/ai_paper.py`): reviews each logged VRP paper entry and
   records the model's take/skip next to the rule's. Off by default.

## Harness (`flow_signals.ai`)
- `DecisionModel` protocol with two implementations:
  - `MockModel`: deterministic and offline, for tests and dry runs.
  - `ClaudeModel`: the official `anthropic` SDK (optional extra `ai`), imported lazily, with
    the client injected so tests use a fake. Default model `claude-opus-5-5`, with
    server-side refusal fallbacks on.
- The output must be strict JSON; anything unparseable becomes `skip` (fail closed).
- Keys: `ANTHROPIC_API_KEY` from the environment or `C:/Users/kaswa/dev/trading/.env`
  (override with `AI_ENV_FILE`). David adds it himself. The code never prints, logs or
  commits it.
- Cost: `CostLedger` enforces a hard daily cap (default $1.00, `AI_DAILY_CAP_USD`) before
  each call, from a worst-case estimate (input tokens + `max_tokens` at list price). It also
  records the actual cost. Over the cap, the call is refused and the decision is `skip`.

## Baseline result (2026-11-28)
Both pre-registered baselines are **NO-GO**. Over the PB-TR breakout candidates
(walk-forward 2018-01 → 2025-11, 1× costs):
- The unfiltered candidates have a Sharpe of −1.26.
- L2 logistic: −0.74 on 232 trades. Small GBM: −0.58 on 470 trades.
- Both lose less only because they trade less. Gross P&L per trade does not improve.
- The holdout is negative for both.

So the problem is the candidates, not the filter: when the rule's trades have no edge after
costs, a take/skip layer can only shrink the losses. An LLM meta-filter on these candidates
isn't worth paying for. Role (a) becomes worth trying only on a candidate set with positive
expectancy. The VRP butterfly is the only one so far, which is why the forward paper review
targets it.

## Status of the forward test
Ready to switch on, not switched on. It needs (1) David's `ANTHROPIC_API_KEY` in `.env`
and (2) his yes to a scheduled run (NEEDS_DECISION.md). Until then it runs with `MockModel`.
