import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from flow_signals.ai import guard
from flow_signals.ai.budget import CostLedger, cost_usd
from flow_signals.ai.harness import decide
from flow_signals.ai.keys import load_key
from flow_signals.ai.models import ClaudeModel, MockModel, parse_decision
from flow_signals.ai.records import Decision, DecisionInput

NOW = datetime(2026, 11, 30, 21, 20, tzinfo=UTC)


def _inp(asof: datetime = NOW, rule: str = "take", **features) -> DecisionInput:
    return DecisionInput(asof, "vrp_fly_vix", "SPY", "short", features or {"gate_vix": True}, rule)


def test_records_validate_and_never_upsize() -> None:
    with pytest.raises(ValueError):
        DecisionInput(datetime(2026, 1, 1), "s", "SPY", "long", {}, "take")  # naive time
    with pytest.raises(ValueError):
        Decision("take", 1.5, 0.5, "", "m")  # above the rule's size
    with pytest.raises(ValueError):
        Decision("skip", 0.5, 0.5, "", "m")


def test_guard_blocks_backtests_inside_training_data_and_unknown_models() -> None:
    first = guard.earliest_backtest_date("claude-opus-5-5")
    inside = datetime(first.year, first.month, first.day, tzinfo=UTC) - timedelta(days=1)
    with pytest.raises(guard.LookaheadError):
        guard.check("claude-opus-5-5", "backtest", inside)
    guard.check("claude-opus-5-5", "backtest", inside + timedelta(days=2))
    with pytest.raises(guard.LookaheadError):
        guard.check("some-unlisted-model", "backtest", NOW)  # no cutoff -> paper only
    with pytest.raises(guard.LookaheadError):
        guard.check("claude-opus-5-5", "paper", NOW - timedelta(days=3), now=NOW)  # back-fill
    with pytest.raises(guard.LookaheadError):
        guard.check("claude-opus-5-5", "paper", NOW + timedelta(hours=1), now=NOW)


def test_parse_fails_closed_on_garbage_and_clamps() -> None:
    assert parse_decision("no json here", "m").action == "skip"
    assert parse_decision('{"action": "maybe", "size_mult": 1}', "m").action == "skip"
    d = parse_decision('ok {"action": "take", "size_mult": 7, "confidence": 2} done', "m")
    assert d.action == "take" and d.size_mult == 1.0 and d.confidence == 1.0


def test_harness_logs_every_call_and_enforces_the_daily_cap(tmp_path: Path) -> None:
    ledger = CostLedger(tmp_path / "calls.jsonl", cap_usd=0.01)
    assert decide(_inp(), MockModel(), ledger, "mock", now=NOW).action == "take"
    assert decide(_inp(rule="skip"), MockModel(), ledger, "mock", now=NOW).action == "skip"
    rows = [json.loads(x) for x in (tmp_path / "calls.jsonl").read_text().splitlines()]
    assert len(rows) == 2 and rows[0]["request"]["symbol"] == "SPY" and rows[0]["cost_usd"] == 0

    class Pricey(MockModel):
        model_id = "claude-opus-5-5"

        def worst_case_tokens(self, inp):
            return (1000, 2000)  # about $0.044 worst case > $0.01 cap

    capped = decide(_inp(), Pricey(), ledger, "paper", now=NOW)
    assert capped.action == "skip" and "cap" in capped.rationale
    assert json.loads((tmp_path / "calls.jsonl").read_text().splitlines()[-1])["error"] == "cap"


def _fake_client(stop: str, text: str, model: str = "claude-opus-5-5"):
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            model=model,
            stop_reason=stop,
            usage=SimpleNamespace(input_tokens=300, output_tokens=50),
            content=[SimpleNamespace(type="text", text=text)],
        )

    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create))), calls


def test_claude_adapter_parses_costs_and_handles_refusal(tmp_path: Path) -> None:
    ledger = CostLedger(tmp_path / "calls.jsonl", cap_usd=1.0)
    client, calls = _fake_client(
        "end_turn", '{"action": "take", "size_mult": 0.5, "confidence": 0.6, "rationale": "calm"}'
    )
    d = decide(_inp(), ClaudeModel(client), ledger, "paper", now=NOW)
    assert d.action == "take" and d.size_mult == 0.5
    assert calls[0]["fallbacks"] == "default" and calls[0]["model"] == "claude-opus-5-5"
    row = json.loads((tmp_path / "calls.jsonl").read_text().splitlines()[-1])
    assert row["cost_usd"] == pytest.approx(cost_usd("claude-opus-5-5", 300, 50))
    client, _ = _fake_client("refusal", "")
    assert decide(_inp(), ClaudeModel(client), ledger, "paper", now=NOW).action == "skip"


def test_api_errors_fail_closed_and_are_logged(tmp_path: Path) -> None:
    def boom(**kwargs):
        raise ConnectionError("network down")

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=boom)))
    ledger = CostLedger(tmp_path / "calls.jsonl")
    assert decide(_inp(), ClaudeModel(client), ledger, "paper", now=NOW).action == "skip"
    assert "ConnectionError" in (tmp_path / "calls.jsonl").read_text()


def test_key_is_loaded_from_file_and_never_shown(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("OTHER=1\nANTHROPIC_API_KEY='dummy-not-a-real-key'\n")
    key = load_key(env)
    assert key is not None and key.value == "dummy-not-a-real-key"
    assert "dummy" not in repr(key) and "dummy" not in str(key) and "dummy" not in f"{key}"
    assert load_key(tmp_path / "missing.env") is None
