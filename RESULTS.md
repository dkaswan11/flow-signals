# flow-signals results

Updated 2026-11-27. Paper only: no orders were sent to any broker. Rules are frozen in `src/flow_signals/preregister.py` before each family's data was fetched. There are **36 pre-registered trials** (`trial_count()`), and intervals do not adjust for that many tries. Holdout is the last 30% of each series with an embargo unless a row says walk-forward. Costs:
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
| Kronos | `kronos_small_1d` BTC/ETH/SPY/QQQ | not scored yet | keep-or-drop (`KRONOS_KEEP`, frozen before scoring): 4 consecutive folds; on each test fold Kronos must beat the baseline that was best on the previous fold by ≥ 0.10 Sharpe, lower bound > 0 (Bonferroni over 4 symbols), at 1× costs | **PENDING**: rerun approved; starts when the perps walk-forward frees memory. Optional signal: dropped if it fails |
| ADR V7 (2026-11-30) | Oncha1nd's Axum ADR V7, faithful port, author defaults (2SD only). BTC/ETH perps 1m, 2020-01 → 2026-10; 3 variants × 2 symbols + 2 SPY confluence trials (`preregister_adr`, 72 trials program-wide) | Primary `adr_2sd_tv`: BTC 4,569 trades, **gross −2.1 bp/trade** (Sharpe −0.93), net −15.7 bp at 0.05% taker (Sharpe −6.6); ETH 4,423 trades, gross −1.7 bp, net −15.3 bp (Sharpe −4.8). Taker-delta and 1SD+2SD variants are the same or worse. Every year negative. DSR 0.00. As a 7th PB-MR item on SPY: holdout Sharpe −7.08 vs −7.30 without | 7 GO checks at the lowcost venue (Sharpe ≥ 1, CI > 0, both halves, DSR ≥ 0.95, beats naive fade, 2× slippage) | **DROP** (loses before costs; fails 5 of 7 on both symbols; confluence trial fails). See docs/ADR.md |
| ADD v4.0 (2026-12-01) | Oncha1nd's Axum ADD "1D + 2D Auction Sweep", latest public version, faithful port, author defaults. Same data, costs, engine, GO checks and confluence trial as ADR; 3 variants × 2 symbols + 2 SPY confluence trials (`preregister_add`, 85 trials program-wide) | Primary `add_v4_tv`: BTC 10,985 trades, **gross −0.3 bp/trade** (Sharpe −0.25), net −14.0 bp (Sharpe −10.8); ETH 10,358 trades, gross +0.6 bp (Sharpe +0.41), net −13.0 bp (Sharpe −8.0). Gross daily 95% CI spans 0 on both; stops only 17–23 bp away, so the ~14 bp round trip eats about a whole R. Every year negative net. DSR 0.00. As a 7th PB-MR item on SPY: holdout Sharpe −7.53 vs −7.30 without | Same 7 GO checks as ADR | **DROP** (no gross edge; fails 5 of 7 on both symbols; confluence fails). Forward paper ledger runs anyway (`scripts/paper_add.py`). See docs/ADR.md |
| ADD variants (2026-12-01) | 8 pre-registered one-change variants of ADD v4.0 attacking the cost-to-stop ratio (5m and 15m bars, a 56 bp stop floor, maker entries with trade-through fills) plus gates (weekly trend + daily breakout, mechanical prior-day sweep, balance day, funding); pooled BTC/ETH books, walk-forward pick 2022–2025-10, holdout 2025-11..2026-10 once (`preregister_add_variants`, 104 trials) | Pre-holdout pooled net Sharpe −0.96 (prior-day sweep) to −12.2; 15m: stops 69–88 bp but gross still +0.3 / +3.3 bp/trade, net −13.5 / −10.4; maker: net −8 bp, gross slightly negative. Walk-forward flat in all 8 blocks (every train Sharpe < 0). DSR 0.00 | WF Sharpe ≥ 1 with CI > 0, DSR ≥ 0.95, ≥ 200 trades, holdout > 0 at 2× slippage | **DROP** (0 of 4). Top 2 (`add_sweep_pd`, `add_15m`) are forward-paper-tested in the ADD ledger. See docs/ADR.md |
| S/R close-confirm + weekly trend filter (2026-12-01) | Two generic rules suggested by the startup.io guides, independently implemented (`sr_close_confirm`, `htf_trend`; not a port of their indicators). PB-MR/PB-TR + trend filter, PB-MR with item 2 → close-confirmed S/R (k ∈ {4,5} walk-forward), standalone S/R bounce, trend filter on ADR/ADD labels (`preregister_srhtf`, 11 trials, 96 program-wide) | Holdout net Sharpe: PB-MR+trend −6.31 vs −7.30; PB-TR+trend −0.15 vs −0.77 (gross/trade not better: fewer trades, not better ones); PB-MR S/R-swap −8.51; standalone S/R −7.86 vs VWAP fade −7.30. ADR/ADD + trend: net Sharpe −3.3 to −7.3, gross ≈ 0; DSR 0.00 everywhere | SPY add-ons: holdout > unchanged and > 0, WF DSR ≥ 0.95. Standalone: ≥ 100 trades, holdout > 0 and > VWAP fade, DSR ≥ 0.95. Crypto: ADR's 7 checks vs unfiltered | **DROP** both (0 of 11 pass). See docs/STARTUPIO_RULES.md |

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
