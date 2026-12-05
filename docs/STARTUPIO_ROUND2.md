# Startup.io ROUND 2: results

No real money without David. Paper only, offline. Pre-registration `docs/STARTUPIO_ROUND2_PREREGISTER.md`
(394c6b8; addendum A with frozen stock dates and the SPAC mask 20a7830); pre-holdout decision
`docs/STARTUPIO_ROUND2_PRE_HOLDOUT.md` (523629a); 14 hypotheses, N2 = 88 configs, cumulative 110,142.
Primary universe = the original 24 stocks; the 15-ticker extension ("all39") is reported beside it.

## Summary

- **One survivor, and a weak one: H2 R5 on single stocks** (strong close above Bravo's Dynamic
  Resistance, exit at the first pink diamond; the round-1 crypto near miss, parameters fixed from
  round 1). Walk-forward 2021-01..2025-05: +353 bp/trade, 822 trades (472 distinct entry dates),
  date-block CI above 0, Sharpe 1.54 vs 0.99 for the equal-weight basket of the same names, well above
  random entries with the same exposure (90th pct +194), +209 bp with a 1-bar delay, +336 at 2x costs,
  DSR 0.93 at N2 (0.11 at the cumulative 110,142), flat plateau over its neighbours (+340..+353).
  One-shot holdout 2025-06..2026-12: **+24 bp/trade (418 trades), +7 at 2x costs: KEEP by the frozen
  rule, but the edge shrank ~15x and sat below random entries with the same exposure (median +46)**.
  On all 39 names the holdout held up better (+170 bp/trade, 650 trades, Sharpe 1.11 vs basket 1.24).
  It goes to the **forward PAPER ledger** (`docs/STARTUPIO_FWD.md`), which is its real test.
- **Multi-timeframe alignment (D6) does NOT help.** Requiring the 4H / daily / weekly bull state on top
  of a 60m trigger cuts trades and LOWERS walk-forward expectancy (60m trigger alone +59 bp/trade,
  Sharpe 1.60; with 2 / 3 / 4 aligned timeframes +18 / +14 / +21 bp, Sharpe 0.13-0.27), and every
  ladder level lost in the holdout. Same on ETFs and crypto. Shorts lose at every level.
- **Overlays:** Mountain-level sizing (H4 F2) beat the basket on Sharpe in both walk-forward (1.12 vs
  0.99) and holdout (0.71 vs 0.61) with smaller drawdowns, but earns less; "hold only while theme_hot"
  (D3) had walk-forward Sharpe 1.34 / drawdown -20% but holdout Sharpe 0.36. Both are risk overlays,
  not edges, and were not forwarded (pre-holdout rule).
- **Dropped:** H3 ranking (loses to plain 60-day momentum everywhere), H1 shorts, theme-gated author
  entries (holdout negative), H6 meta-labeling (marginal in WF), H9 60m entry timing (better per trade
  in WF, mixed and noisy in the holdout), H5 magnitude (Mountain changes precede slightly larger moves;
  too small to trade), all ETF/crypto hypotheses (in-sample-informed, below).
