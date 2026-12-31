"""Step-level multi-model router across v-pro, v-swift, and v-flash."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from vnpt_harness.config import ModelKey
from vnpt_harness.llm_client import ReasoningLevel


@dataclass(frozen=True)
class RouteDecision:
    """Model, reasoning level, and tool_choice selected for a single step."""

    model_key: ModelKey
    reasoning: ReasoningLevel
    tool_choice: str = "auto"


class ModelRouter:
    """Routes each agent step to the best cost/capability VNPT AI model."""

    def select(
        self,
        step: int,
        *,
        is_gui: bool = False,
        has_image: bool = False,
        is_verification: bool = False,
        last_failed: bool = False,
        prefer_fast: bool = False,
    ) -> RouteDecision:
        if is_verification or last_failed:
            return RouteDecision(model_key="v-pro", reasoning="medium", tool_choice="auto")
        if step == 0:
            return RouteDecision(model_key="v-pro", reasoning="low", tool_choice="auto")
        if is_gui:
            if step % 6 == 0:
                return RouteDecision(model_key="v-pro", reasoning="low", tool_choice="auto")
            return RouteDecision(model_key="v-swift", reasoning="off", tool_choice="auto")
        if has_image:
            return RouteDecision(model_key="v-pro", reasoning="low", tool_choice="auto")
        if step % 2 == 0:
            return RouteDecision(model_key="v-pro", reasoning="low", tool_choice="auto")
        if prefer_fast:
            return RouteDecision(model_key="v-flash", reasoning="off", tool_choice="auto")
        return RouteDecision(model_key="v-swift", reasoning="off", tool_choice="auto")

    @staticmethod
    def fallback_order(primary: ModelKey) -> list[ModelKey]:
        if primary == "v-pro":
            return ["v-swift", "v-flash"]
        if primary == "v-swift":
            return ["v-flash", "v-pro"]
        return ["v-swift", "v-pro"]
