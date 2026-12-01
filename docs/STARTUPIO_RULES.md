# Close-confirmed support and a weekly trend filter (rules suggested by the startup.io guides)

**Verdict: both are DROP.** Neither rule makes a losing playbook profitable, and neither adds gross edge per trade. The trend filter's better Sharpe ratios come from taking about half the trades, not from better trades. All 11 pre-registered trials fail their bars.

## Where the rules come from, and the license line
- **Origin.** David bought one month of a commercial TradingView indicator suite (startup.io). Its guides are saved privately in the trading folder and are not copied here. They describe a discretionary confirmation stack in plain language, with no formulas, code or backtests.
- **The two rules.** Two pieces of that advice are generic, publicly known trading rules:
  - "a level only breaks on a candle close, not a wick, with a buffer zone around it";
  - "check the higher-timeframe trend first, weekly preferred".
  We wrote and named these ourselves (`sr_close_confirm`, `htf_trend`).
- **What this is not.** It is not a port, decompile or reconstruction of any of their invite-only indicators, and none of their formulas, code or outputs are used. Their terms forbid derivative works of the software, and we don't make any. Their other panes, the shapes, the scanner and the Discord themes have no public rule to implement, so they are not tested.

## The rules (frozen in `src/flow_signals/preregister_srhtf.py`, commit c08a5da, 2026-12-01 10:58 ET, before either was computed)

The code was committed in c5630d7 (11:00 ET), and the study ran once (`python -m flow_signals.studies.srhtf` writes `reports/srhtf.json`).
- **`htf_trend`.** The last completed weekly close against the 10-week SMA of completed weekly closes, giving up or down. It is unknown until 10 weeks exist and is known from the first bar after the week closes. SPY uses ISO weeks of NYSE sessions; crypto uses Monday-to-Sunday UTC weeks.
- **`sr_close_confirm`** (SPY 5-minute bars). The bar's low came within 0.25 ATR5 of a support (PDL, prior VAL, prior POC, ORB low, prior-week low) and its close held at or above it. A wick through support doesn't count as a breach.
- **Trial count.** 11 trials, 96 program-wide.
- **Unchanged from earlier tests:** the confluence engine, nogate, the sizer, SPY costs, the walk-forward with k ∈ {4, 5} picked per train window, and the holdout (2025-12-01 → 2026-11-26, run once); and the ADR/ADD data, costs and GO checks for crypto.

## Results (net of costs, 1× slippage)

### SPY add-ons (walk-forward 2018-01 → 2025-11, then holdout)
| Trial | WF trades / net / Sharpe | Without the change | Holdout Sharpe (with / without) | Bar |
| --- | --- | --- | --- | --- |
| PB-MR + weekly trend up | 1,557 / −$4,379 / −6.21 | 2,203 / −$5,104 / −6.92 | −6.31 / −7.30 | **fail** (holdout < 0, DSR 0.00) |
| PB-TR + weekly trend up | 738 / −$1,232 / −0.97 | 1,059 / −$1,238 / −0.84 | −0.15 / −0.77 | **fail** (holdout < 0, DSR 0.00) |
| PB-MR, item 2 → close-confirmed S/R | 2,704 / −$5,261 / −8.15 | 2,203 / −$5,104 / −6.92 | −8.51 / −7.30 | **fail** (worse) |

- **k.** k = 5 was picked in every walk-forward block for all three.
- **Gross profit per trade with the trend filter.** PB-MR −$0.53 against −$0.47 without; PB-TR +$1.22 against +$1.34 without.
- **What that means.** The filter removes trades roughly at random with respect to their outcome, so the playbooks lose less only because they trade less.
- **PB-TR.** With the filter it is the closest call: holdout −$26 net on 78 trades, positive before costs. But it fails its own bar, the walk-forward Sharpe is worse than without the filter, and DSR is 0.00.

### Standalone S/R bounce (SPY, PB-MR exits)
| | Trades | Net | Sharpe |
| --- | --- | --- | --- |
| Walk-forward period (OOS) | 3,297 | −$7,747 | −9.03 |
| Holdout | 397 | −$1,445 | −7.86 |
| VWAP-fade baseline, holdout | 361 | −$1,644 | −7.30 |

It fails 3 of 4 checks: holdout below 0, below the baseline's Sharpe, and DSR 0.00. The setup fires on 18% of 5-minute bars (37,593 of 213,075), so on its own it is not selective.

### The trend filter on Oncha1nd's ADR V7 and ADD v4.0 (Binance perps, lowcost venue, 2020-01 → 2026-10)
| Rule | BTC trades / gross bp / net Sharpe | ETH trades / gross bp / net Sharpe | GO checks passed (of 7) |
| --- | --- | --- | --- |
| ADR V7, unfiltered | 4,569 / −2.1 / −6.59 | 4,423 / −1.7 / −4.76 | |
| ADR V7 + weekly trend | 2,209 / −0.8 / −4.14 | 2,068 / −3.5 / −3.28 | 2 / 2 |
| ADD v4.0, unfiltered | 10,985 / −0.3 / −10.80 | 10,358 / +0.6 / −7.96 | |
| ADD v4.0 + weekly trend | 5,268 / −0.6 / −7.33 | 4,833 / +0.6 / −4.81 | 2 / 2 |

- **Gross.** The filtered rules' gross daily 95% intervals all include or sit below 0 (for example ADR ETH [−6.1, −0.1] bp/day).
- **The paired "edge" over the unfiltered rule.** It is positive, but only because half as many trades pay costs.
- **Every filtered rule** is net negative in both halves, and DSR is 0.00.

## Verdict
- **`sr_close_confirm`: DROP.** It doesn't work standalone, and swapping it in for PB-MR's location item makes things worse.
- **`htf_trend`: DROP.** It doesn't work as a filter on PB-MR, PB-TR, ADR or ADD.
- **Not tested, by design:**
  - An oscillator "oversold" point: PB-MR already counts VWAP z ≤ −1.
  - A Fed balance-sheet (QE/QT) regime gate: too slow for intraday playbooks; see the note in NEXT_RESEARCH.md.
  - The scanner, shapes and other panes: they have no public rule.
- **For David's month of access.** This says nothing about the paid indicators themselves, which can only be judged by using them by hand. It does say that the two generic rules the guides teach add no edge to our playbooks or to Oncha1nd's scripts after costs.
