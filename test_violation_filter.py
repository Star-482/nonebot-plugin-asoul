"""违禁词封禁与复核回归测试，无需启动机器人或调用模型。"""

import asyncio
import importlib
import json
import logging
import sys
import tempfile
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest


class _Finished(Exception):
    """模拟 NoneBot matcher.finish()。"""


class _Matcher:
    module_name = "nonebot_plugin_asoul.agent.commands"

    def handle(self):
        return lambda entry: entry

    async def finish(self, message):
        raise _Finished(message)

    def __init__(self):
        self.messages = []

    async def send(self, message):
        self.messages.append(message)


class _MessageEvent:
    def __init__(self, text=""):
        self.text = text

    def get_user_id(self):
        return "user"

    def get_message(self):
        return types.SimpleNamespace(extract_plain_text=lambda: self.text)


class _Ignored(Exception):
    pass


@pytest.fixture
def moderation(monkeypatch):
    root = Path(__file__).resolve().parent
    package = "asoul_violation_test"

    def stub(name, **attrs):
        module = types.ModuleType(name)
        vars(module).update(attrs)
        monkeypatch.setitem(sys.modules, name, module)

    stub("openai", AsyncOpenAI=object)
    stub("nonebot", __path__=[])
    stub("nonebot.adapters", __path__=[], Event=_MessageEvent)
    stub("nonebot.adapters.qq", __path__=[])
    stub("nonebot.adapters.qq.event", MessageEvent=_MessageEvent)
    stub("nonebot.exception", IgnoredException=_Ignored)
    stub("nonebot.log", logger=logging.getLogger(__name__))
    stub("nonebot.matcher", Matcher=_Matcher)
    stub("nonebot.message", run_preprocessor=lambda entry: entry)
    stub("nonebot.params", CommandArg=lambda: None)
    stub("nonebot.permission", SUPERUSER=object())
    stub("nonebot.plugin", __path__=[])
    stub("nonebot.plugin.on", on_command=lambda *args, **kwargs: _Matcher())
    stub("nonebot.typing", T_State=dict)

    package_dir = root / "nonebot_plugin_asoul"
    stub(package, __path__=[str(package_dir)])
    stub(f"{package}.manage", __path__=[str(package_dir / "manage")])
    stub(f"{package}.markdown", get_blacklist_md=lambda text, *, allow_ai_review: (
        text, allow_ai_review,
    ))

    with tempfile.TemporaryDirectory(prefix="violation-test-", dir=root) as temp_dir:
        config = types.SimpleNamespace(
            data_path=temp_dir, command_priority=15, violation_enabled=True,
            agent_enabled=True, violation_threshold=3, violation_ai_review_enabled=True,
            violation_ai_review_max_records=20, violation_ai_review_model="test",
            agent_api_key="test",
        )
        stub(f"{package}.config", config=config)
        stub(f"{package}.utils", save_json=lambda name, value: (
            Path(temp_dir, name).write_text(json.dumps(value), encoding="utf-8")
        ))
        module_name = f"{package}.manage.violation_filter"
        module = importlib.import_module(module_name)
        start = datetime(2026, 9, 25, tzinfo=UTC)
        monkeypatch.setattr(module, "_now", lambda: start)
        monkeypatch.setattr(module, "_is_agent_reply_trigger", lambda event: True)
        monkeypatch.setattr(module, "_words", ["sample-word"])
        try:
            yield module, start, Path(temp_dir, module._STATS_FILE)
        finally:
            sys.modules.pop(module_name, None)
            sys.modules.pop(f"{package}.agent_provider", None)


def _violate(module, matcher, label):
    with pytest.raises(_Ignored):
        asyncio.run(module.violation_preprocessor(_MessageEvent(f"sample-word {label}"), matcher, {}))


def _request_review(module, message):
    with pytest.raises(_Finished, match=message):
        asyncio.run(module._handle_ai_review(_MessageEvent()))


