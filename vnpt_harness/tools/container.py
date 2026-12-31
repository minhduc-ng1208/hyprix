"""Container tools interacting strictly via Harbor environment.* APIs."""

from __future__ import annotations

import base64
import shlex
import uuid
from pathlib import Path
from typing import Any

from PIL import Image

from vnpt_harness.tools import ToolRegistry


def _format_exec_result(result: Any) -> str:
    rc = getattr(result, "return_code", 0)
    stdout = getattr(result, "stdout", "") or ""
    stderr = getattr(result, "stderr", "") or ""
    parts = [f"exit_code={rc}"]
    if stdout:
        parts.append(f"stdout:\n{stdout}")
    if stderr:
        parts.append(f"stderr:\n{stderr}")
    return "\n".join(parts)


def register_container_tools(
    registry: ToolRegistry,
    environment: Any,
    work_tmp_dir: Path,
) -> None:
    """Register shell, file, and image-inspection tools on the Harbor environment."""

    async def run_shell(command: str, timeout_sec: int = 60) -> str:
        timeout = max(1, min(int(timeout_sec), 300))
        res = await environment.exec(command=command, timeout_sec=timeout)
        return _format_exec_result(res)

    async def read_file(path: str, start_line: int = 1, max_lines: int = 200) -> str:
        start = max(1, int(start_line))
        count = max(1, min(int(max_lines), 1000))
        end = start + count - 1
        qpath = shlex.quote(path)
        cmd = f"sed -n '{start},{end}p' {qpath}"
        res = await environment.exec(command=cmd, timeout_sec=30)
        return _format_exec_result(res)

    async def write_file(path: str, content: str) -> str:
        work_tmp_dir.mkdir(parents=True, exist_ok=True)
        local_tmp = work_tmp_dir / f"upload_{uuid.uuid4().hex}.tmp"
        try:
            local_tmp.write_text(content, encoding="utf-8")
            parent = str(Path(path).parent.as_posix())
            if parent and parent != ".":
                await environment.exec(
                    command=f"mkdir -p {shlex.quote(parent)}", timeout_sec=15
                )
            await environment.upload_file(source_path=str(local_tmp), target_path=path)
            return f"OK: wrote {len(content)} chars to {path}"
        finally:
            if local_tmp.exists():
                local_tmp.unlink()

    async def inspect_image(
        path: str,
        crop_box: list[int] | None = None,
        max_width: int = 1280,
    ) -> list[dict[str, Any]]:
        work_tmp_dir.mkdir(parents=True, exist_ok=True)
        local_src = work_tmp_dir / f"img_{uuid.uuid4().hex}.img"
        local_out = work_tmp_dir / f"img_{uuid.uuid4().hex}.png"
        try:
            await environment.download_file(path, str(local_src))
            with Image.open(local_src) as img:
                rgb = img.convert("RGB")
                if crop_box is not None:
                    if len(crop_box) != 4:
                        raise ValueError("crop_box must be [left, top, right, bottom]")
                    left, top, right, bottom = (int(v) for v in crop_box)
                    rgb = rgb.crop((left, top, right, bottom))
                width_limit = max(64, int(max_width))
                if rgb.width > width_limit:
                    ratio = width_limit / float(rgb.width)
                    new_size = (width_limit, max(1, int(round(rgb.height * ratio))))
                    rgb = rgb.resize(new_size, Image.Resampling.LANCZOS)
                rgb.save(local_out, format="PNG")
                out_w, out_h = rgb.size
            b64 = base64.b64encode(local_out.read_bytes()).decode("ascii")
            return [
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{b64}"},
                },
                {
                    "type": "text",
                    "text": f"Image {path} rendered at {out_w}x{out_h}.",
                },
            ]
        finally:
            for p in (local_src, local_out):
                if p.exists():
                    p.unlink()

    registry.register(
        name="run_shell",
        description="Execute a shell command inside the task container.",
        parameters={
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Shell command to run."},
                "timeout_sec": {
                    "type": "integer",
                    "description": "Timeout in seconds (default 60, max 300).",
                },
            },
            "required": ["command"],
        },
        handler=run_shell,
    )
    registry.register(
        name="read_file",
        description="Read a slice of lines from a text file in the task container.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute path inside container."},
                "start_line": {"type": "integer", "description": "1-based start line."},
                "max_lines": {"type": "integer", "description": "Max lines to read."},
            },
            "required": ["path"],
        },
        handler=read_file,
    )
    registry.register(
        name="write_file",
        description="Write UTF-8 text content to a file inside the task container.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Target path inside container."},
                "content": {"type": "string", "description": "Full file content."},
            },
            "required": ["path", "content"],
        },
        handler=write_file,
    )
    registry.register(
        name="inspect_image",
        description="Load an image from the task container for visual inspection.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Image path inside container."},
                "crop_box": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "Optional [left, top, right, bottom] crop box.",
                },
                "max_width": {
                    "type": "integer",
                    "description": "Max output width in pixels (default 1280).",
                },
            },
            "required": ["path"],
        },
        handler=inspect_image,
    )
