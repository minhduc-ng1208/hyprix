from vnpt_harness.config import HarnessConfig
from vnpt_harness.context import ContextManager


def test_compaction_preserves_tool_call_pairs():
    cm = ContextManager("sys", "solve task", HarnessConfig(max_images_in_context=1))
    for i in range(10):
        cm.add_assistant({
            "role": "assistant",
            "content": f"step {i}",
            "tool_calls": [{"id": f"call_{i}", "type": "function", "function": {"name": "run_shell", "arguments": "{}"}}],
        })
        cm.add_tool_result(f"call_{i}", "x" * 2000)

    cm.force_compact(keep_recent_groups=3)
    msgs = cm.build_messages(context_limit=64_000)
    assert msgs[0]["role"] == "system"
    assert msgs[1]["role"] == "user"
    seen_ids = set()
    for m in msgs:
        if m["role"] == "assistant" and m.get("tool_calls"):
            for tc in m["tool_calls"]:
                seen_ids.add(tc["id"])
        if m["role"] == "tool":
            assert m["tool_call_id"] in seen_ids


def test_prunes_old_images_keeping_only_latest():
    cm = ContextManager("sys", "gui task", HarnessConfig(max_images_in_context=2))
    for i in range(4):
        cm.add_assistant({
            "role": "assistant", "content": None,
            "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": "gui_screenshot", "arguments": "{}"}}],
        })
        cm.add_tool_result(f"c{i}", [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,IMG{i}"}},
            {"type": "text", "text": f"shot {i}"},
        ])
    msgs = cm.build_messages(context_limit=64_000)
    img_urls = [
        p["image_url"]["url"]
        for m in msgs if isinstance(m.get("content"), list)
        for p in m["content"] if p.get("type") == "image_url"
    ]
    assert img_urls == ["data:image/png;base64,IMG2", "data:image/png;base64,IMG3"]


def test_observation_masking_compresses_old_html_but_keeps_early_rules_and_recent():
    cm = ContextManager("sys", "task", HarnessConfig(keep_full_tool_groups=2))
    # Group 0: early rule PDF (<4000 chars, plain text) -> must stay intact
    cm.add_assistant({
        "role": "assistant", "content": None,
        "tool_calls": [{"id": "c0", "type": "function", "function": {"name": "run_shell", "arguments": "{}"}}],
    })
    rule_text = "DIEU 3: khoa so ngay 05. " + ("rule " * 400)
    cm.add_tool_result("c0", rule_text)

    # Group 1: huge raw HTML -> must be masked once older than keep_full_tool_groups
    cm.add_assistant({
        "role": "assistant", "content": None,
        "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "run_shell", "arguments": "{}"}}],
    })
    html_text = "<!doctype html><html><body>" + ("<tr><td>row</td></tr>" * 200) + "</body></html>"
    cm.add_tool_result("c1", html_text)

    # Groups 2 and 3: recent outputs -> must stay intact
    for i in (2, 3):
        cm.add_assistant({
            "role": "assistant", "content": None,
            "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": "run_shell", "arguments": "{}"}}],
        })
        cm.add_tool_result(f"c{i}", "<!doctype html><html><body>" + ("recent " * 200) + "</body></html>")

    msgs = cm.build_messages(context_limit=64_000)
    tool_msgs = {m["tool_call_id"]: m["content"] for m in msgs if m["role"] == "tool"}
    assert tool_msgs["c0"] == rule_text
    assert "earlier tool output masked" in tool_msgs["c1"]
    assert len(tool_msgs["c1"]) < 700
    assert "earlier tool output masked" not in tool_msgs["c2"]
    assert "earlier tool output masked" not in tool_msgs["c3"]
