"""OpenCode 供应商会话头回归测试（不依赖 NoneBot 运行时）。"""
import importlib.util
from pathlib import Path


_MODULE_PATH = (
    Path(__file__).resolve().parent
    / "nonebot_plugin_asoul"
    / "agent_provider.py"
)
_SPEC = importlib.util.spec_from_file_location("agent_provider", _MODULE_PATH)
assert _SPEC and _SPEC.loader
_PROVIDER = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_PROVIDER)


def _headers(session_key: str, base_url: str = "https://opencode.ai/zen/go/v1"):
    return _PROVIDER.build_provider_headers(
        base_url=base_url,
        api_key="test-api-key",
        session_key=session_key,
    )


def test_opencode_session_header_is_stable_and_opaque():
    first = _headers("dm:qq-user-123")
    second = _headers("dm:qq-user-123")

    assert first == second
    assert first["x-opencode-session"].startswith("asoul_")
    assert "qq-user-123" not in first["x-opencode-session"]
    assert first["User-Agent"] == "nonebot-plugin-asoul"


def test_different_conversations_get_different_session_headers():
    assert _headers("dm:user-a") != _headers("dm:user-b")
    assert _headers("dm:same-id") != _headers("group:same-id")


def test_api_key_change_rotates_session_header():
    first = _headers("dm:user-a")
    second = _PROVIDER.build_provider_headers(
        base_url="https://opencode.ai/zen/go/v1",
        api_key="another-api-key",
        session_key="dm:user-a",
    )
    assert first != second


def test_non_opencode_provider_gets_no_special_headers():
    assert _headers("dm:user-a", "https://api.openai.com/v1") is None
    assert _headers("dm:user-a", "https://opencode.ai.example.com/v1") is None


def test_opencode_hostname_matching_is_case_insensitive():
    assert _headers("dm:user-a", "https://OPENCODE.AI./zen/go/v1") is not None
