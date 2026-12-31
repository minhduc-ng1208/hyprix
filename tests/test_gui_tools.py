from types import SimpleNamespace
from unittest.mock import AsyncMock
from PIL import Image
from vnpt_harness.tools import ToolRegistry
from vnpt_harness.tools.gui import detect_gui_environment, register_gui_tools


async def test_detect_gui_environment():
    env = SimpleNamespace(exec=AsyncMock(return_value=SimpleNamespace(return_code=0, stdout="yes\n", stderr="")))
    assert await detect_gui_environment(env) is True


async def test_gui_action_validates_action_type(tmp_path):
    env = SimpleNamespace(
        exec=AsyncMock(return_value=SimpleNamespace(return_code=0, stdout='{"ok": true}', stderr="")),
        download_file=AsyncMock(),
    )
    reg = ToolRegistry()
    register_gui_tools(reg, env, tmp_path)

    bad = await reg.dispatch("gui_action", '{"type": "hack_dom"}')
    assert "error" in bad.lower()
    good = await reg.dispatch("gui_action", '{"type": "click", "x": 640, "y": 360}')
    assert "ok" in good.lower()


async def test_gui_screenshot_returns_image_part(tmp_path):
    async def fake_download(src, dst):
        Image.new("RGB", (1280, 720), color="white").save(dst, format="PNG")

    env = SimpleNamespace(
        exec=AsyncMock(return_value=SimpleNamespace(return_code=0, stdout="200", stderr="")),
        download_file=AsyncMock(side_effect=fake_download),
    )
    reg = ToolRegistry()
    register_gui_tools(reg, env, tmp_path)
    parts = await reg.dispatch("gui_screenshot", '{"grid": true}')
    assert isinstance(parts, list)
    assert parts[0]["type"] == "image_url"
    assert "1280x720" in parts[1]["text"]
