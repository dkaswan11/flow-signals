.PHONY: lint test backtest

PYTHON ?= python3

lint:
	$(PYTHON) -m ruff check src tests scripts

test:
	$(PYTHON) -m pytest

backtest:
	$(PYTHON) -m flow_signals backtest
