"""Position, daily-loss, and kill-switch limits. No leverage."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RiskLimits:
    max_position: float = 1.0
    daily_loss_frac: float = 0.02
    kill_switch: bool = False
    starting_equity: float = 10_000.0

    def clip_position(self, target: float, *, long_flat: bool) -> float:
        if self.kill_switch:
            return 0.0
        lo = 0.0 if long_flat else -self.max_position
        if target < lo:
            return lo
        if target > self.max_position:
            return self.max_position
        return target

    @property
    def daily_loss_dollars(self) -> float:
        return self.daily_loss_frac * self.starting_equity
