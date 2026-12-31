"""Model registry and harness runtime configuration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ModelKey = Literal["v-flash", "v-swift", "v-pro"]

REQUIRED_MODEL_KEYS: tuple[ModelKey, ...] = ("v-flash", "v-swift", "v-pro")


@dataclass(frozen=True)
class ModelProfile:
    """Capabilities and limits for a single BTC-provided VNPT AI model."""

    name: str
    key: ModelKey
    context_limit: int
    supports_thinking_kwarg: bool
    supports_reasoning_effort: bool


_MODEL_SPECS: dict[ModelKey, tuple[int, bool, bool]] = {
    "v-flash": (128_000, True, False),
    "v-swift": (64_000, True, False),
    "v-pro": (64_000, False, True),
}


class ModelRegistry:
    """Suffix-based registry for VNPTAI_MODELS so order never matters."""

    def __init__(self, profiles: dict[ModelKey, ModelProfile]) -> None:
        missing = [k for k in REQUIRED_MODEL_KEYS if k not in profiles]
        if missing:
            raise ValueError(
                f"VNPTAI_MODELS is missing required model(s): {', '.join(missing)}"
            )
        self._profiles = profiles

    @classmethod
    def from_env(cls, env_value: str) -> ModelRegistry:
        profiles: dict[ModelKey, ModelProfile] = {}
        for raw in env_value.split(","):
            name = raw.strip()
            if not name:
                continue
            suffix = name.split("/")[-1]
            if suffix in _MODEL_SPECS:
                key: ModelKey = suffix  # type: ignore[assignment]
                ctx, thinking_kwarg, reasoning_effort = _MODEL_SPECS[key]
                profiles[key] = ModelProfile(
                    name=name,
                    key=key,
                    context_limit=ctx,
                    supports_thinking_kwarg=thinking_kwarg,
                    supports_reasoning_effort=reasoning_effort,
                )
        return cls(profiles)

    def get(self, key: ModelKey) -> ModelProfile:
        if key not in self._profiles:
            raise KeyError(f"Unknown model key: {key}")
        return self._profiles[key]

    @property
    def names(self) -> dict[ModelKey, str]:
        return {k: v.name for k, v in self._profiles.items()}


@dataclass(frozen=True)
class HarnessConfig:
    """Operational defaults for VNPTAgent execution."""

    request_timeout_sec: float = 120.0
    max_steps: int = 40
    safety_margin_sec: float = 30.0
    task_time_budget_sec: float = 560.0
    max_images_in_context: int = 2
    max_tool_output_chars: int = 8_000
    keep_full_tool_groups: int = 4
    compact_prompt_ratio: float = 0.55
    max_rate_limit_retries: int = 3
    max_transient_retries: int = 2
