"""合成、旧稿核对与独立渲染登记。"""
from pathlib import Path
import sys

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import article_plan as ap
import device_groups as dg


def captures(d, size=(432, 768)):
    refs = ["one.png", "two.png"]
    sources = {}
    for ref, color in zip(refs, ("blue", "yellow")):
        Image.new("RGB", size, color).save(d/ref)
        sources[ref] = dict(kind="emulator", record=ref, size=list(size), sha256=ap.sha256(d/ref))
    return {"group.png": refs}, {"device_sources": sources}


def test_new_phones_and_registration(tmp_path):
    d = tmp_path
    groups, cfg = captures(d)
    result, = dg.compose(d, groups, config=cfg)
    path = d/"group.png"
    im = Image.open(path).convert("RGBA")
    for x, y, w, h in result["screens"]:
        assert [w, h] == [432, 768]
        assert im.getpixel((x, y)) == (255, 255, 255, 255)
        assert im.getpixel((x+7, y+7)) == (18, 22, 25, 255)
        assert im.getpixel((x-13, y-12+174)) == (72, 77, 79, 255)
        assert im.getpixel((x+w+12, y-12+216)) == (72, 77, 79, 255)
        assert im.getpixel((x-13, y+400)) == (255, 255, 255, 255)
    for x in (0, im.width-1):
        for y in (0, im.height-1):
            assert im.getpixel((x, y))[3] == 0
    assert im.getpixel((im.width//2, 0)) == (255, 255, 255, 255)
    # 独立渲染可以有不同壳色，须保留原屏内容、侧键、圆角和完整采集记录。
    x, y, w, h = result["screens"][0]
    im.putpixel((x-4,y+h//2), (22, 22, 22, 255))
    im.save(path)
    assert dg.compose(d, groups, config=cfg, dry_run=True) == [result]
    with pytest.raises(ValueError, match="不同内容"):
        dg.compose(d, groups)
    for pt in ((x+42, y+1), (x+w//2, y+h//2), (x-13, y-12+174), (0, 0)):
        bad = im.copy()
        bad.putpixel(pt, (255, 255, 255, 255))
        bad.save(path)
        with pytest.raises(ValueError, match="不同内容"):
            dg.compose(d, groups, config=cfg)
    im.save(path)
    with pytest.raises(ValueError, match="不同内容"):
        dg.compose(d, {"group.png": ["two.png","one.png"]}, config=cfg)
    cfg["device_sources"]["one.png"]["sha256"] = "0"*64
    with pytest.raises(ValueError, match="采集摘要"):
        dg.compose(d, groups, config=cfg)


def test_legacy_phones_do_not_change(tmp_path):
    d = tmp_path
    groups, cfg = captures(d, (108, 192))
    im, positions = dg._legacy([Image.open(d/name).convert("RGBA") for name in groups["group.png"]], cfg)
    path = d/"group.png"
    im.save(path)
    original = path.read_bytes()
    row, = dg.compose(d, groups, config=cfg)
    assert row["screens"] == positions and path.read_bytes() == original
    Image.new("RGB", (108,192), "red").save(d/"one.png")
    with pytest.raises(ValueError, match="采集摘要"):
        dg.compose(d, groups, config=cfg)
    with pytest.raises(ValueError, match="不同内容"):
        dg.compose(d, groups)
    assert path.read_bytes() == original
    with pytest.raises(ValueError, match="没有待合成"):
        dg.compose(d, {"group.png": []})
    images, missing = [{"path":"group.png", "alt":""}], []
    dg.annotate(d, images, {"device_groups":{"group.png":[]}}, missing, [])
    assert not missing and "geometry" not in images[0]


def test_css_only_applies_to_groups():
    body = ('<img src="pair.png" style="border:1px solid grey;border-color:#aaa;'
            'box-shadow:0 0 3px #eee;background-color:gray;width:100%;">'
            '<img src="other.png" style="background:gray">')
    result = dg.style_groups(body, [{"path":"pair.png","role":"device_group"}], "12px")
    pair, other = result.split("><")
    assert "gray" not in pair and "grey" not in pair and "#aaa" not in pair
    assert "width:100%" in pair and "background:transparent" in pair and "border:0" in pair
    assert "background:gray" in other
