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


def test_dispatch_image_plan_routes_batch_vs_realtime_and_rejects_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_sb_dir = tmp_path / "fake-img-skill"
    fake_sb = fake_sb_dir / "scripts" / "sb.py"
    fake_sb.parent.mkdir(parents=True)
    fake_sb.write_text("# dummy\n", encoding="utf-8")
    monkeypatch.setenv("SANSHENG_IMAGE_DIR", str(fake_sb_dir))

    # 2 张 -> raw-generate 实时通道
    plan_small = tmp_path / "plan-small.json"
    plan_small.write_text(
        json.dumps([
            {"id": "cover", "prompt": "a", "out": "素材/cover.png", "aspect": "16:9"},
            {"id": "fig1", "prompt": "b", "out": "素材/fig1.png", "aspect": "4:3"},
        ]),
        encoding="utf-8",
    )
    res_small = image_tools.dispatch_image_plan(plan_small, article_dir=tmp_path, dry_run=True)
    assert res_small["mode"] == "raw-generate"
    assert res_small["count"] == 2
    assert all("raw-generate" in cmd for cmd in res_small["commands"])

    # 4 张 -> raw-batch 5 折批处理通道
    plan_batch = tmp_path / "plan-batch.json"
    plan_batch.write_text(
        json.dumps([{"id": f"p{i}", "prompt": f"p{i}", "out": f"素材/p{i}.png"} for i in range(4)]),
        encoding="utf-8",
    )
    res_batch = image_tools.dispatch_image_plan(plan_batch, article_dir=tmp_path, dry_run=True)
    assert res_batch["mode"] == "raw-batch"
    assert res_batch["count"] == 4
    assert "raw-batch" in res_batch["command"]

    # 反例：空计划必须拒绝
    plan_empty = tmp_path / "plan-empty.json"
    plan_empty.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        image_tools.dispatch_image_plan(plan_empty, article_dir=tmp_path, dry_run=True)
