"""Agent 供应商请求头构造。

OpenCode Go 要求同一段对话的所有请求携带稳定的 ``x-opencode-session``。
会话键包含 QQ 标识，不能直接发送给第三方；这里用 API key 做 HMAC，生成稳定但
不可逆的供应商会话 ID。API key 或会话变化时 ID 也随之变化。
"""
import hashlib
import hmac
from urllib.parse import urlsplit


_OPENCODE_HOST = "opencode.ai"
_USER_AGENT = "nonebot-plugin-asoul"


def is_opencode_provider(base_url: str) -> bool:
    """仅识别 OpenCode 官方域名，避免给其他 OpenAI 兼容供应商发送专用头。"""
    try:
        hostname = (urlsplit(base_url).hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    return hostname == _OPENCODE_HOST


def build_provider_headers(
    *,
    base_url: str,
    api_key: str,
    session_key: str,
) -> dict[str, str] | None:
    """为 OpenCode 请求构造按对话稳定、无 QQ 明文标识的请求头。"""
    if not session_key or not is_opencode_provider(base_url):
        return None

    # 用 API key 作为部署私有密钥；即使 QQ 标识空间可枚举，也无法反推原 session_key。
    secret = api_key.encode("utf-8") or b"nonebot-plugin-asoul"
    message = ("x-opencode-session\0" + session_key).encode("utf-8")
    digest = hmac.new(secret, message, hashlib.sha256).hexdigest()
    return {
        "x-opencode-session": f"asoul_{digest[:32]}",
        "User-Agent": _USER_AGENT,
    }
