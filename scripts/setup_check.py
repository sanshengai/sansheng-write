#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""setup_check.py -- sansheng-write v4.0 轻量环境体检（零 Node 依赖；未启用可选模块静默）。"""
from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import image_tools
import profile_config as pc
import wechat_api as wx

OK, WARN, BAD = "✅", "⚠️ ", "❌"


def _py_mod(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _env_present(name: str) -> bool:
    return bool(os.environ.get(name, "").strip() or pc.load_secret(name, required=False))


def main() -> int:
    try:
        pc.bind_workspace(Path.cwd())
    except pc.WorkspaceBindingError as exc:
        print(f"{BAD} 工作区绑定失败：{exc}")
        return 1

    print("=" * 56)
    print("  sansheng-write v4.0 环境体检")
    print("=" * 56)

    py_ok = sys.version_info >= (3, 10)
    yaml_ok = _py_mod("yaml")
    pil_ok = _py_mod("PIL")

    print("\n【核心能力】写作 / 防泄底 / 微信排版 / 预览")
    print(f"  {OK if py_ok else BAD} Python {sys.version_info.major}.{sys.version_info.minor} (需 3.10+)")
    print(f"  {OK if yaml_ok else BAD} PyYAML" + ("" if yaml_ok else "  -> pip install pyyaml"))
    print(f"  {OK if pil_ok else WARN} Pillow (水印与图片压缩)" + ("" if pil_ok else "  -> pip install pillow"))
    if pc.using_example_profile():
        print(f"  {WARN} profile   使用示例配置（设 SANSHENG_WRITE_PROFILE_DIR 切换私有品牌）")
    else:
        print(f"  {OK} profile   {pc.profile_dir()}")
        va = pc.voice_anchors_file()
        print(f"  {OK if va.is_file() else WARN} 原声锚点  {va}")

    print("\n【发布与协作】微信草稿箱 / 配图委派")
    app_id, secret = wx.load_wechat_credentials(required=False)
    wx_ok = bool(app_id and secret)
    print(f"  {OK if wx_ok else WARN} 微信草稿 API  {'已配凭证' if wx_ok else '未配（仍可用 preview.html 一键复制粘贴）'}")
    sb = image_tools.find_sansheng_image_sb()
    print(f"  {OK if sb else WARN} sansheng-image  {sb if sb else '未检测到同级目录（纯截图/手动配图不受影响）'}")

    # 可选模块：仅在 profile 显式启用时打印（未启用即静默）
    mcfg = pc.music_config()
    if str(mcfg.get("command") or "").strip() or str(mcfg.get("cover_command") or "").strip():
        print("\n【可选 · 主题曲与方向 A 封面】")
        print(f"  {OK if mcfg.get('command') else WARN} 作曲命令  {'已配置' if mcfg.get('command') else '未配置（手动交单）'}")
        print(f"  {OK if mcfg.get('cover_command') else WARN} 封面命令  {'已配置' if mcfg.get('cover_command') else '未配置'}")

    pcfg = pc.podcast_config()
    if pcfg.get("enabled"):
        ff_ok = bool(shutil.which("ffmpeg"))
        nb_ok = bool(shutil.which("notebooklm"))
        d3_ok = Path(str(pcfg.get("drama3_script") or "")).is_file()
        print("\n【可选 · 文章播客】")
        print(f"  {OK if ff_ok else BAD} ffmpeg      {'已安装' if ff_ok else '缺失（转码 64k 单声道必需）'}")
        print(f"  {OK if nb_ok else WARN} notebooklm  {'已安装' if nb_ok else '未安装（pip install notebooklm-py）'}")
        if pcfg.get("drama3_script"):
            print(f"  {OK if d3_ok else WARN} drama3 备选 {'已就绪' if d3_ok else '脚本未找到'}")

    return 0 if (py_ok and yaml_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
