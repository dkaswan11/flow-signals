# VRP: short SPY iron butterfly, gated by dealer gamma

Frozen 2026-11-27, before any option chain for this study was fetched. Rules live in
`preregister.VRP_FLY`; trials `vrp_fly_all`, `vrp_fly_gex`, `vrp_fly_vix` (36 total).

## Why
GEX S1 passed as a volatility predictor: positive dealer gamma at the prior close predicts
smaller next-day moves and ranges, beyond RV20 and VIX (partial ρ −0.14 / −0.29). As a
sizing overlay on SPY it did not beat VIX or RV sizing. The direct way to monetize a
vol forecast is to sell options when the forecast is calm. This asks whether that works.

## Trade
- Entry: the first DoltHub `option_chain` date in each ISO week (the table has about
  three dates a week), at that day's closing quotes. Sell at bid, buy at ask.
- Expiry: the nearest listed expiry 7–45 calendar days out (the table lists a few
  expiries per date, usually about 2 and 4 weeks out).
- Legs: short call and put at the listed strike nearest spot; long wings at the listed
  strikes nearest ATM × (1 ∓ 2%), at least one listed strike away. Max loss is bounded.
- Hold to expiry. Settle on SPY's raw close on or before expiry; each in-the-money leg
  pays $0.02/share to close. Commission $0.65 per contract per leg, open and close.
- Size: 1 butterfly per entry; returns are on $10,000 capital. Positions can overlap.

## Gates (prior session)
- `all`: no gate.
- `gex`: SqueezeMetrics GEX trailing-252 percentile ≥ 0.5.
- `vix`: VIX trailing-252 percentile ≤ 0.5 (the control GEX must beat).

## Evaluation
- Holdout: last 30% of entries by date; in-sample entries whose expiry lands within 45
  days of the split are dropped (embargo).
- Bars at 1× costs on the holdout: Sharpe ≥ 0.5 with bootstrap CI low > 0, ≥ 40 trades.
  GEX adds value only if `gex` beats `all` by ≥ 0.3 Sharpe. 2× costs reported as stress.
- Sharpe is on weekly P&L (expiries booked to their week), annualized by √52.

## Known limits
- DoltHub quotes are end of day; a real fill at the close may differ.
- The table's strike ladder is sparse (about $10 apart near the money in 2024), so the
  "2%" wing is approximate.
- Early assignment and pin risk are ignored; SPY options are American.

## Forward paper test (frozen 2026-11-27, before any forward quote was logged)
`vrp_fly_vix` passed the holdout bar but not deflation or stability checks, so the next
step is a forward test of the unchanged rule. No broker and no orders: a local ledger.
- `scripts/paper_vrp.py`, run after 16:15 ET. On the first NYSE session of each ISO week it
  logs the fly from Yahoo's closing quotes (free, research-only), gate on or off. Every run
  settles expired rows on SPY's close. Ledger: `data/paper/vrp_ledger.csv`.
- Tenor: the backtest's DoltHub table only lists expiries 10–18 days out (median 14), so
  the paper test takes the expiry nearest 14 days within 10–18 (`VRP_PAPER`). Taking
  Yahoo's nearest weekly (7 days) would test a different trade.
- Verdict after 26 settled gated trades (about a year at the backtest's gate-on rate):
  KEEP only if the mean 1× P&L per trade is > 0 and its one-sided 95% t lower bound > 0.
- Runs as the Windows task "flow-signals VRP paper ledger" (weekdays 16:20 via `scripts/run_paper_vrp.ps1`; no-op except on entry days), approved by David 2026-11-27.
- Operations (code review, 2026-11-28): each fetch retries 3 times with backoff; a due
  week that cannot be logged prints `DUE BUT SKIPPED: <reason>` in `logs/paper_vrp.log`;
  the ledger is written to a temp file and swapped in, so a crash cannot truncate it. A
  second trigger at 19:00 is a same-day backstop (the dedupe makes it a no-op once the
  16:20 run has logged). The task runs only while David is logged on (a locked screen is
  fine); a week missed while logged off is lost, not back-filled, so the entry rule stays
  the frozen one.
- The frozen KEEP test treats weekly trades as independent, but 14-day holds overlap, so
  it is optimistic compared with the backtest's block bootstrap. Read a KEEP with that in mind.

## Term-structure gate (`vrp_fly_ts`), frozen 2026-11-28 14:16 ET (9e00755), run once 14:18 ET
- **Rule.**
  - The same book, holdout split, weekly series and costs as `vrp_fly_*` (`studies/vrp.py`
    unchanged).
  - Trade only when the prior session's VIX close / VIX3M close is below 1, i.e. in
    contango.
  - VIX3M is CBOE's public daily history (`scripts/fetch_vix3m.py`).
- **The bar.**
  - The VRP holdout bar.
  - Beat the ungated fly by ≥ 0.3.
  - DSR ≥ 0.95 over 58 trials.
  - The paired edge is > 0 in both halves.
  - The VIX-level gate is reported but is not the benchmark, because it was picked after
    its holdout was seen.
- **Result: NO-GO** (`reports/vrp_ts.json`).
  - 100 trades, Sharpe 0.60 [−0.83, 1.95], against 0.54 ungated.
  - Edge vs ungated +0.05 [−0.32, +0.37]. Halves −0.06 / +0.15. DSR 0.06.
  - The gate is on 93% of holdout weeks and 95% of in-sample weeks. Contango is simply the
    normal state, so the gate drops only a handful of trades.
  - It is clearly worse than the VIX-level gate: −1.05 [−1.98, −0.20].
  - The rebuilt book reproduces the frozen numbers exactly: ungated 0.541 over 108 trades,
    VIX gate 1.648 over 49.

