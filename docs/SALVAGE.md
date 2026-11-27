# SALVAGE NOTE — `wip/flow-salvage`

Unpushed options-flow work from the cancelled cloud agent (`bc-a5cdb642-b64a-581a-8084-5c9ff4b738b9`), reconstructed from transcript diffs after the last successful push of `cursor/crypto-order-flow-38b9` (PR #2). The agent had checked out `cursor/options-flow-38b9` locally but never committed or pushed it.

Added here: `src/flow_signals/data/cboe.py`, `data/yahoo.py`, `signals/options_flow.py`, `studies/options_flow.py`, `scripts/build_options_panels.py`, `scripts/collect_option_snapshot.py`.

Not done: `studies/__init__.py` does not call the options study; no options tests; no options/GEX reports; Kronos not started. QQQ was dropped from the skew trial (no rows in the agent's option-chain dump). Reconstruction of these six files had no patch errors, but the study has not been run.

See https://github.com/dkaswan11/kalshi-edge/blob/main/HANDOFF.md
