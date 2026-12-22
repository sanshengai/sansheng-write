# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import image_tools  # noqa: E402


def test_pillow_watermark_modifies_corner_and_keeps_size(tmp_path: Path) -> None:
    photo = tmp_path / "photo.png"
    logo = tmp_path / "logo.png"
    Image.new("RGB", (600, 400), (240, 240, 240)).save(photo)
    Image.new("RGBA", (120, 40), (47, 111, 143, 255)).save(logo)
    before_pixel = Image.open(photo).getpixel((570, 380))

    applied = image_tools.apply_watermark_pillow(photo, logo)
    assert applied is True
    with Image.open(photo) as im_out:
        assert im_out.size == (600, 400)
        assert im_out.getpixel((570, 380)) != before_pixel


def test_compress_for_wechat_converts_webp_to_jpg_and_rejects_bad_file(tmp_path: Path) -> None:
    webp = tmp_path / "sample.webp"
    Image.new("RGB", (1800, 1000), (80, 120, 160)).save(webp, format="WEBP")

    converted = image_tools.compress_for_wechat(webp, max_edge=1200, max_bytes=500 * 1024)
    assert converted.suffix.lower() == ".jpg"
    assert converted.is_file()
    with Image.open(converted) as im:
        assert im.width <= 1200

    # 反例：缺失文件必须拒绝
    with pytest.raises(FileNotFoundError):
        image_tools.compress_for_wechat(tmp_path / "nope.png")

    # 反例：损坏文件必须拒绝
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"not-a-valid-image")
    with pytest.raises(Exception):
        image_tools.compress_for_wechat(broken)


def test_dispatch_image_plan_uses_raw_batch_with_real_size_and_rejects_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_sb_dir = tmp_path / "fake-img-skill"
    fake_sb = fake_sb_dir / "scripts" / "sb.py"
    fake_sb.parent.mkdir(parents=True)
    fake_sb.write_text("# dummy\n", encoding="utf-8")
    monkeypatch.setenv("SANSHENG_IMAGE_DIR", str(fake_sb_dir))

    plan = tmp_path / "plan.json"
    plan.write_text(
        json.dumps([
            {"id": "cover", "prompt": "a", "out": "素材/cover.png", "aspect": "2.35:1"},
            {"id": "fig1", "prompt": "b", "out": "素材/fig1.png", "aspect": "3:4"},
        ]),
        encoding="utf-8",
    )
    res = image_tools.dispatch_image_plan(plan, article_dir=tmp_path, dry_run=True)
    assert res["mode"] == "raw-batch"
    assert "--threshold" not in res["command"]  # 批量策略归 sansheng-image 的配置
    w, h = (int(x) for x in res["jobs"][0]["size"].split("x"))
    assert w % 16 == h % 16 == 0 and abs(w / h - 2.35) < 0.03
    assert res["jobs"][1]["size"] == "1152x1536"
    assert "--threshold" in image_tools.dispatch_image_plan(plan, article_dir=tmp_path, batch_threshold=4, dry_run=True)["command"]

    # 反例：出图命令返回 0 但没有产物，不能当成功
    with pytest.raises(RuntimeError, match="未完成"):
        image_tools.dispatch_image_plan(plan, article_dir=tmp_path)
    # 反例：画幅写错
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"prompt": "x", "aspect": "wide"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="画幅"):
        image_tools.dispatch_image_plan(bad, article_dir=tmp_path, dry_run=True)

    # 反例：空计划必须拒绝
    plan_empty = tmp_path / "plan-empty.json"
    plan_empty.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        image_tools.dispatch_image_plan(plan_empty, article_dir=tmp_path, dry_run=True)


def test_process_images_converts_once_updates_refs_and_leaves_cover_alone(tmp_path: Path) -> None:
    import os

    assets = tmp_path / "素材"
    assets.mkdir()
    profile = tmp_path / "profile" / "brand"
    profile.mkdir(parents=True)
    Image.new("RGBA", (120, 40), (255, 0, 0, 255)).save(profile / "logo.png")
    Image.frombytes("RGB", (900, 900), os.urandom(900 * 900 * 3)).save(assets / "noise.png")
    Image.new("RGB", (800, 600), (240, 240, 240)).save(assets / "shot.webp")
    Image.new("RGB", (2350, 1000), (9, 9, 9)).save(assets / "cover.png")
    md = tmp_path / "定稿.md"
    md.write_text("![a](素材/noise.png)\n![b](素材/shot.webp)\n", encoding="utf-8")

    r1 = image_tools.process_article_images(tmp_path, profile_dir=profile.parent)
    assert r1["watermarked"] == 2
    assert md.read_text(encoding="utf-8") == "![a](素材/noise.jpg)\n![b](素材/shot.jpg)\n"
    assert (tmp_path / "过程记录/原图/素材/noise.png").is_file()
    assert Image.open(assets / "cover.png").size == (2350, 1000)

    before = (assets / "noise.jpg").read_bytes()
    r2 = image_tools.process_article_images(tmp_path, profile_dir=profile.parent)
    assert r2["watermarked"] == 0 and r2["converted"] == []
    assert (assets / "noise.jpg").read_bytes() == before  # 重跑不会丢水印或反复压缩
