"""Atomic trajectory.json logger with base64 stripping and secret redaction."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from vnpt_harness.llm_client import LLMResponse

_BASE64_IMAGE_RE = re.compile(r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=]+")
_MAX_TOOL_OUTPUT_LOG_CHARS = 4_000


class TrajectoryLogger:
    """Writes redacted, size-safe trajectory.json atomically after every step."""

    def __init__(self, logs_dir: Path, secrets: list[str] | None = None) -> None:
        self._logs_dir = Path(logs_dir)
        self._logs_dir.mkdir(parents=True, exist_ok=True)
        self._secrets = sorted(
            {s for s in (secrets or []) if s and len(s) >= 4},
            key=len,
            reverse=True,
        )
        self._steps: list[dict[str, Any]] = []
        self._prompt_tokens = 0
        self._completion_tokens = 0
        self._total_tokens = 0

    def _sanitize_str(self, value: str, *, truncate_long: bool = False) -> str:
        def _replace_b64(match: re.Match[str]) -> str:
            return f"[IMAGE_OMITTED:{len(match.group(0))}chars]"

        cleaned = _BASE64_IMAGE_RE.sub(_replace_b64, value)
        for secret in self._secrets:
            if secret in cleaned:
                cleaned = cleaned.replace(secret, "[REDACTED]")
        if truncate_long and len(cleaned) > _MAX_TOOL_OUTPUT_LOG_CHARS:
            head = cleaned[: int(_MAX_TOOL_OUTPUT_LOG_CHARS * 0.7)]
            tail = cleaned[-int(_MAX_TOOL_OUTPUT_LOG_CHARS * 0.2) :]
            omitted = len(cleaned) - len(head) - len(tail)
            cleaned = f"{head}\n...[TRUNCATED:{omitted}chars]...\n{tail}"
        return cleaned

    def _sanitize(self, value: Any, *, truncate_long: bool = False) -> Any:
        if isinstance(value, str):
            return self._sanitize_str(value, truncate_long=truncate_long)
        if isinstance(value, list):
            return [self._sanitize(v, truncate_long=truncate_long) for v in value]
        if isinstance(value, dict):
            return {
                str(k): self._sanitize(v, truncate_long=truncate_long)
                for k, v in value.items()
            }
        return value

    def record_step(
        self,
        step: int,
        response: LLMResponse,
        tool_results: list[dict[str, Any]] | None = None,
        note: str | None = None,
    ) -> Path:
        self._prompt_tokens += response.prompt_tokens
        self._completion_tokens += response.completion_tokens
        self._total_tokens += response.total_tokens

        entry: dict[str, Any] = {
            "step": step,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "response_id": response.id,
            "model": response.model,
            "finish_reason": response.finish_reason,
            "content": self._sanitize(response.content),
            "tool_calls": self._sanitize(response.tool_calls),
            "tool_results": self._sanitize(tool_results or [], truncate_long=True),
            "usage": {
                "prompt_tokens": response.prompt_tokens,
                "completion_tokens": response.completion_tokens,
                "total_tokens": response.total_tokens,
            },
        }
        if note:
            entry["note"] = self._sanitize(note)
        self._steps.append(entry)

        payload = {
            "prompt_tokens": self._prompt_tokens,
            "completion_tokens": self._completion_tokens,
            "total_tokens": self._total_tokens,
            "steps": self._steps,
        }
        target = self._logs_dir / "trajectory.json"
        tmp = self._logs_dir / "trajectory.json.tmp"
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, target)
        return target
