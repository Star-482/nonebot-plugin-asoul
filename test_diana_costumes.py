"""不启动 NoneBot 的 Diana 服装解锁回归测试。"""

from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def diana_modules():
    root = Path(__file__).resolve().parent
    package_dir = root / "nonebot_plugin_asoul" / "diana"
    package_name = "asoul_diana_costume_test_bundle"

    package = types.ModuleType(package_name)
    package.__path__ = [str(package_dir)]
    sys.modules[package_name] = package

    core = importlib.import_module(f"{package_name}.core")
    costumes = importlib.import_module(f"{package_name}.costumes")
    return core, costumes, package_dir / "data"


def test_achievement_costume_accepts_persisted_event_flag(diana_modules):
    core, costumes, data_dir = diana_modules
    pet = core.PetState.create("achievement-user")
    pet.achievement_flags[core.AchievementFlag.event("streak_7")] = True
    service = costumes.CostumeService(data_dir)

    can_unlock, reason = service.check_unlock(pet, "shuiyi")

    assert can_unlock is True
    assert reason == ""
    result = service.unlock(pet, "shuiyi")
    assert result["success"] is True
    assert "shuiyi" in pet.owned_outfits


def test_achievement_costume_remains_locked_without_event_flag(diana_modules):
    core, costumes, data_dir = diana_modules
    pet = core.PetState.create("new-user")
    service = costumes.CostumeService(data_dir)

    assert service.check_unlock(pet, "shuiyi") == (False, "成就条件未达成")