- **Biases:** survivorship (names chosen as today's winners; every comparison is against the same
  names' equal-weight basket and exposure-matched random entries), cross-sectional dependence (pooled
  daily series, date-block bootstrap, distinct entry dates reported), indicator values exported
  after the fact (repaint check pending David's re-export).

## Stock tables (IS = before the first walk-forward block; WF = walk-forward blocks; hold = one-shot holdout)

Ladder rows are descriptive (n = 1 is the 60m trigger alone). R per trade uses a 2-ATR unit when a row
has no stop. "ew_wf_sharpe" is the equal-weight basket of the same tickers over the same window.

### Alignment ladder (primary24, long E1, 60m trigger)

| aligned_tfs | is_trades | is_bp | wf_trades | wf_win | wf_bp | wf_R | wf_sharpe | wf_max_dd | random_p90_bp | hold_trades | hold_bp | hold_sharpe |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 265 | 68.3 | 3158 | 0.41 | 59.07 | 0.103 | 1.6 | -0.1284 | 18.28 | 281 | -19.36 | -0.701 |
| 2 | 50 | 175.68 | 735 | 0.38 | 18.0 | -0.003 | 0.266 | -0.0787 | 24.22 | 52 | -27.3 | -0.761 |
| 3 | 25 | 182.93 | 375 | 0.368 | 13.72 | 0.01 | 0.156 | -0.0513 | 31.06 | 26 | -27.5 | -0.596 |
| 4 | 11 | -9.39 | 194 | 0.33 | 21.23 | 0.012 | 0.132 | -0.062 | 48.09 | 12 | -60.2 | -0.966 |

### Hypothesis rows (primary24)

| row | is_bp | is_sharpe | wf_trades | wf_eff | wf_bp | wf_sharpe | ew_wf_sharpe | wf_ci_daily_bp | random_p90_bp | lag1_bp | cost2x_bp | dsr_n2 | dsr_cumulative | hold_trades | hold_bp | hold_sharpe |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| H1a long E1 | 175.68 | 1.12 | 735 | 420 | 18.0 | 0.266 | 1.086 | [-1.042, 2.369] | 24.22 | 14.39 | 2.91 | 0.3126 | 0.0021 | 52 | -27.3 | -0.761 |
| H1a long E2 | 177.19 | 1.16 | 735 | 420 | 20.08 | 0.307 | 1.086 | [-0.939, 2.432] | 23.35 | 16.61 | 4.99 | 0.3552 | 0.0023 | 52 | -29.82 | -0.874 |
| H1a short E1 | -23.61 | -1.047 | 2806 | 827 | -31.33 | -0.823 | 1.086 | [-6.08, -0.087] | -27.83 | -25.5 | -50.3 | 0.0 | 0.0 | 375 | -68.89 | -0.984 |
| H1a short E2 | -40.92 | -1.379 | 2806 | 827 | -23.81 | -0.659 | 1.086 | [-4.986, 0.555] | -27.4 | -20.56 | -42.72 | 0.0 | 0.0 | 375 | -60.97 | -0.884 |
| H1b long E1 | 182.93 | 0.794 | 375 | 252 | 13.72 | 0.156 | 1.086 | [-0.932, 1.758] | 31.06 | 16.52 | -0.6 | 0.102 | 0.0001 | 26 | -27.5 | -0.596 |
| H1b long E2 | 178.34 | 0.766 | 375 | 252 | 18.94 | 0.211 | 1.086 | [-0.824, 1.786] | 32.74 | 22.7 | 4.62 | 0.103 | 0.0001 | 26 | -20.59 | -0.456 |
| H1b short E1 | -72.24 | -1.507 | 1608 | 615 | -23.33 | -0.476 | 1.086 | [-3.446, 0.778] | -21.54 | -14.48 | -42.66 | 0.0 | 0.0 | 226 | -75.76 | -0.811 |
| H1b short E2 | -93.22 | -1.652 | 1608 | 615 | -18.7 | -0.398 | 1.086 | [-2.894, 0.891] | -21.2 | -11.33 | -37.98 | 0.0 | 0.0 | 226 | -65.58 | -0.707 |
| H1c long E1 | -9.39 | -0.267 | 194 | 153 | 21.23 | 0.132 | 1.086 | [-0.851, 1.615] | 48.09 | 25.88 | 7.63 | 0.007 | 0.0 | 12 | -60.2 | -0.966 |
| H1c long E2 | -9.13 | -0.265 | 194 | 153 | 28.2 | 0.179 | 1.086 | [-0.748, 1.693] | 38.84 | 33.14 | 14.59 | 0.0079 | 0.0 | 12 | -65.07 | -1.038 |
| H1c short E1 | -16.91 | -0.379 | 573 | 294 | -34.68 | -0.495 | 1.086 | [-1.928, 0.357] | -12.27 | -32.12 | -54.58 | 0.0001 | 0.0 | 84 | -102.83 | -0.433 |
| H1c short E2 | -13.61 | -0.412 | 573 | 294 | -30.68 | -0.458 | 1.086 | [-1.706, 0.414] | -11.47 | -31.7 | -50.52 | 0.0001 | 0.0 | 84 | -86.6 | -0.367 |
| H1L long E1 | 127.02 | 0.972 | 540 | 320 | 31.42 | 0.388 | 1.086 | [-0.689, 2.41] | 26.25 | 24.0 | 14.39 | 0.2436 | 0.0005 | 38 | -67.52 | -1.743 |
| H1L long E2 | 128.66 | 0.979 | 540 | 320 | 38.18 | 0.48 | 1.086 | [-0.513, 2.559] | 22.32 | 27.37 | 21.15 | 0.2896 | 0.0007 | 38 | -85.35 | -2.188 |
| H1d long E1 | 131.5 | 0.095 | 174 | 141 | 258.31 | 0.614 | 1.08 | [-0.381, 4.199] | 253.95 | 228.47 | 244.87 | 0.0612 | 0.0002 | 12 | -115.8 | -0.404 |
| H1d long E2 | 132.92 | 0.062 | 175 | 142 | 266.19 | 0.653 | 1.08 | [-0.299, 4.258] | 244.26 | 213.69 | 252.76 | 0.0425 | 0.0001 | 12 | -112.07 | -0.415 |
| H1d short E1 | -130.59 | -0.181 | 462 | 276 | -175.0 | -0.668 | 1.08 | [-7.188, 0.63] | -67.64 | -231.13 | -198.7 | 0.0 | 0.0 | 68 | 31.83 | 0.081 |
| H1d short E2 | -99.22 | -0.142 | 462 | 276 | -140.37 | -0.598 | 1.08 | [-6.301, 0.685] | -62.95 | -199.41 | -163.52 | 0.0001 | 0.0 | 68 | -98.8 | -0.299 |
| H2 R1 W3 both pinks | 167.65 | 0.368 | 724 | 398 | 315.53 | 0.93 | 0.986 | [0.528, 21.39] | 303.86 | 286.4 | 297.93 | 0.654 | 0.0612 | 317 | 71.02 | 0.316 |
| H10 theme-gated R1 W3 both pinks | 235.13 | 0.151 | 172 | 130 | 647.34 | 0.765 | 0.986 | [-0.517, 11.136] | 483.33 | 529.26 | 632.22 | 0.2379 | 0.0033 | 107 | -228.27 | -0.748 |
| H2 R1b W3 first pink | 152.56 | 0.308 | 724 | 398 | 190.06 | 0.934 | 0.986 | [-0.226, 14.748] | 216.31 | 190.47 | 172.46 | 0.4789 | 0.023 | 317 | -72.29 | -0.483 |
| H10 theme-gated R1b W3 first pink | 276.61 | 0.185 | 172 | 130 | 315.34 | 0.841 | 0.986 | [-0.136, 6.371] | 336.27 | 226.88 | 300.22 | 0.2479 | 0.0029 | 107 | -100.48 | -0.448 |
| H2 R5 X0.25% POS0.5 first pink | 228.0 | 0.457 | 822 | 472 | 353.39 | 1.536 | 0.986 | [5.433, 21.92] | 194.3 | 209.18 | 336.33 | 0.9286 | 0.1126 | 418 | 24.12 | 0.185 |
| H10 theme-gated R5 X0.25% POS0.5 first pink | 157.57 | 0.227 | 361 | 226 | 582.0 | 1.487 | 0.986 | [3.856, 15.701] | 247.26 | 413.67 | 567.07 | 0.802 | 0.1287 | 216 | -35.08 | -0.178 |
| EW buy-and-hold (baseline) | None | 0.794 | 0 | 0 | None | 0.986 | None | [2.57, 40.987] | None | None | None | 1.0 | 0.9405 | 0 | None | 0.612 |
| H3 top3 daily | None | 0.543 | 0 | 0 | None | 0.223 | None | [-17.556, 30.166] | None | None | None | 0.8748 | 0.1716 | 0 | None | -0.728 |
| H3 baseline momentum top3 daily | None | 0.743 | 0 | 0 | None | 1.095 | None | [9.415, 83.423] | None | None | None | 0.9995 | 0.8745 | 0 | None | 0.633 |
| H3 top3 weekly | None | 0.529 | 0 | 0 | None | 0.454 | None | [-11.787, 37.374] | None | None | None | 0.8898 | 0.1975 | 0 | None | -0.41 |
| H3 baseline momentum top3 weekly | None | 0.686 | 0 | 0 | None | 1.117 | None | [11.851, 86.6] | None | None | None | 0.9979 | 0.7771 | 0 | None | 0.446 |
| H3 top5 daily | None | 0.504 | 0 | 0 | None | 0.591 | None | [-6.831, 38.257] | None | None | None | 0.9527 | 0.1097 | 0 | None | -0.707 |
| H3 baseline momentum top5 daily | None | 0.587 | 0 | 0 | None | 1.178 | None | [10.733, 71.014] | None | None | None | 0.997 | 0.6152 | 0 | None | 0.706 |
| H3 top5 weekly | None | 0.468 | 0 | 0 | None | 0.752 | None | [-4.656, 44.736] | None | None | None | 0.9197 | 0.1094 | 0 | None | -0.259 |
| H3 baseline momentum top5 weekly | None | 0.577 | 0 | 0 | None | 1.139 | None | [8.777, 68.586] | None | None | None | 0.9957 | 0.5664 | 0 | None | 0.839 |
| H3 top5-bottom5 weekly | None | -0.407 | 0 | 0 | None | 0.15 | None | [-18.017, 27.229] | None | None | None | 0.0 | 0.0 | 0 | None | -0.859 |
| H4 F1 | None | 0.226 | 0 | 0 | None | 1.101 | None | [1.067, 9.147] | None | None | None | 0.3025 | 0.0065 | 0 | None | 0.475 |
| H4 F2 | None | 0.863 | 0 | 0 | None | 1.124 | None | [3.378, 27.137] | None | None | None | 1.0 | 0.9824 | 0 | None | 0.711 |
| H4 F3 | None | 0.596 | 0 | 0 | None | 0.965 | None | [1.294, 23.537] | None | None | None | 0.9897 | 0.4536 | 0 | None | 0.301 |
| H10 hold while theme_hot | None | 0.275 | 0 | 0 | None | 1.344 | None | [4.271, 20.632] | None | None | None | 0.8052 | 0.1185 | 0 | None | 0.357 |

### Alignment ladder (all39, long E1, 60m trigger)

| aligned_tfs | is_trades | is_bp | wf_trades | wf_win | wf_bp | wf_R | wf_sharpe | wf_max_dd | random_p90_bp | hold_trades | hold_bp | hold_sharpe |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 333 | 54.34 | 4766 | 0.403 | 60.9 | 0.098 | 1.788 | -0.0925 | 20.29 | 435 | 11.07 | 0.361 |
| 2 | 58 | 167.34 | 1093 | 0.381 | 23.23 | 0.008 | 0.395 | -0.0573 | 27.15 | 77 | 13.98 | 0.307 |
| 3 | 29 | 283.26 | 562 | 0.377 | 34.36 | 0.044 | 0.406 | -0.0277 | 33.62 | 41 | -5.86 | -0.108 |
| 4 | 11 | -9.39 | 258 | 0.314 | -13.46 | -0.029 | -0.082 | -0.0495 | 43.32 | 15 | -50.99 | -0.472 |

### Hypothesis rows (all39)

| row | is_bp | is_sharpe | wf_trades | wf_eff | wf_bp | wf_sharpe | ew_wf_sharpe | wf_ci_daily_bp | random_p90_bp | lag1_bp | cost2x_bp | dsr_n2 | dsr_cumulative | hold_trades | hold_bp | hold_sharpe |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| H1a long E1 | 167.34 | 0.937 | 1093 | 527 | 23.23 | 0.395 | 1.118 | [-0.509, 1.864] | 27.15 | 14.39 | 9.81 | 0.2373 | 0.0008 | 77 | 13.98 | 0.307 |
| H1a long E2 | 169.73 | 0.979 | 1094 | 527 | 23.67 | 0.423 | 1.118 | [-0.493, 1.894] | 23.29 | 15.38 | 10.26 | 0.2669 | 0.0008 | 77 | 26.13 | 0.598 |
| H1a short E1 | -21.33 | -1.198 | 4450 | 976 | -26.13 | -0.739 | 1.118 | [-5.292, 0.297] | -27.74 | -22.57 | -41.83 | 0.0 | 0.0 | 646 | -62.98 | -0.935 |
| H1a short E2 | -32.32 | -1.444 | 4450 | 976 | -24.46 | -0.747 | 1.118 | [-4.913, 0.276] | -26.21 | -20.68 | -40.12 | 0.0 | 0.0 | 646 | -52.1 | -0.792 |
| H1b long E1 | 283.26 | 0.728 | 562 | 346 | 34.36 | 0.406 | 1.118 | [-0.387, 1.564] | 33.62 | 31.19 | 21.48 | 0.1085 | 0.0001 | 41 | -5.86 | -0.108 |
| H1b long E2 | 279.3 | 0.704 | 562 | 346 | 33.92 | 0.416 | 1.118 | [-0.373, 1.572] | 30.97 | 33.81 | 21.04 | 0.1007 | 0.0001 | 41 | 18.2 | 0.344 |
| H1b short E1 | -75.1 | -1.599 | 2564 | 781 | -24.13 | -0.564 | 1.118 | [-3.303, 0.561] | -23.71 | -20.44 | -40.03 | 0.0 | 0.0 | 404 | -51.28 | -0.695 |
| H1b short E2 | -89.91 | -1.712 | 2564 | 781 | -22.24 | -0.555 | 1.118 | [-3.041, 0.479] | -21.91 | -17.75 | -38.09 | 0.0 | 0.0 | 404 | -47.95 | -0.649 |
| H1c long E1 | -9.39 | -0.363 | 258 | 193 | -13.46 | -0.082 | 1.118 | [-0.72, 0.859] | 43.32 | -1.26 | -26.18 | 0.0033 | 0.0 | 15 | -50.99 | -0.472 |
| H1c long E2 | -9.13 | -0.361 | 258 | 193 | -14.17 | -0.079 | 1.118 | [-0.707, 0.88] | 39.56 | 6.28 | -26.88 | 0.0034 | 0.0 | 15 | -24.69 | -0.238 |
| H1c short E1 | -33.74 | -0.499 | 900 | 418 | -21.24 | -0.354 | 1.118 | [-1.419, 0.573] | -13.57 | -21.86 | -37.59 | 0.0 | 0.0 | 175 | -53.62 | -0.343 |
| H1c short E2 | -32.42 | -0.532 | 900 | 418 | -21.37 | -0.367 | 1.118 | [-1.352, 0.485] | -13.83 | -20.5 | -37.67 | 0.0 | 0.0 | 175 | -42.11 | -0.27 |
| H1L long E1 | 206.56 | 0.994 | 810 | 423 | 17.6 | 0.25 | 1.118 | [-0.722, 1.6] | 26.71 | 15.52 | 2.9 | 0.2181 | 0.0005 | 52 | -33.89 | -0.738 |
| H1L long E2 | 211.5 | 1.017 | 810 | 423 | 21.9 | 0.329 | 1.118 | [-0.617, 1.707] | 24.44 | 19.36 | 7.21 | 0.2563 | 0.0006 | 52 | -36.68 | -0.819 |
| H1d long E1 | 112.18 | 0.132 | 216 | 167 | 423.03 | 1.046 | 1.113 | [0.498, 3.97] | 291.05 | 367.5 | 410.25 | 0.1245 | 0.0008 | 14 | -20.26 | -0.07 |
| H1d long E2 | 117.39 | 0.103 | 217 | 168 | 405.88 | 1.04 | 1.113 | [0.457, 3.933] | 254.51 | 340.0 | 393.12 | 0.0915 | 0.0005 | 14 | -17.06 | -0.061 |
| H1d short E1 | -94.55 | -0.21 | 719 | 394 | -183.75 | -0.772 | 1.113 | [-6.808, -0.084] | -82.98 | -214.83 | -202.82 | 0.0 | 0.0 | 127 | 65.63 | 0.18 |
| H1d short E2 | -66.71 | -0.186 | 719 | 394 | -157.93 | -0.723 | 1.113 | [-6.068, 0.052] | -76.99 | -187.93 | -176.62 | 0.0 | 0.0 | 127 | 27.93 | 0.081 |
| H2 R1 W3 both pinks | 124.81 | 0.355 | 1096 | 503 | 277.67 | 0.827 | 0.812 | [-0.797, 18.706] | 247.98 | 273.99 | 262.65 | 0.6084 | 0.0484 | 496 | 316.07 | 1.216 |
| H10 theme-gated R1 W3 both pinks | 155.57 | 0.128 | 257 | 178 | 686.33 | 0.811 | 0.812 | [-0.296, 10.799] | 384.16 | 667.46 | 672.91 | 0.2298 | 0.0031 | 173 | 177.45 | 0.522 |
| H2 R1b W3 first pink | 102.38 | 0.266 | 1096 | 503 | 170.93 | 0.875 | 0.812 | [-0.442, 12.842] | 163.25 | 175.52 | 155.91 | 0.3674 | 0.0114 | 496 | 189.6 | 1.081 |
| H10 theme-gated R1b W3 first pink | 193.9 | 0.172 | 257 | 178 | 398.56 | 1.091 | 0.812 | [0.745, 5.991] | 258.58 | 374.47 | 385.14 | 0.3123 | 0.0052 | 173 | 208.04 | 0.867 |
| H2 R5 X0.25% POS0.5 first pink | 176.03 | 0.513 | 1258 | 586 | 276.62 | 1.324 | 0.812 | [3.303, 18.026] | 160.37 | 160.97 | 262.01 | 0.9664 | 0.2516 | 650 | 169.94 | 1.107 |
| H10 theme-gated R5 X0.25% POS0.5 first pink | 127.98 | 0.222 | 514 | 283 | 549.54 | 1.519 | 0.812 | [3.434, 13.995] | 201.27 | 415.28 | 536.08 | 0.8062 | 0.1304 | 352 | 161.94 | 0.861 |
| EW buy-and-hold (baseline) | None | 0.881 | 0 | 0 | None | 0.811 | None | [-1.268, 35.541] | None | None | None | 1.0 | 0.9787 | 0 | None | 1.239 |
| H3 top3 daily | None | 0.317 | 0 | 0 | None | 0.385 | None | [-13.731, 35.704] | None | None | None | 0.4105 | 0.0133 | 0 | None | 1.012 |
| H3 baseline momentum top3 daily | None | 0.675 | 0 | 0 | None | 0.984 | None | [3.361, 81.084] | None | None | None | 0.9964 | 0.7118 | 0 | None | 2.022 |
| H3 top3 weekly | None | 0.482 | 0 | 0 | None | 0.468 | None | [-12.649, 39.256] | None | None | None | 0.8162 | 0.1248 | 0 | None | 1.602 |
| H3 baseline momentum top3 weekly | None | 0.634 | 0 | 0 | None | 0.974 | None | [3.836, 81.704] | None | None | None | 0.99 | 0.5991 | 0 | None | 1.975 |
| H3 top5 daily | None | 0.506 | 0 | 0 | None | 0.304 | None | [-14.436, 32.011] | None | None | None | 0.874 | 0.0974 | 0 | None | 1.5 |
| H3 baseline momentum top5 daily | None | 0.659 | 0 | 0 | None | 1.073 | None | [5.413, 73.857] | None | None | None | 0.9947 | 0.6963 | 0 | None | 2.112 |
| H3 top5 weekly | None | 0.472 | 0 | 0 | None | 0.379 | None | [-14.065, 34.374] | None | None | None | 0.8246 | 0.0664 | 0 | None | 1.205 |
| H3 baseline momentum top5 weekly | None | 0.656 | 0 | 0 | None | 0.939 | None | [1.308, 67.57] | None | None | None | 0.99 | 0.6202 | 0 | None | 2.242 |
| H3 top5-bottom5 weekly | None | -0.396 | 0 | 0 | None | -0.194 | None | [-25.259, 15.721] | None | None | None | 0.0 | 0.0 | 0 | None | 0.85 |
| H4 F1 | None | 0.205 | 0 | 0 | None | 1.062 | None | [0.585, 7.535] | None | None | None | 0.243 | 0.004 | 0 | None | 1.969 |
| H4 F2 | None | 0.93 | 0 | 0 | None | 0.946 | None | [0.674, 23.091] | None | None | None | 1.0 | 0.9913 | 0 | None | 1.476 |
| H4 F3 | None | 0.624 | 0 | 0 | None | 0.773 | None | [-1.679, 19.428] | None | None | None | 0.9906 | 0.5112 | 0 | None | 1.462 |
| H10 hold while theme_hot | None | 0.329 | 0 | 0 | None | 1.364 | None | [3.614, 18.684] | None | None | None | 0.871 | 0.1911 | 0 | None | 1.135 |



## Hypothesis verdicts (primary 24)

| ID | Verdict | Why (failed bars) |
|---|---|---|
| H1a / H1b / H1c long | DROP | CI spans 0, below random p90, Sharpe below basket; holdout negative |
| H1a-c / H1d short | DROP | negative everywhere |
| H1L long | DROP | Sharpe 0.39-0.48 vs 1.09; holdout -85 |
| H1d long (weekly gate, daily trigger) | DROP | CI spans 0, Sharpe 0.65 vs 1.08, DSR 0.04; holdout -112 (12 trades, THIN) |
| H1e (ETF/crypto) | DROP | alignment lowers expectancy |
| H2 R1 / R1b | DROP | Sharpe 0.93 below basket 0.99; holdout R1 +71, R1b -72 |
| **H2 R5** | **KEEP (frozen rule) -> forward paper** | all WF bars; holdout +24 / +7 at 2x, below exposure-matched random |
| H10 theme gate on R1 / R1b / R5 | DROP | holdout -228 / -100 / -35; R5 DSR 0.80 |
| H10 hold while theme_hot | DROP (overlay) | DSR 0.81; holdout Sharpe 0.36 vs 0.61 |
| H3 ranking (all 5) | DROP | loses to 60-day momentum ranking in WF and holdout |
| H4 F1 / F3 | DROP | lower Sharpe or far lower mean |
| H4 F2 Mountain sizing | DROP as an edge, useful overlay | Sharpe above basket in WF and holdout, lower mean; round-3 candidate |
| H5 magnitude (stocks) | DROP | Mountain changes -> +0.11 / +0.28 ATR larger 5 / 20-bar moves (CI > 0) but no RV expansion; too small for options costs |
| H6 meta-label logit / tree | DROP | logit 332 vs random-take p90 329 (marginal); tree fails |
| H7 crypto | DROP | below buy-and-hold and random (see ETF/crypto table) |
| H9 60m entry timing (D7a) | DROP | WF better per trade (62-100 vs 31 bp) but misses winners; holdout mixed (-88..+51) |

## ETF / crypto parts (IN-SAMPLE-INFORMED, round-1 holdouts burned)

| ID | What | Result (walk-forward unless noted) | Verdict |
|---|---|---|---|
| H1e ETF long | 60m trigger + 1D gate in S | +2.6 bp/trade vs trigger alone +13.2 | DROP (alignment hurts) |
| H1e ETF short | same, bear state | -9.2 vs -13.4 | DROP |
| H1e crypto | 60m + 1D, exploratory | -66 vs -10.7 | DROP |
| H1e weekly | 1D trigger + weekly-from-daily gate (ETF) | -49 vs -3.5 | DROP |
| H7 R1 W3 | crypto daily | +224 bp/trade, 104 trades; burned holdout -56; less per day than BTC/ETH hold (11.2 vs 17.0 bp/day); below random p90 | DROP |
| H7 R2 / R4 / R5 central | crypto daily | WF +101 / +176 / +223; burned holdout -219 / -105 / -79 | DROP |
| H7 R5 X0.25% top half, first pink (round-1 pick) | crypto daily | WF +204 bp/trade (119, CI > 0), lag-1 +195, burned holdout +70 (51), US retail -96; ties random p90 (204 vs 206) and earns less per day than hold | DROP (fails baselines); not forward |
| H4 ETF F1/F2/F3 | hold while S / size by Mountain / hold while Bravo live | Sharpe -0.03 / 0.54 / 0.36 vs hold 0.57, SMA200 hold 0.66 | DROP |
| H4 crypto F1 | hold BTC/ETH only while S | Sharpe 1.06 vs hold 0.91 and SMA200 hold 1.14; max DD -21% vs -124% hold, -58% SMA200 (sum of daily returns); burned holdout Sharpe -0.03 vs -0.31 hold; in the market ~12% of days | DROP as an edge; useful as a drawdown overlay |
| H4 crypto F2 / F3 | Mountain sizing / Bravo live | Sharpe 1.03 / 0.80 | DROP |
| H5 ETF+crypto | \|move\|/ATR after events, h 5 / 20 | every event-minus-other CI spans 0 except Mountain change h=20 (-0.09 ATR, smaller moves) | DROP |
| H9 ETF | R1b daily signal entered on a 60m trigger | open +-3.4 bp; first-hour-high reclaim 3d +10.8 (79% fill, 0 missed winners); DS touch 1d +22.5 (6% fill); Continuation Up 1d +2.8 (16% fill) | DROP (small, in-sample-informed) |
| H8 proxy | generic OHLCV approximation | Flow Value corr 0.92-0.95 (pass); diamond F1 0.33-0.51, Mountain agreement 0.37-0.55 (fail) | not usable as a feed |


## D-ID ledger status

| ID | Status |
|---|---|
| D1 stops / targets | TESTED: carried as the frozen E2 Dynamic-level stop; E2 >= E1 on most long rows (e.g. H1L +38 vs +31 bp) but changes no verdict |
| D2 author rules | TESTED: R5 strong breakout is the only survivor (stocks, forward paper); R1 / R1b / R2 / R4 DROP |
| D3 theme gate | TESTED: `theme_gate()` built on Research Bot's feed; gating author entries hurt in the holdout; theme-hold is a drawdown overlay only |
| D4 trade management | FOLDED INTO D1 / round 1: no H1 survivor to apply add/hold to |
| D5 single stocks + abstract uses | TESTED: stocks produced the only survivor (R5); ranking, magnitude, meta-labeling and the OHLCV proxy DROP; Mountain sizing is a useful overlay |
| D6 multi-timeframe alignment | TESTED: DROP. Each added aligned timeframe cuts trades AND lowers expectancy |
| D7a 60m entry timing | TESTED: DROP (better per trade in WF, misses winners, holdout mixed) |
| D7b intrabar entry | PARKED: needs live TradingView alert logging (also the repaint check) |

## Data notes

39 tickers x 1D / 60m / 4H / 1W; 60m RTH 09:30..15:30, 4H session bars 09:30 and 13:30, weekly bars
stamped on the week's first session. SPAC-shell mask (frozen from structure) moved the first valid
date for IONQ, RGTI, QBTS, OKLO, SATL, ASTS, PL, RDW, CIFR; it did not fire on NAUT, LAES, OPEN.
Polarity check median 0.99. Shortest 60m histories: NTSK, CRWV, SNDK.

## Forward paper test

`docs/STARTUPIO_FWD.md`: H2 R5 on the primary 24, CSV-drop feed (`data\startupio\fwd_drop\`), hidden
task "flow-signals STARTUPIO forward ledger (paper)" weekdays 18:45 from the pinned checkout
`flow-signals-sufwd-ops`, no orders, no wake. It only moves when fresh daily exports are dropped in.

## Extension (all 39) for H5 and H6 (reported only; the primary 24 decide)

- H6 meta-label on all 39: logit takes 45% of 2,354 proposals at +304 bp vs take-all +227 and random-take p90
  +285; the tree +294. Both clear the random bar here (on the primary 24 only the logit did, marginally).
  Walk-forward only: H6 had no holdout run, so it stays DROP; a meta-labeler is a round-3 candidate.
- H5 magnitude on all 39 matches the primary 24: Mountain level changes precede larger moves (+0.12 ATR at 5
  bars, +0.26 at 20, CI > 0) but slightly LOWER forward volatility; squares precede slightly higher volatility
  (+0.04, CI > 0). Too small to pay for options.
