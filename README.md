# flow-signals

Walk-forward research on whether order-flow, options-flow, or Kronos forecasts survive retail costs. No orders are sent. No accounts are required to run `make lint test backtest`.

```bash
python3 -m pip install -e ".[dev]"
make lint test backtest
```

Reports land in `reports/` as JSON, `reports/runs.sqlite`, and `reports/index.html`. The synthetic fixture is labeled `research: false`. Order-flow studies read the Binance panels in `data/processed/` and do not download anything. Rebuild those panels from public archives with `python3 scripts/build_crypto_panels.py /path/to/raw`.

Read `docs/BRIEF.md` for the question, `docs/DATA_CONTRACTS.md` for the shapes, `docs/COSTS.md` for the fee citations, and `docs/PREREGISTER.md` for the frozen rules.

Yahoo chart data, when a study uses it, is research-only. Yahoo's terms restrict automated and commercial use; this repo does not redistribute a live feed and does not treat that endpoint as a licensed tape. Stooq's public CSV was behind a browser check in this environment, so it is not the loader. Alpaca and Public are blocked on purpose (`flow_signals.blocked`).
