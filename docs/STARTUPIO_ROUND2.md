# Startup.io ROUND 2: results (INTERIM - the stock exports have not arrived)

No real money without David. Paper only, offline. Pre-registration: `docs/STARTUPIO_ROUND2_PREREGISTER.md`
(commit 394c6b8, frozen before any scoring): 14 hypotheses, N2 = 88 configs, cumulative 110,142.

## Status in one paragraph

Everything that needs only the round-1 files (SPY/QQQ/IWM, BTC/ETH) is done, and all of it is
IN-SAMPLE-INFORMED (round-1 holdouts are burned), so none of it can be KEEP on its own. **Nothing there
survives**: multi-timeframe alignment made results WORSE than the single-timeframe trigger, the crypto
author rules do not beat buy-and-hold or random entries with the same exposure, event "magnitude" has
no reliable signal, and entry timing on 60m bars gives small, noisy differences. One genuinely useful
property showed up: holding crypto only while the frozen bull state S is on cuts drawdown hard (a risk
overlay, not an edge). The headline stock hypotheses (H1a-d, H1L, H2, H3, H4/H5/H9 stock parts, H6, H10)
are **PENDING**: `data\startupio\stocks\` (with `READY.txt`) never arrived (checked through 09:25 ET
Dec 5). The runner is built and smoke-tested; it needs three commands once the files land.

## Hypotheses (in-sample-informed parts)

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

## Pending (stock exports): exact next commands

    python scripts/startupio_r2_stocks.py structure    # lengths, stamps, polarity, frozen WF/holdout dates
    (commit the frozen dates into the preregistration as an addendum)
    python scripts/startupio_r2_stocks.py discovery    # H1a-d, H1L, alignment table n=1..4, H2, H10, H3, H4, H5, H6, H9
    (write + commit data\startupio\results_r2\PRE_HOLDOUT_DECISION.txt)
    python scripts/startupio_r2_stocks.py holdout      # one shot

## D-ID ledger status

- D1 exits: carried as the frozen E2 Dynamic-level stop; no separate exit sweep (round 1 covered it).
- D2 author rules: H7 (crypto) DROP; H2 (stocks) PENDING.
- D3 theme gate: `theme_gate()` built and tested on the Research Bot feed; H10 PENDING (stocks).
- D4 management: kept as a descriptive add/hold variant for H1 survivors; nothing survived to apply it to.
- D5 stocks / abstract uses: abstract uses tested on ETF/crypto (H4 overlay, H5 magnitude, H8 proxy);
  stock parts PENDING.
- D6 multi-timeframe: ETF/crypto 2-TF alignment DROP (it hurts); 4-TF stock ladder PENDING.
- D7a entry timing: ETF DROP (small effects); stocks PENDING. D7b intrabar entry: PARKED (needs live
  TradingView alert logging, which also serves as the repaint check).

## Biases and notes

Survivorship (24 names chosen today), burned round-1 holdouts, cross-sectional dependence (pooled daily
series, date-block bootstrap, effective trades = distinct entry dates), theme-feed membership bias.
E2 keeps a trade without a stop when the Dynamic level is on the wrong side (decided before scoring).
The repaint check waits for David's re-export of SPY 1D (Monday Dec 7).
