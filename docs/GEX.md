# GEX (dealer gamma exposure) — frozen rules

Frozen 2026-11-27 before any GEX data was fetched. Constants: `preregister.GEX_RULES`.
Full research spec (sources, evidence, data survey): ai-memory `projects/flow-signals/gex-module-spec.md`.

## Math
- Gamma (Black-Scholes, dividend yield q): `Γ = e^(−qT) φ(d1) / (S σ √T)`, same for calls and puts.
  T runs to the 16:00 ET settlement, floored at 1 minute.
- Dealer dollar gamma per +1% move: `GEX_i = s_i · Γ_i · OI_i · 100 · S² · 0.01`.
- **Sign (standard, SqueezeMetrics 2017): dealers long calls (s=+1), short puts (s=−1).**
  This is an assumption. OI does not say who holds which side. `sign="inverted"` flips every output.
- Net GEX: sum over expiries ≤ 60 DTE.
- Profile: net GEX re-evaluated at spots ±8% in 0.1% steps (IV and T held fixed).
- Flip A (primary): the profile zero crossing nearest spot. Flip B (diagnostic): the strike where the cumulative per-strike GEX crosses 0.
- Walls (within ±5% of spot): call wall = max positive call dollar gamma; put wall = most negative put dollar gamma. Raw-OI walls are logged too.
- Regime: +gamma if profile(S) > 0, −gamma if < 0.

## Data
- Phase A (now): SqueezeMetrics `DIX.csv` (daily SPX GEX, their method, not ours), Yahoo SPY and ^VIX daily (research-only).
- Phase B (needs Alpaca keys): SPY minute bars, regime = sign of the prior-close SqueezeMetrics GEX.
- Phase C: our own daily archive of OCC open interest plus IV; walls and the flip need ≥ 120 sessions.

## Trials (4; `n_strategies_tried` counts them)
- **S1 `gex_vol_filter`**: GEX trailing-252 percentile. Test it as a next-day realized-vol predictor with trailing-RV and VIX controls, and as a size multiplier `clip(0.5, 1, pct)` on buy-and-hold SPY.
- **S2 `gex_open_reversal`**: at 10:00, +gamma and the first-30-min return ≤ −0.5·σ30 → long at the next bar open. Exit: call wall, 15:55, or stop at entry − 1× first-30-min range. Historical version (no walls): exit after 2 h or 15:55.
- **S3 `gex_lasthalf_momentum`**: at 15:30, −gamma and return since the prior close > 0 → long until 15:59.
- **S4 `gex_flip_cross`**: a 5-min close crossing above the flip with volume z > 1 → long. Exit: call wall, 15:55, or stop at flip − 0.25·ATR. Phase C only.

Splits: 70% in-sample / 30% holdout, 5-session embargo. Costs: `costs.us_equity` at 1× and 2×.
Baselines: buy-and-hold, the rule without the gamma condition, a VIX-median gate, a trailing-RV gate, and random entries.
GO bars are in the spec §5.8. Nothing goes live automatically.
