"""VNPT AI Hackathon 2026 Track 2 Harness package."""

from __future__ import annotations

__version__ = "0.1.0"
__all__ = ["VNPTAgent", "__version__"]


def __getattr__(name: str):
    if name == "VNPTAgent":
        from vnpt_harness.agent import VNPTAgent

        return VNPTAgent
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
