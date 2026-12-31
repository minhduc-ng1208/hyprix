"""GUI desktop screenshot and action tools using http://gui.local:8000."""

from __future__ import annotations

import base64
import json
import shlex
import uuid
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from vnpt_harness.tools import ToolRegistry

_ALLOWED_GUI_ACTIONS = frozenset(
    {"click", "double_click", "drag", "type", "key", "scroll", "wait"}
)


def _draw_coordinate_grid(img: Image.Image, step: int = 100) -> Image.Image:
    annotated = img.copy()
    draw = ImageDraw.Draw(annotated)
    w, h = annotated.size
    for x in range(step, w, step):
        draw.line([(x, 0), (x, 10)], fill=(220, 60, 60), width=1)
        draw.text((x + 2, 2), str(x), fill=(220, 60, 60))
    for y in range(step, h, step):
        draw.line([(0, y), (10, y)], fill=(220, 60, 60), width=1)
        draw.text((2, y + 2), str(y), fill=(220, 60, 60))
    return annotated


async def detect_gui_environment(environment: Any) -> bool:
    """Return True if the task container exposes /app/.gui_token."""
    res = await environment.exec(
        command="test -f /app/.gui_token && echo yes || echo no",
        timeout_sec=15,
    )
    stdout = (getattr(res, "stdout", "") or "").strip()
    return getattr(res, "return_code", 1) == 0 and stdout == "yes"


def register_gui_tools(
    registry: ToolRegistry,
    environment: Any,
    work_tmp_dir: Path,
) -> None:
    """Register screen-only GUI screenshot and action tools."""

    async def gui_screenshot(
        crop_box: list[int] | None = None,
        grid: bool = True,
    ) -> list[dict[str, Any]]:
        work_tmp_dir.mkdir(parents=True, exist_ok=True)
        remote_png = "/tmp/_vnpt_gui_shot.png"
        local_png = work_tmp_dir / f"gui_{uuid.uuid4().hex}.png"
        cmd = (
            "curl -sS -o "
            + shlex.quote(remote_png)
            + " -w '%{http_code}' -H \"Authorization: Bearer $(cat /app/.gui_token)\" "
            + "http://gui.local:8000/v1/screenshot"
        )
        res = await environment.exec(command=cmd, timeout_sec=30)
        rc = getattr(res, "return_code", 1)
        status = (getattr(res, "stdout", "") or "").strip()
        if rc != 0 or (status and not status.startswith("2")):
            raise RuntimeError(
                f"gui_screenshot failed (exit={rc}, http={status}): "
                f"{getattr(res, 'stderr', '')}"
            )
        try:
            await environment.download_file(remote_png, str(local_png))
            with Image.open(local_png) as img:
                rgb = img.convert("RGB")
                if crop_box is not None:
                    if len(crop_box) != 4:
                        raise ValueError("crop_box must be [left, top, right, bottom]")
                    left, top, right, bottom = (int(v) for v in crop_box)
                    rgb = rgb.crop((left, top, right, bottom))
                if grid:
                    rgb = _draw_coordinate_grid(rgb)
                rgb.save(local_png, format="PNG")
                out_w, out_h = rgb.size
            b64 = base64.b64encode(local_png.read_bytes()).decode("ascii")
            return [
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{b64}"},
                },
                {
                    "type": "text",
                    "text": f"GUI screenshot captured ({out_w}x{out_h}, grid={grid}).",
                },
            ]
        finally:
            if local_png.exists():
                local_png.unlink()

    async def gui_action(**kwargs: Any) -> str:
        action_type = kwargs.get("type")
        if action_type not in _ALLOWED_GUI_ACTIONS:
            return (
                f"Error: invalid GUI action type '{action_type}'. "
                f"Allowed: {sorted(_ALLOWED_GUI_ACTIONS)}"
            )
        payload = json.dumps(kwargs, ensure_ascii=False)
        cmd = (
            "curl -sS -X POST http://gui.local:8000/v1/action "
            '-H "Authorization: Bearer $(cat /app/.gui_token)" '
            '-H "Content-Type: application/json" '
            f"-d {shlex.quote(payload)}"
        )
        res = await environment.exec(command=cmd, timeout_sec=30)
        rc = getattr(res, "return_code", 1)
        stdout = (getattr(res, "stdout", "") or "").strip()
        stderr = (getattr(res, "stderr", "") or "").strip()
        if rc != 0:
            return f"Error: gui_action failed (exit={rc}): {stderr or stdout}"
        return stdout or '{"ok": true}'

    registry.register(
        name="gui_screenshot",
        description="Capture the current GUI desktop screen as an image.",
        parameters={
            "type": "object",
            "properties": {
                "crop_box": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "Optional [left, top, right, bottom] crop box.",
                },
                "grid": {
                    "type": "boolean",
                    "description": "Overlay subtle 100px coordinate ticks (default true).",
                },
            },
            "required": [],
        },
        handler=gui_screenshot,
    )
    registry.register(
        name="gui_action",
        description="Perform a mouse or keyboard action on the GUI desktop.",
        parameters={
            "type": "object",
            "properties": {
                "type": {
                    "type": "string",
                    "enum": sorted(_ALLOWED_GUI_ACTIONS),
                    "description": "Action type.",
                },
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "end_x": {"type": "integer"},
                "end_y": {"type": "integer"},
                "button": {"type": "string"},
                "text": {"type": "string"},
                "key": {"type": "string"},
                "keys": {"type": "array", "items": {"type": "string"}},
                "delta_x": {"type": "integer"},
                "delta_y": {"type": "integer"},
                "seconds": {"type": "number"},
            },
            "required": ["type"],
        },
        handler=gui_action,
    )
