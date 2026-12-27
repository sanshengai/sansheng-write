import copy
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import xhs
import write


def example():
    return json.loads(re.search(r"```json\n(.*?)\n```", (ROOT/"references/xhs.md").read_text(encoding="utf-8"), re.S)[1])


def test_story_and_split(tmp_path):
    data = example()
    a = xhs.plan(data)[0]
    assert "product" not in a
    b = dict(copy.deepcopy(a), number=2, question="纸能换颜色吗？", title="换纸再观察")
    data["notes"].append(b)
    assert len(xhs.plan(data)) == 2
    with pytest.raises(ValueError):
        xhs.plan(data, [a])
    (tmp_path/"01.png").write_bytes(b"local image")
    (tmp_path/"plan.json").write_text(json.dumps(data))
    args = ["xhs", str(tmp_path/"plan.json"), "--note", "2", "--media", str(tmp_path), "--spec", str(tmp_path/"note.json")]
    assert write.main(args) == 0
    target = json.loads((tmp_path/"note.json").read_text(encoding="utf-8"))["targets"][0]
    assert target["endpoint"] == "offline" and "account" not in target and target["title"] == b["title"]
    assert write.main(args) == 2


def test_reject(tmp_path):
    a = example()["notes"][0]
    for bad in ({}, {"notes":[]}, {"notes":[dict(a, text="请扫码下载")]},
                {"notes":[dict(a, sources={})]}, {"notes":[dict(a, pages=[])]},
                {"notes":[dict(a, product={"relationship":"我的工具","scope":"网页","source":"a"})]}):
        with pytest.raises(ValueError):
            xhs.plan(bad)
    with pytest.raises(ValueError):
        xhs.spec(a, tmp_path)
    with pytest.raises(ValueError):
        xhs.check_note(dict(a, title="真题讲解"))
    with pytest.raises(ValueError):
        xhs.check_note(dict(a, pages=[dict(a["pages"][0],layout="review",items=["扫码下载"])]))
    a["pages"][0]["layout"] = "exam"
    src = a["sources"]["a"]
    src["type"] = "example"
    with pytest.raises(ValueError):
        xhs.check_note(a)
    src.update(type="exam", region="甲地", name="观察题", year="2018", fact="甲地2019观察题")
    with pytest.raises(ValueError):
        xhs.check_note(a)
    src["year"] = "2019"
    xhs.check_note(a)


def test_video_and_root(tmp_path, monkeypatch, capsys):
    a = example()["notes"][0]
    del a["pages"]
    a["video"] = dict(source="a", file="a.mp4", segment="2-4s", purpose="演示")
    (tmp_path/"a.mp4").write_bytes(b"video fixture")
    assert xhs.spec(a, tmp_path)["assets"][0]["kind"] == "video"
    monkeypatch.setattr(write.pc, "physical_archive_dir", lambda:tmp_path)
    monkeypatch.setattr(write.pc, "distribute_channel", lambda name:{"offline_subdir":"out"})
    assert write.main(["xhs-root"]) == 2
    (tmp_path/"out").mkdir()
    assert write.main(["xhs-root"]) == 0
    assert Path(capsys.readouterr().out.strip()) == tmp_path.resolve()/"out"