def test_first_ban_expires_at_24_hours_and_repeat_ban_lasts_a_week(moderation, monkeypatch):
    module, start, path = moderation
    matcher = _Matcher()
    for _ in range(3):
        _violate(module, matcher, "first round")
    first_deadline = start + timedelta(days=1)
    assert module._active_ban("user") == first_deadline
    assert matcher.messages[-1][1] is True

    module._load_stats()
    monkeypatch.setattr(module, "_now", lambda: first_deadline - timedelta(seconds=1))
    with pytest.raises(_Ignored):
        asyncio.run(module.violation_preprocessor(_MessageEvent("普通消息"), matcher, {}))

    monkeypatch.setattr(module, "_now", lambda: first_deadline)
    asyncio.run(module.violation_preprocessor(_MessageEvent("普通消息"), matcher, {}))
    assert "user" not in module._counts
    assert json.loads(path.read_text(encoding="utf-8"))["blacklist"] == {}
    assert module._ban_counts["user"] == 1

    for _ in range(3):
        _violate(module, matcher, "second round")
    assert module._active_ban("user") == first_deadline + timedelta(days=7)
    assert len(module._get_user_violation_records("user")) == 3
    assert all("second round" in r["raw_command"] for r in module._get_user_violation_records("user"))


def test_review_is_once_per_ban_and_unavailable_after_expiry(moderation, monkeypatch):
    module, start, _ = moderation
    matcher = _Matcher()
    for _ in range(3):
        _violate(module, matcher, "first")
    review = AsyncMock(side_effect=[None, (False, "未通过"), (True, "误判")])
    monkeypatch.setattr(module, "_review_violation_history", review)

    _request_review(module, "机会未消耗")
    _request_review(module, "AI 复核未通过")
    _request_review(module, "机会已使用")
    assert review.await_count == 2
    assert module._active_ban("user") == start + timedelta(days=1)

    monkeypatch.setattr(module, "_now", lambda: start + timedelta(days=1))
    _request_review(module, "当前不在黑名单")
    for _ in range(3):
        _violate(module, matcher, "second")
    _request_review(module, "复核通过")
    assert module._active_ban("user") is None
    assert module._ban_counts["user"] == 1


def test_late_review_cannot_clear_a_new_ban(moderation, monkeypatch):
    module, start, _ = moderation
    matcher = _Matcher()
    for _ in range(3):
        _violate(module, matcher, "first")

    async def review(*_):
        monkeypatch.setattr(module, "_now", lambda: start + timedelta(days=1))
        assert module._active_ban("user") is None
        module._add_to_blacklist("user")
        return True, "误判"

    monkeypatch.setattr(module, "_review_violation_history", review)
    _request_review(module, "原封禁已结束")
    assert module._active_ban("user") == start + timedelta(days=8)
    assert module._ban_counts["user"] == 2


def test_legacy_blacklist_is_migrated_and_persisted(moderation, monkeypatch):
    module, start, path = moderation
    path.write_text(json.dumps({
        "blacklist": ["expired", "active", "manual"],
        "counts": {"expired": 3, "active": 3},
        "records": [
            {"user_id": "expired", "time": (start - timedelta(days=2)).isoformat(), "blacklisted": True},
            {"user_id": "active", "time": (start - timedelta(hours=2)).isoformat(), "blacklisted": True},
        ],
        "ai_reviews": {"expired": {"decision": "reject"}, "active": {"decision": "reject"}},
    }), encoding="utf-8")

    module._load_stats()
    assert module._active_ban("expired") is None
    assert "expired" not in module._counts
    assert module._ban_counts == {"expired": 1, "active": 1, "manual": 1}
    assert module._ai_reviews == {"active": {"decision": "reject"}}

    monkeypatch.setattr(module, "_now", lambda: start + timedelta(hours=1))
    module._load_stats()
    assert module._active_ban("active") == start + timedelta(hours=22)
    assert module._active_ban("manual") == start + timedelta(days=1)
