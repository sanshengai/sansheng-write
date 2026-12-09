# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import physical_archive  # noqa: E402


def _env(tmp_path: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["SANSHENG_WRITE_PROFILE_DIR"] = str(SKILL_DIR / "profile.example")
    env["SANSHENG_WRITE_DATA_DIR"] = str(tmp_path / "data")
    return env


def test_write_cli_new_and_check(tmp_path: Path) -> None:
    env = _env(tmp_path)
    r = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "write.py"), "new", "测试随笔", "--mode", "essay", "--base-dir", str(tmp_path / "articles")],
        env=env,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr + r.stdout

    # 反例：空标题必须拒绝
    r_empty = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "write.py"), "new", "   ", "--mode", "essay", "--base-dir", str(tmp_path / "articles")],
        env=env,
        capture_output=True,
        text=True,
    )
    assert r_empty.returncode != 0
    created_dirs = list((tmp_path / "articles").iterdir())
    assert len(created_dirs) == 1
    art = created_dirs[0]
    assert (art / "article-meta.yaml").is_file()
    assert (art / "定稿.md").is_file()

    # 骨架里写着占位符或空内容，先放干净正文验证 check 通过
    (art / "定稿.md").write_text("# 测试随笔\n\n## 第一节\n\n干净正文 -- 测试通过。\n", encoding="utf-8")
    rc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "write.py"), "check", str(art)],
        env=env,
        capture_output=True,
        text=True,
    )
    assert rc.returncode == 0, rc.stdout + rc.stderr

    # 塞入占位符 -> check 必须返回非零退出码
    (art / "定稿.md").write_text("# 测试随笔\n\n待补充 [TODO]\n", encoding="utf-8")
    rc_bad = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "write.py"), "check", str(art)],
        env=env,
        capture_output=True,
        text=True,
    )
    assert rc_bad.returncode != 0


def test_physical_archive_works_without_state_json_and_blocks_conflicts(tmp_path: Path) -> None:
    src = tmp_path / "work" / "20261209-测试文章"
    src.mkdir(parents=True)
    (src / "article-meta.yaml").write_text("title: 测试\n", encoding="utf-8")
    (src / "定稿.md").write_text("# 测试\n\n正文。\n", encoding="utf-8")
    archive_root = tmp_path / "archive"
    archive_root.mkdir()

    # v4.0 无 .state.json 也能正常归档
    receipt = physical_archive.archive_article(src, archive_root, delete_source=False)
    assert receipt["placement"] == "created"
    target = archive_root / src.name
    assert (target / "定稿.md").is_file()
    assert (target / "_physical-archive-receipt.json").is_file()

    # 同内容幂等合并应通过
    receipt2 = physical_archive.archive_article(src, archive_root, delete_source=False)
    assert receipt2["placement"] == "merged"

    # 反例：篡改源文件内容后归档必须因哈希冲突拒绝，不覆盖目标
    (src / "定稿.md").write_text("# 测试\n\n篡改后的内容。\n", encoding="utf-8")
    with pytest.raises(physical_archive.PhysicalArchiveError, match="哈希冲突"):
        physical_archive.archive_article(src, archive_root, delete_source=False)


def test_setup_check_silent_optional_modules_on_example_profile(tmp_path: Path) -> None:
    env = _env(tmp_path)
    r = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "setup_check.py")],
        env=env,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "【可选 · 主题曲" not in r.stdout
    assert "【可选 · 文章播客" not in r.stdout
