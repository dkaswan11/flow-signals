# flow-signals results

Updated 2026-11-28. Paper only: no orders were sent to any broker. Rules are frozen in `src/flow_signals/preregister.py` before each family's data was fetched. There are **60 pre-registered trials** (`trial_count()`), and intervals do not adjust for that many tries. Holdout is the last 30% of each series with an embargo unless a row says walk-forward. Costs:
- Crypto: Coinbase Advanced US / Kraken Pro retail taker fees.
- US ETFs: $0 commission, 1 bp half-spread + 1 bp slippage per side (1×), stressed at 2×.

Reports are in `reports/`; regenerate with `make backtest`. The intraday and Kronos studies need local data first (see "Reproduce").

## Verdicts

| Family | Trial | Holdout result (1× costs) | Bar | Verdict |
| --- | --- | --- | --- | --- |
| Crypto order flow | imbalance, CVD, absorption, large prints (8 cells) | ICs −0.045 to ~0; e.g. CVD 1h Coinbase gross +$883, net −$39,413 | > 0 after fees | **no edge** (taker fees on high turnover) |
| Options flow | `opt_equity_pc` SPY | Sharpe 0.33 [−0.59, 1.34], 346 trades, 2015-11 → 2019-10 (public Cboe file ends 2019-10-04) | buy-hold 0.90 | **no edge** |
| | `opt_skew_25d` SPY / AAPL / book | 0.34 [−0.28, 1.03] / 0.17 [−0.49, 0.81] / 0.26 [−0.39, 0.91] | buy-hold 0.83 / 0.94 | **no edge**. QQQ dropped as pre-registered: no 20–30 delta rows in the DoltHub table |
| | `opt_gex` snapshot | one session of chains (SPY net GEX −$1.35B per 1% on 2026-11-27) | n/a | not a return test |
| GEX | S1 `gex_vol_filter` | Vol prediction PASSES: partial ρ −0.144 (abs move) and −0.286 (range) after RV20 + VIX controls, n = 1,170. Overlay Sharpe 0.65 vs buy-hold 0.69 (Δ −0.04 [−0.25, +0.16]); VIX overlay 0.73, RV overlay 0.75 | partial ρ ≤ −0.10 AND Sharpe ≥ BH + 0.10 | **NO-GO** as a trade; useful vol feature |
| | S2 `gex_open_reversal` | 216 trades, Sharpe −1.36 [−2.45, −0.21]; vs no-gamma Δ −0.06 [−0.31, +0.18]; random entries p = 0.80 | Sharpe ≥ 0.5, ≥ 100 trades, beats no-gamma by 0.3 | **NO-GO** |
| | S3 `gex_lasthalf_momentum` | 18 trades, Sharpe −0.51 [−1.44, +0.48]; the gate cuts unconditional late momentum's loss (−3.75 → −0.51) | same | **NO-GO** (too few trades, still negative) |
| | S4 `gex_flip_cross` | not run | needs ≥ 120 sessions of OI | **BLOCKED**: archive started 2026-11-27 (`data/archive/occ/`) |
| Confluence | 12 configs (MR/TR × k4/k5 × gex/nogate/vix), walk-forward 2018-01 → 2025-11 | MR loses before costs in every config (gross −$368 to −$1,043). TR no-gate gross +$1,836 over 1,723 trades (~1 bp per trade), net −$2,145. The GEX gate cuts TR gross to −$85. Best Sharpe −0.47 (TR k5 VIX); DSR 0.0; PBO 0.0 (stable ranking of losers) | Sharpe ≥ 0.7, beats no-gate by 0.3, DSR ≥ 0.95 | **NO-GO**; the GEX gate hurts |
| | holdout 2025-12 → 2026-11 (run once) | MR −$1,006 to −$1,166; TR −$145 to +$19 (5–110 trades) | holdout Sharpe ≥ 0.5 | **NO-GO** |
| VRP (new) | `vrp_fly_all`: short SPY iron butterfly (ATM straddle, ±2% wings, 7–45 DTE), weekly, 2019-05 → 2026-11, holdout from 2024-10-21 | 108 trades, Sharpe 0.54 [−0.95, 1.94]; in-sample −1.09 | Sharpe ≥ 0.5, CI low > 0, ≥ 40 trades | **NO-GO** |
| | `vrp_fly_gex`: same, only when prior-close GEX percentile ≥ 0.5 | 50 trades, Sharpe 0.93 [−0.48, 2.23]; vs ungated Δ +0.39 [−0.47, +1.30]; **vs VIX gate Δ −0.72 [−1.45, −0.08]** | also beat ungated by ≥ 0.3 | **NO-GO**: GEX adds nothing beyond VIX |
| | `vrp_fly_vix`: same, only when prior-close VIX percentile ≤ 0.5 | 49 trades, **Sharpe 1.65 [0.37, 2.92]**, +$8,502 on $10k; 1.54 at 2× costs; win rate 67%, worst trade −$618 | same as `all` | **GO on the frozen bar, but not an edge yet**: DSR over 36 trials 0.77 (< 0.95); full-span 2020–26 Sharpe 0.42 (DSR 0.08); in-sample −0.36; lost in 2023 (−$1,707) and 2024 (−$2,768), won 2025–26 (+$9,040). One regime carries it. Next step is a forward paper test only. An independent code review found no look-ahead or P&L error (settle matches the SPY close on all 358 trades; gates read the prior session) |
| | `vrp_fly_ts`: same fly, only when the prior session's VIX/VIX3M < 1 (contango; CBOE public VIX3M history), frozen before VIX3M was fetched | 100 trades, Sharpe 0.60 [−0.83, 1.95]; vs ungated +0.05 [−0.32, +0.37]; vs VIX-level gate −1.05 [−1.98, −0.20]. The gate is on 93% of holdout weeks, so it barely filters. DSR 0.06 over 58. Halves −0.06 / +0.15. In-sample −1.01 vs ungated −1.09 | VRP bar + beat ungated by 0.3, DSR ≥ 0.95, both halves > 0 | **NO-GO**: contango is the normal state, so it adds no information |
| Eclipse proxy (new) | HA colour variants `ha` / `sha` / `ha_trend` as daily long-flat rules (12 cells) | 11 of 12 NO-GO. ETH `ha_trend` −0.54 vs buy-hold −0.65 clears +0.10 but still loses money. Diagnostic: HA colour agrees with a look-ahead trend label on 63–75% of bars (smoothed 71.5–75%), but next-bar hit rate is 49–52% (the base rate) | beat buy-hold by ≥ 0.10 | **NO-GO**: the "71% accuracy" is reproduced by a trivial smoother with no skill (docs/ECLIPSE_EVAL.md) |
| | `conf_tr_<v>`: HA colour as a confluence filter, walk-forward 2018-01 → 2025-11 | No filter −0.84 [−1.49, −0.13]; ha −0.76, sha −0.66 [−1.29, +0.05], ha_trend −0.74. sha vs no filter +0.18 [+0.06, +0.30] (losses trimmed, not enough). DSR ≈ 0.01. Holdout: all −0.55 to −0.77 | Sharpe ≥ 0.7, beats no-filter by 0.3, DSR ≥ 0.95 | **NO-GO** in every variant |
| AI meta-filter (new) | `meta_logit_tr`, `meta_gbm_tr` over PB-TR candidates (k=4, no gate), walk-forward 2018-01 → 2025-11 | Unfiltered −1.26 (1,723 trades, gross +$1,836, net −$2,145). Logit −0.74 [−1.42, −0.02] on 232 trades; GBM −0.58 [−1.20, +0.11] on 470. They cut losses by trading less, not by picking better trades (logit gross per trade ≈ $0.35 vs $1.07 unfiltered). DSR < 0.001. Holdout: −0.94 (15 trades), −1.83 (59) | Sharpe ≥ 0.7, beats unfiltered by 0.3, DSR ≥ 0.95 | **NO-GO**. An LLM filter would have to beat this, and these candidates have no edge to find |
| Kronos | `kronos_small_1d`, BTC/ETH/SPY/QQQ from 2024-07, frozen `KRONOS_KEEP` walk-forward (opponent = the previous fold's best baseline) | BTC −4.30 vs −0.40, edge −3.91 [−5.84, −2.32]; ETH −2.28 vs −0.07, edge −2.21 [−3.79, −0.70]; SPY 0.62 vs 0.34, edge +0.28 [−1.14, +1.55]; QQQ 0.47 vs 0.09, edge +0.38 [−1.47, +1.99]. Full span vs buy-and-hold: SPY 0.43 vs 0.78, QQQ 0.55 vs 0.60. BTC had no skill even before costs (up-call days −3.0 bp vs +6.7 bp flat; IC −0.017) | edge ≥ 0.10 with lower bound > 0 (Bonferroni over 4) | **DROP**: no symbol passes; it loses heavily on crypto and trails buy-and-hold on the ETFs |
| Calendar (new) | `tom_1d` SPY / QQQ: long the last trading day of the month and the first three of the next (McConnell & Xu 2008 window), MOC fills, holdout = post-publication 2009-01 → 2026-11 | SPY 0.39 vs buy-hold 0.83, edge −0.44 [−0.95, +0.04]; QQQ 0.51 vs 0.95, edge −0.44 [−0.92, +0.03]. Negative in both halves. DSR 0.25 / 0.43 (over 57). Window days still earn a little more (SPY 7.1 vs 5.6 bp/day, QQQ 10.5 vs 7.3), but at 19% exposure that can't match holding every day. Pre-publication 2000–08 it did beat buy-hold (0.28 vs −0.04; 0.16 vs −0.16) | edge ≥ 0.10, paired CI low > 0, DSR ≥ 0.95, beats buy-hold at 2×, both halves > 0 | **NO-GO**: the effect has decayed since publication |
| | `fomc_1d` SPY / QQQ: long each scheduled FOMC announcement day, close to close (Lucca & Moench 2015 pre-FOMC drift; 223 dates from federalreserve.gov), holdout = post-sample 2011-04 → 2026-11 | SPY 0.20 vs buy-hold 0.82, edge −0.62 [−1.26, −0.01]; QQQ 0.43 vs 0.88, edge −0.45 [−1.09, +0.14]. Negative in both halves. DSR 0.06 / 0.25. Announcement days still earn more (SPY 12.2 vs 5.3 bp, QQQ 25.3 vs 6.7), but at 3% exposure that is far below the paper's ~49 bp. In-sample 2000–2011-03 it beat buy-hold (SPY 0.71 vs 0.17) | same five conditions | **NO-GO**: the effect has largely decayed since publication |
| Funding carry (new) | `carry_1d` BTC / ETH: long spot + short USD-M perp when the trailing 30-day funding mean > 0 (Binance public data as the rate proxy; Kraken spot + futures fees), holdout 2023-01 → 2026-10 | Sharpe 4.70 [2.71, 9.66] / 5.78 [3.42, 12.49], 5.8% / 6.4% a year on notional, DSR 0.99 / 1.00 | Sharpe ≥ 1.0, CI low > 0, DSR ≥ 0.95, > 0 at 2×, both halves > 0 | **GO on the frozen bar, but not an edge** (post-hoc, docs/CARRY.md): the bar compared it to zero-rate cash. Against T-bills (4.6%), with a third of notional as perp margin, the excess is −0.2% / +0.2% a year. Funding has faded to ~0 in 2026, and a 59–70% 30-day rally would liquidate an unattended 3× short. Not promoted |

## Post-hoc change, disclosed
**Carry (2026-11-28).** After `carry_1d` passed its frozen bar, T-bill and margin diagnostics were added (`scripts/carry_diagnostics.py`). They don't change the frozen verdict. They show the bar was too lenient for a market-neutral strategy, so from now on such trials pre-register excess return over T-bills at realistic capital.

Commit `4fead3bc` stopped padding the weekly VRP series with zero weeks across the DoltHub data gap (2019-06 → 2020-01). It was made after the VRP results were seen, at a code reviewer's request. It moves only the in-sample and full-span numbers (full-span VIX-gate Sharpe 0.40 → 0.42, in-sample −0.34 → −0.36); the holdout figures and every verdict are unchanged.

## What a cheaper cost model would change

SPY's real half-spread is about 0.2 bp, not the pre-registered 1 bp. This is a diagnostic, not a new trial. The only config with positive gross is TR without a gate. At about 1 bp round trip it nets roughly $0 over eight years. Nothing here turns positive at realistic costs.

## Corrections made to salvaged code
- `bs.gamma` lacked the dividend discount e^(−qT).
- The options snapshot priced 0 contracts (Yahoo expiry stamped 00:00 UTC; it also used only the nearest expiry).
- Alpaca "regular-hours" bars on 13:00 early-close days included post-market prints, so half days were never detected. The NYSE early-close table is in `calendar.py`.

## Reproduce
- Daily panels are committed. Rebuild them with `scripts/build_options_panels.py` and `scripts/build_gex_panels.py`.
- Minute data: `python scripts/fetch_alpaca_bars.py`. This needs David's free Alpaca paper keys in `C:/Users/kaswa/dev/trading/.env.alpaca` (set `ALPACA_ENV_FILE` to use another path); it reads market data only and sends no orders. The data is gitignored.
- Kronos: `PYTHONPATH=src ../vendor/kronos-venv/Scripts/python.exe scripts/run_kronos.py ../vendor/Kronos` (separate CPU torch environment).
- Daily OI archive: `python scripts/collect_gex_snapshot.py` (skips weekends and NYSE holidays). Registered as the Windows task "flow-signals OCC archive" (weekdays 08:30 local, via `scripts/run_occ_archive.ps1`, log in `logs/`), approved by David 2026-11-27. Free OCC source, no account.
- VRP: chains come from `scripts/fetch_dolt_fly.py data/raw/vrp/spy_chains.csv` (DoltHub, free, no account); a frozen copy is committed at `data/processed/vrp_spy_chains.parquet`. `python -m flow_signals.studies.vrp` writes `reports/vrp.json` (verdicts, per-year P&L, DSR) and `reports/vrp_trades.csv`.
- Kronos verdict: `python -m flow_signals.studies.kronos_keep` writes `reports/kronos_keep.json`.

## Blocked
- `BLOCKED: gex_flip_cross` needs ≥ 120 sessions of archived OCC open interest (free; run the collector daily). ORATS history ($599 one-time, per orats.com) would shortcut this, but only with David's OK.
- Alpaca paper *trading* and Public.com stay unused. Nothing here earned a forward paper test.
