#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""setup.py -- 交互式配置引导：只收集你启用的可选模块配置。

    python scripts/setup.py

主线功能（选题 / 大纲 / 正文 / 冷读改稿 / 标题 / 微信排版与预览）不需要运行本脚本。
本脚本只管三个可选扩展：主题曲与版画封面（music）、双引擎播客（podcast）、官网同步（website）。
多平台分发（小红书 / 微博 / X）已拆至独立的 `sansheng-distribute` Skill。

永远不打印任何密钥的值；密钥放 `~/.config/sansheng-write/wechat.env`，本脚本只写 profile `brand.yaml`。
"""
from __future__ import annotations

import io
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

import profile_config as pc  # noqa: E402

OK, DOT = "✅", "·"

MODULES: list[dict[str, Any]] = [
    {
        "key": "music",
        "section": "music",
        "name": "文章主题曲与版画封面",
        "what": "按主题曲生成单自动调外部音乐引擎出歌、出方向 A 无字版画封面并写入 AUDIO-CARD",
        "need": "自备外部音乐生成命令（如 Colab Music3 / MiniMax CLI）或手工上传 MP3；可选封面命令",
        "without": "完全不影响写作、配图、排版与公众号草稿箱",
        "fields": [
            ("command", "外部音乐生成命令模板（支持 {prompt_file} {lyrics_file} {output} {duration} {seed}；留空=手工接入 MP3）", False),
            ("cover_command", "方向 A 无字版画封面命令模板（支持 {motif} {palette} {output}；留空=跳过）", False),
            ("provider", "音乐提供方标识（如 minimax-colab / external）", False),
            ("model", "音乐模型标识（如 music-3）", False),
        ],
    },
    {
        "key": "podcast",
        "section": "podcast",
        "name": "双主持播客（双引擎，不弹前台窗口）",
        "what": "从定稿生成 64k 单声道 MP3 + faststart M4A 双主持播客，支持 NotebookLM 命令行或自备 Drama 3 脚本",
        "need": "ffmpeg + 已登录的 notebooklm 或 nlm 命令（或 Drama 3 脚本与音色目录）",
        "without": "完全不影响写作、排版与公众号草稿箱",
        "fields": [
            ("engine", "默认引擎（notebooklm 或 drama3）", False),
            ("drama3_script", "Drama 3 批量脚本路径（只用 notebooklm 可留空）", False),
            ("drama3_voice_dir", "Drama 3 音色目录（内有 <角色>.wav 与 prompt_text；只用 notebooklm 可留空）", False),
            ("focus_prompt", "播客主持风格提示词（单行或提示词文件路径，可留空）", False),
        ],
        "switches": [
            ("wechat_embed", "在公众号定稿里自动插入播客音频卡？", False),
        ],
    },
    {
        "key": "website",
        "section": "publish",
        "name": "独立网站一键同步",
        "what": "`write.py finalize` 录入正式链接后，自动把定稿与媒体同步到你的个人网站",
        "need": "一条接受 `{code}` 参数的网站同步命令（如 `python3 web/scripts/publish_article.py {code} --json`）",
        "without": "完全不影响写作、排版、公众号草稿箱与本地作品台账",
        "fields": [
            ("website_command", "网站同步命令模板（支持 {code} {article_dir}）", True),
        ],
    },
]


def _interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _ask_yes_no(prompt: str, default: bool) -> bool:
    hint = "Y/n" if default else "y/N"
    try:
        raw = input(f"  {prompt} ({hint}): ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        raise SystemExit(130)
    if not raw:
        return default
    return raw in ("y", "yes", "是")


def _ask_text(prompt: str, current: str = "") -> str:
    shown = f"  {prompt}"
    if current:
        shown += f"\n    当前：{current}\n    直接回车保留，输入新值覆盖"
    try:
        raw = input(f"{shown}\n  > ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        raise SystemExit(130)
    return raw or current


def _profile_writable() -> Path | None:
    if pc.using_example_profile():
        return None
    return pc.profile_dir() / "brand.yaml"


def _current_state(brand_cfg: dict[str, Any], mod: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    sec = brand_cfg.get(mod["section"]) or {}
    if mod["key"] == "music":
        enabled = bool(sec.get("command") or sec.get("cover_command"))
        return enabled, sec
    if mod["key"] == "podcast":
        enabled = bool(sec.get("enabled"))
        return enabled, sec
    if mod["key"] == "website":
        enabled = bool(sec.get("website_command"))
        return enabled, sec
    return False, {}


def _print_module(m: dict[str, Any], enabled: bool) -> None:
    mark = OK if enabled else DOT
    print(f"\n{mark} {m['name']}" + ("（已启用）" if enabled else ""))
    print(f"    能做什么：{m['what']}")
    print(f"    需要你提供：{m['need']}")
    print(f"    不启用会怎样：{m['without']}")


def _write_profile(target: Path, updates: dict[str, dict[str, Any]]) -> bool:
    """仅在安装 ruamel.yaml 时就地改写（保留注释）；否则打印 YAML 片段由用户手动粘贴。"""
    try:
        from ruamel.yaml import YAML  # noqa: PLC0415
    except ImportError:
        _print_snippet(target, updates)
        return False

    yaml_rt = YAML()
    yaml_rt.preserve_quotes = True
    data: dict[str, Any] = {}
    if target.is_file():
        with target.open(encoding="utf-8") as f:
            data = yaml_rt.load(f) or {}

    for section, vals in updates.items():
        slot = data.setdefault(section, {})
        for k, v in vals.items():
            slot[k] = v

    backup = target.with_suffix(target.suffix + ".bak")
    if target.is_file():
        backup.write_bytes(target.read_bytes())

    buf = io.StringIO()
    yaml_rt.dump(data, buf)
    target.write_bytes(buf.getvalue().encode("utf-8"))
    if backup.exists():
        print(f"  （原文件已备份到 {backup.name}）")
    return True


def _print_snippet(target: Path, updates: dict[str, dict[str, Any]]) -> None:
    import yaml

    print()
    print("  ⚠ 未安装 ruamel.yaml，为避免抹掉 profile 注释，本次不直接写盘。")
    print(f"    请安装 `pip install ruamel.yaml` 后重跑，或将下面片段粘进 {target}：")
    print()
    snippet = yaml.safe_dump(updates, allow_unicode=True, sort_keys=False, width=100)
    for line in snippet.splitlines():
        print("      " + line)
    print()


def main() -> int:
    try:
        pc.bind_workspace(Path.cwd())
    except pc.WorkspaceBindingError as exc:
        print(f"  ❌ 工作区绑定失败：{exc}")
        return 2

    print("=" * 64)
    print("  sansheng-write 可选模块配置引导")
    print("=" * 64)
    print()
    print("  主线功能（选题 / 大纲 / 正文 / 冷读改稿 / 标题 / 微信排版与预览）零配置可用。")
    print("  下面仅引导可选扩展，不需要就一路回车跳过。")

    target = _profile_writable()
    if target is None:
        print()
        print("  ⚠ 当前运行在仓内 profile.example 上，不能写入个人配置。")
        print("    请先复制一份你自己的 profile：")
        print()
        print("      cp -r profile.example ~/my-write-profile")
        print("      export SANSHENG_WRITE_PROFILE_DIR=~/my-write-profile")
        print()
        return 2

    brand_cfg = pc.brand()
    if not _interactive():
        print()
        print("  检测到非交互环境，改为打印可选模块清单：")
        for m in MODULES:
            on, _ = _current_state(brand_cfg, m)
            print(f"    [{'x' if on else ' '}] {m['name']}：{m['what']}")
        print()
        print("  在交互式终端运行 `python3 scripts/setup.py` 完成配置。")
        return 0

    updates: dict[str, dict[str, Any]] = {}
    turned_on: list[str] = []

    for m in MODULES:
        was_on, cur = _current_state(brand_cfg, m)
        _print_module(m, was_on)
        if not _ask_yes_no("启用或更新？", default=was_on):
            if m["key"] == "podcast":
                updates.setdefault("podcast", {})["enabled"] = False
            continue

        sec_vals: dict[str, Any] = {}
        ok = True
        for field, desc, required in m["fields"]:
            got = _ask_text(desc, str(cur.get(field) or ""))
            if required and not got:
                print(f"    ⚠ {field} 为必填项，本次跳过该模块。")
                ok = False
                break
            if got:
                sec_vals[field] = got
        if not ok:
            continue
        if m["key"] == "podcast":
            sec_vals["enabled"] = True
        for field, prompt, default in m.get("switches", []):
            cur_val = cur.get(field)
            sec_vals[field] = _ask_yes_no(
                prompt,
                default=bool(cur_val) if cur_val is not None else default,
            )
        updates.setdefault(m["section"], {}).update(sec_vals)
        turned_on.append(m["name"])

    print()
    print("-" * 64)
    if not updates:
        print("  未改动任何可选模块 -- 主线功能照常可用。")
        return 0

    print("  将更新：" + (" / ".join(turned_on) if turned_on else "关闭选项"))
    print(f"  目标：{target}")
    if not _ask_yes_no("确认写入？", default=True):
        print("  已取消，未改动任何文件。")
        return 0

    written = _write_profile(target, updates)
    print()
    if written:
        print(f"  {OK} 已写入。运行 `python3 scripts/setup_check.py` 核验。")
    else:
        print("  ⏸ 未写盘（缺 ruamel.yaml）。按上面片段手动粘入即可。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
