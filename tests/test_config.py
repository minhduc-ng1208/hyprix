import pytest
from vnpt_harness.config import ModelRegistry, HarnessConfig


def test_resolve_models_independent_of_env_order():
    r1 = ModelRegistry.from_env(
        "vnptai-hackathon-2026/v-swift,vnptai-hackathon-2026/v-flash,vnptai-hackathon-2026/v-pro"
    )
    r2 = ModelRegistry.from_env(
        "vnptai-hackathon-2026/v-flash,vnptai-hackathon-2026/v-swift,vnptai-hackathon-2026/v-pro"
    )
    assert r1.get("v-flash").name == "vnptai-hackathon-2026/v-flash"
    assert r2.get("v-flash").name == "vnptai-hackathon-2026/v-flash"
    assert r2.get("v-flash").context_limit == 128_000
    assert r2.get("v-swift").context_limit == 64_000
    assert r2.get("v-pro").context_limit == 64_000
    assert r2.get("v-pro").supports_reasoning_effort is True
    assert r2.get("v-flash").supports_thinking_kwarg is True


def test_missing_model_raises_value_error():
    with pytest.raises(ValueError, match="v-pro"):
        ModelRegistry.from_env("vnptai-hackathon-2026/v-flash,vnptai-hackathon-2026/v-swift")
