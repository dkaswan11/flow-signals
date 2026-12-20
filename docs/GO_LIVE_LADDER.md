# Go-live ladder (proposal)

*A path from "a backtest looks good" to "a little real money", with a hard stop at every rung. This is a proposal only. Real money happens **only after David explicitly approves the venue, the account and the size**. Nothing here opens an account, does KYC, creates keys or places an order.*

## Why a ladder
- **What a backtest can't prove:** live costs, fills, data problems, or whether an edge has already decayed.
- **What each rung does:** it tests one of those cheaply. Each rung has its rules written down *before* it starts (a frozen kill rule), so we can't move the goalposts once results come in.
- **Losses:** the most a mistake can cost at the first money rung is $25. That's the total loss cap below.

## Rung 0: research (where we are)
- **What:** a pre-registered backtest, with walk-forward and a one-shot holdout, counted in the program-wide trial total.
- **To promote to rung 1, either:**
  - it passes the full bar (DSR ≥ 0.95 and its other checks), **or**
  - it is a documented *near miss*: it passes everything except the DSR bar, with DSR ≥ 0.80. The near-miss label and the reason are logged first. A near miss goes to paper only; it never skips rung 1.
- **Kill:** it fails, and it isn't a near miss.

## Rung 1: forward paper (no money)
- **What:** the frozen rule runs daily or weekly as a scheduled paper ledger (like the VRP, crypto TSMOM and ADD ledgers running now). Every signal and paper fill is logged, with the same costs as the backtest.
- **Frozen before it starts:** the minimum length, the kill rule and the promotion rule.
- **Minimum:** whichever comes later, 12 weeks or the number of trades that the backtest's spread of results says can tell an edge from zero. For low-frequency rules, at least 30 trades.
- **Kill (any one):**
  - Forward net expectancy per trade, with its 95% interval, falls entirely below zero.
  - The forward drawdown passes 1.5× the backtest's worst drawdown at the same length.
  - A data or execution assumption turns out false (a fill that couldn't have happened, a feed that changed).
- **Promote:**
  - Forward net expectancy > 0, and inside the backtest's 95% interval.
  - No assumption broken.
  - David reviews the paper record.

## Rung 2: tiny real-money pilot ($50-$100), only with David's explicit yes
- **David decides first:** the **venue** (one that's legal for him: 18, Florida, US person), the **account** (he opens it himself; Claude never handles credentials) and the **size**.
- **Hard caps,** enforced by the trading code and also by venue settings where possible:
  - **Per trade:** risk ≤ $2 (2% of $100). 1× notional, no leverage, one open position per rule.
  - **Per day:** realized loss ≤ $5, then done for the day.
  - **Total:** a cumulative loss of $25 ends the pilot. Withdraw the remainder, and go back to paper.
  - **Orders:** limit or marketable-limit only, with no market orders in thin books, and a kill switch the code checks before every order.
- **Before order 1:** a dry run that sends nothing, and a written checklist (`docs/PILOT_CHECKLIST.md`, to be written at that point).
- **Measured every week:** real fills against paper fills, meaning slippage and fees per trade against the model.
- **Kill (any one):**
  - The total loss cap is hit.
  - Real costs run above 2× the model for 2 straight weeks.
  - Any rule violation: an order outside the frozen rule, a cap breached, a manual override.
  - The live result falls outside the forward paper 95% interval after 20 or more trades.
- **Promote** (after at least 8 weeks and at least 30 trades):
  - Net P&L > 0 after real costs.
  - Costs within 1.5× the model.
  - Zero rule violations.
  - David's yes to the next size.

## Rung 3 and up: scale in steps
- **Size steps:** ×2-3 per step, never more. Each step needs David's explicit yes and a fresh, frozen cap set scaled to the new size (the same percentages).
- **Kill rules:** the same as rung 2. Any kill drops one rung, not to zero, unless it was a rule violation; a violation means back to paper.

## Where the current candidates stand (2026-12-01)
| Candidate | Rung | Note |
| --- | --- | --- |
| Weekly crypto TSMOM (BTC/ETH) | 1 (paper ledger, weekly, since 11-29) | The near miss: Sharpe 1.40 vs 0.89, DSR 0.93. Low turnover, so it survives US retail costs (+0.30 edge at Coinbase 0.90%). The most realistic pilot candidate if forward paper holds up. |
| Low-VIX SPY butterfly | 1 (paper ledger, weekly, since 11-30) | Holdout 1.65, but DSR 0.77, and it lost in 2023-24. |
| ADD v4 and the 2 best variants | 1 (paper ledger, daily, from 12-02) | Kept running at David's request. The backtest says no edge before costs, so promotion is unlikely. |
| Polymarket / Kalshi arb monitor | 1 (paper monitor, since 12-01) | Its day-14 kill rule decides. Any real arb would also need two funded venue accounts (David's decision). |
| Exits round (475 configs) | 0 (DROP) | No config clears even DSR 0.80. The best TSMOM bracket's holdout went negative. Nothing to promote; the plain weekly TSMOM rule stays on rung 1. |

**Legal note (not legal advice):**
- **Not usable by a US person:** Binance perpetuals, where the crypto backtests ran.
- **Venues David could use at 18 in Florida:** US spot crypto (Coinbase or Kraken spot, retail fees), Kalshi (18+) and Polymarket US (18+).
- **Costs:** US retail costs kill every fast strategy we tested. Only low-turnover rules like weekly TSMOM survive them.
