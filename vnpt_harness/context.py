"""Pair-safe conversation context manager with truncation and image pruning."""

from __future__ import annotations

import copy
from typing import Any

from vnpt_harness.config import HarnessConfig


_HTML_MARKERS = ("<!doctype html", "<html", "<head>", "<body", "<table")


def _truncate_text(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    head_len = int(max_chars * 0.6)
    tail_len = int(max_chars * 0.3)
    omitted = len(text) - head_len - tail_len
    return f"{text[:head_len]}\n...[omitted {omitted} chars]...\n{text[-tail_len:]}"


def _mask_old_tool_text(text: str, head_len: int, tail_len: int) -> str:
    if len(text) <= head_len + tail_len + 80:
        return text
    omitted = len(text) - head_len - tail_len
    return (
        f"{text[:head_len]}\n"
        f"...[earlier tool output masked: {omitted} chars omitted; re-read file if needed]...\n"
        f"{text[-tail_len:]}"
    )


def _looks_like_html(text: str) -> bool:
    sample = text[:600].lower()
    return any(marker in sample for marker in _HTML_MARKERS)


class ContextManager:
    """Maintains a single system prompt, user task, and pair-safe message history."""

    def __init__(
        self,
        system_prompt: str,
        user_instruction: str,
        config: HarnessConfig,
    ) -> None:
        self._system_prompt = system_prompt
        self._user_instruction = user_instruction
        self._config = config
        self._groups: list[list[dict[str, Any]]] = []
        self._summary_notes: list[str] = []

    def add_assistant(self, raw_message: dict[str, Any]) -> None:
        msg = copy.deepcopy(raw_message)
        self._groups.append([msg])

    def add_tool_result(self, tool_call_id: str, content: str | list[dict[str, Any]]) -> None:
        sanitized_content: str | list[dict[str, Any]]
        if isinstance(content, str):
            sanitized_content = _truncate_text(content, self._config.max_tool_output_chars)
        else:
            sanitized_content = copy.deepcopy(content)
            for part in sanitized_content:
                if part.get("type") == "text" and isinstance(part.get("text"), str):
                    part["text"] = _truncate_text(
                        part["text"], self._config.max_tool_output_chars
                    )

        tool_msg: dict[str, Any] = {
            "role": "tool",
            "tool_call_id": tool_call_id,
            "content": sanitized_content,
        }
        if self._groups and self._groups[-1][0].get("role") == "assistant":
            self._groups[-1].append(tool_msg)
        else:
            # Avoid emitting an orphan tool message without a matching assistant call.
            self._groups.append(
                [{"role": "user", "content": f"[Tool result {tool_call_id}]: {sanitized_content}"}]
            )

    def add_user(self, content: str | list[dict[str, Any]]) -> None:
        self._groups.append([{"role": "user", "content": copy.deepcopy(content)}])

    def force_compact(self, keep_recent_groups: int = 4) -> None:
        if len(self._groups) <= keep_recent_groups:
            return
        cut = len(self._groups) - keep_recent_groups
        dropped = self._groups[:cut]
        self._groups = self._groups[cut:]

        summary_parts: list[str] = []
        for group in dropped:
            first = group[0]
            role = first.get("role", "msg")
            if role == "assistant":
                tcs = first.get("tool_calls") or []
                if tcs:
                    names = ", ".join(
                        tc.get("function", {}).get("name", "tool") for tc in tcs
                    )
                    summary_parts.append(f"called [{names}]")
                elif first.get("content"):
                    summary_parts.append(f"said: {str(first['content'])[:120]}")
            elif role == "user":
                summary_parts.append(f"note: {str(first.get('content', ''))[:120]}")
        if summary_parts:
            snippet = "; ".join(summary_parts[-12:])
            self._summary_notes.append(f"Earlier steps ({len(dropped)} groups): {snippet}")

    def _prune_images(self, messages: list[dict[str, Any]]) -> None:
        max_images = max(0, self._config.max_images_in_context)
        positions: list[tuple[int, int]] = []
        for mi, msg in enumerate(messages):
            content = msg.get("content")
            if isinstance(content, list):
                for pi, part in enumerate(content):
                    if isinstance(part, dict) and part.get("type") == "image_url":
                        positions.append((mi, pi))
        if len(positions) <= max_images:
            return
        to_remove = positions[: len(positions) - max_images]
        for mi, pi in to_remove:
            messages[mi]["content"][pi] = {
                "type": "text",
                "text": "[previous screenshot omitted]",
            }

    def build_messages(
        self, context_limit: int, last_prompt_tokens: int = 0
    ) -> list[dict[str, Any]]:
        if last_prompt_tokens > int(context_limit * self._config.compact_prompt_ratio):
            self.force_compact(keep_recent_groups=6)

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self._system_prompt},
            {"role": "user", "content": self._user_instruction},
        ]
        if self._summary_notes:
            compact_summary = "\n".join(self._summary_notes[-5:])
            messages.append(
                {
                    "role": "user",
                    "content": f"[Context summary of compacted history]\n{compact_summary}",
                }
            )
        recent_cutoff = max(0, len(self._groups) - self._config.keep_full_tool_groups)
        for gi, group in enumerate(self._groups):
            is_old = gi < recent_cutoff
            for msg in group:
                cloned = copy.deepcopy(msg)
                if is_old and cloned.get("role") == "tool" and isinstance(cloned.get("content"), str):
                    text = cloned["content"]
                    if _looks_like_html(text) and len(text) > 800:
                        cloned["content"] = _mask_old_tool_text(text, head_len=300, tail_len=150)
                    elif gi >= 2 and len(text) > 1_800:
                        cloned["content"] = _mask_old_tool_text(text, head_len=500, tail_len=250)
                    elif gi < 2 and len(text) > 4_000:
                        cloned["content"] = _mask_old_tool_text(text, head_len=2_500, tail_len=500)
                messages.append(cloned)

        self._prune_images(messages)
        return messages
