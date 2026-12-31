from types import SimpleNamespace
from unittest.mock import AsyncMock
from PIL import Image
from vnpt_harness.tools import ToolRegistry
from vnpt_harness.tools.container import register_container_tools


async def test_dispatch_handles_malformed_tool_arguments(tmp_path):
    env = SimpleNamespace(exec=AsyncMock(), upload_file=AsyncMock(), download_file=AsyncMock())
    reg = ToolRegistry()
    register_container_tools(reg, env, tmp_path)

    res = await reg.dispatch("run_shell", "{not valid json")
    assert "error" in res.lower()
    res2 = await reg.dispatch("run_shell", '{"wrong_param": "ls"}')
    assert "error" in res2.lower() or "missing" in res2.lower()


async def test_inspect_image_resizes_and_returns_base64_part(tmp_path):
    async def fake_download(src, dst):
        Image.new("RGB", (2560, 1440), color="white").save(dst, format="PNG")

    env = SimpleNamespace(exec=AsyncMock(), upload_file=AsyncMock(), download_file=AsyncMock(side_effect=fake_download))
    reg = ToolRegistry()
    register_container_tools(reg, env, tmp_path)

    parts = await reg.dispatch("inspect_image", '{"path": "/app/files/hd.png", "max_width": 1024}')
    assert isinstance(parts, list)
    assert parts[0]["type"] == "image_url"
    assert parts[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert "1024x576" in parts[1]["text"]
