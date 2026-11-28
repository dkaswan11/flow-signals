"""Pluggable decision models: an offline mock and a Claude adapter (official SDK, injected).

Every model returns (Decision, raw_text, input_tokens, output_tokens, served_model). Anything
unparseable or refused becomes a fail-closed `skip`; nothing a model says can increase size
above the rule's.
"""

from __future__ import annotations

import json
from typing import Any, Protocol

from flow_signals.ai.records import Decision, DecisionInput

SYSTEM_PROMPT = (
    "You review one candidate paper trade produced by a fixed rule in a research system. "
    "You see only information known at the decision time. Decide whether to take or skip "
    "it, and at what fraction (0 to 1) of the rule's size. Reply with JSON only, exactly: "
    '{"action": "take" or "skip", "size_mult": number, "confidence": number, '
    '"rationale": short string}. If unsure, skip.'
)

Result = tuple[Decision, str, int, int, str]


class DecisionModel(Protocol):
    model_id: str

    def worst_case_tokens(self, inp: DecisionInput) -> tuple[int, int]: ...

    def decide(self, inp: DecisionInput) -> Result: ...


def user_prompt(inp: DecisionInput) -> str:
    return json.dumps(inp.to_dict(), sort_keys=True)


def parse_decision(text: str, model_id: str) -> Decision:
    """Strict JSON -> Decision; any problem fails closed to skip."""
    try:
        start, end = text.index("{"), text.rindex("}") + 1
        obj = json.loads(text[start:end])
        action = str(obj["action"])
        size = float(obj["size_mult"]) if action == "take" else 0.0
        return Decision(
            action=action,
            size_mult=min(max(size, 0.0), 1.0),
            confidence=min(max(float(obj.get("confidence", 0.0)), 0.0), 1.0),
            rationale=str(obj.get("rationale", ""))[:500],
            model_id=model_id,
        )
    except (ValueError, KeyError, TypeError) as exc:
        return Decision.fail_closed(model_id, f"unparseable output ({exc.__class__.__name__})")


class MockModel:
    """Offline, deterministic: takes the rule's trade at full size when a feature allows it."""

    model_id = "mock"

    def __init__(self, take_if: str | None = None) -> None:
        self.take_if = take_if

    def worst_case_tokens(self, inp: DecisionInput) -> tuple[int, int]:
        return (0, 0)

    def decide(self, inp: DecisionInput) -> Result:
        ok = inp.rule_action == "take" and (
            self.take_if is None or bool(inp.features.get(self.take_if, False))
        )
        raw = json.dumps(
            {
                "action": "take" if ok else "skip",
                "size_mult": 1.0 if ok else 0.0,
                "confidence": 0.5,
                "rationale": "mock",
            }
        )
        return parse_decision(raw, self.model_id), raw, 0, 0, self.model_id


class ClaudeModel:
    """Claude via the official `anthropic` SDK. The client is injected (tests pass a fake).

    Build the real client with `ClaudeModel.from_key(key)`; it imports the SDK lazily, so the
    package is needed only when the forward test is switched on.
    """

    def __init__(self, client: Any, model_id: str = "claude-opus-5-5", max_tokens: int = 2000):
        self.client = client
        self.model_id = model_id
        self.max_tokens = max_tokens

    @classmethod
    def from_key(cls, key: Any, model_id: str = "claude-opus-5-5") -> ClaudeModel:
        import anthropic  # optional dependency (extra "ai")

        return cls(anthropic.Anthropic(api_key=key.value), model_id)

    def worst_case_tokens(self, inp: DecisionInput) -> tuple[int, int]:
        chars = len(SYSTEM_PROMPT) + len(user_prompt(inp))
        return (chars // 3 + 200, self.max_tokens)  # generous token estimate

    def decide(self, inp: DecisionInput) -> Result:
        response = self.client.beta.messages.create(
            model=self.model_id,
            max_tokens=self.max_tokens,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium"},
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt(inp)}],
        )
        served = str(getattr(response, "model", self.model_id))
        usage = response.usage
        tokens = (int(usage.input_tokens), int(usage.output_tokens))
        if response.stop_reason == "refusal":
            return Decision.fail_closed(served, "refusal"), "", *tokens, served
        text = "".join(b.text for b in response.content if getattr(b, "type", "") == "text")
        return parse_decision(text, served), text, *tokens, served
