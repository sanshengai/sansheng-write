"""只用虚构产品、离线回执和示例地址。"""
import datetime
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import article_plan as ap
import draft_publish as draft
import handoff
import profile_config as pc
import readback
from test_article_plan import article, render

FACTS = dict(product="手机预约服务", primary="在服务台搜索步道名称预约", search="潮汐步道",
             exceptions="团体联系接待处", entries="原文查潮位", evidence="样本公告",
             as_of=datetime.date(2024, 1, 2), opening={"at": 1, "through": 3}, closing={"at": 7})
TEXT = "手机预约请搜「潮汐步道」。\n\n团体联系接待处。\n\n走过山坡。\n\n手机搜「潮汐步道」预约。团体请联系接待处。"


def test_action_independent_views(tmp_path):
    meta = article(tmp_path, TEXT, layout={"action": FACTS})
    plan = ap.build(tmp_path, meta)["reading"]
    opening, closing = plan["spans"]
    assert opening["text"] == TEXT.split("\n\n")[:2]
    assert closing["text"] == [TEXT.split("\n\n")[-1]]
    assert opening["outside"] == closing["outside"] == 0
    assert plan["action"]["as_of"] == "2024-01-02"
    render(tmp_path)
    path = handoff.export_wechat_spec(tmp_path, account="demo")
    spec = json.loads(path.read_text())
    assert spec["layout"]["reading"]["rendered"]["pending"] == []
    digest = ap.sha256(path)
    record = readback.template(spec, digest)
    record["reopened"] = True
    check = lambda: readback.evaluate(spec, digest, record)
    assert check()["status"] == "待核"
    for views in record["views"].values():
        views[0].update(environment="test", blocks=[{"text": t} for t in TEXT.split("\n\n")],
                        source_url=plan["action"]["source_url"])
        assert views[0]["intent_review"] == {"opening/1-3": None, "closing/7-7": None}
        views[0]["intent_review"] = dict.fromkeys(views[0]["intent_review"], True)
    assert check()["status"] == "通过"
    view = record["views"]["web"][0]
    view["source_url"] = "changed"
    view["intent_review"]["closing/7-7"] = False
    failed = [r for r in check()["checks"] if r["failed"]]
    assert len(failed) == 1 and failed[0]["action"] == "closing" and not failed[0]["source_url_matches"]
    view["intent_review"]["closing/7-7"] = None
    assert check()["status"] == "待核"
    view["blocks"][-1]["text"] = "一律到网页报名。"
    assert check()["status"] == "未通过"


def test_optional_and_incomplete(tmp_path):
    d = tmp_path
    for meta in ({}, {"mode": "share"}, {"layout": {"action": False}}, {"layout": False}):
        r = ap.build(d, meta, "山里起雾。")["reading"]
        assert "action" not in r and not r["spans"]
    def plan(action, text=TEXT):
        return ap.build(d, {"layout": {"action": action}}, text)["reading"]
    empty = plan({})
    assert any("evidence" in note for note in empty["review"])
    assert not empty["spans"]
    with pytest.raises(ValueError):
        plan(FACTS, "")
    with pytest.raises(ValueError):
        plan(True)
    issue = plan(dict(FACTS, as_of="无日期", exceptions=None), TEXT.replace("潮汐步道", "潮 汐步道", 1))
    notes = " ".join(issue["review"])
    assert "exceptions" in notes and "核实日期" in notes and "搜索名" in notes
    assert not any("搜索名" in n for n in plan(dict(FACTS, search=None))["review"])
    shared = plan(dict(FACTS, opening={"at": 1}, closing={"at": 1}), "请搜「潮汐步道」。")
    assert {readback.intent_key(s) for s in shared["spans"]} == {"opening/1-1", "closing/1-1"}
    same = plan(dict(FACTS, closing={"at": "潮汐步道"}))
    assert any("重名" in n for n in same["review"])
    assert len(same["spans"]) == 1
    alt = plan(dict(FACTS, closing={"at": 7}), TEXT.split("\n\n手机搜")[0] + "\n\n![潮汐步道](poster.png)")
    assert any("搜索名" in n for n in alt["review"])


def test_entry_agreement_and_legacy(tmp_path, monkeypatch):
    brand = dict(pc.brand(), publish={"source_url_treasure": "https://example.invalid/demo",
                                      "source_url_default": "https://example.invalid/"})
    monkeypatch.setattr(pc, "brand", lambda: brand)
    assert pc.resolve_source_url({"source_url": "default"}) == brand["publish"]["source_url_default"]
    for alias in ("treasure", "https://example.invalid/other"):
        meta = article(tmp_path, TEXT, source_url=alias, layout={"action": FACTS})
        render(tmp_path)
        expect = pc.resolve_source_url(meta)
        assert expect.startswith("https://")
        data = json.loads(handoff.export_publish_manifest(tmp_path).read_text())
        path = handoff.export_wechat_spec(tmp_path, account="demo")
        spec = json.loads(path.read_text())
        assert data["article"]["source_url"] == data["layout"]["reading"]["action"]["source_url"] == expect
        assert spec["targets"][0]["source_url"] == draft.publish_draft(tmp_path, dry_run=True)["action"]["source_url"] == expect
    article(tmp_path, "从前有一片海。")
    render(tmp_path)
    path = handoff.export_wechat_spec(tmp_path, account="demo")
    old = json.loads(path.read_text())
    old["producer_version"] = "5.2.0"
    path.write_text(json.dumps(old))
    assert handoff.export_wechat_spec(tmp_path, account="demo", verify=True) == path
    old["targets"][0]["source_url"] = "wrong"
    path.write_text(json.dumps(old))
    with pytest.raises(ValueError):
        handoff.export_wechat_spec(tmp_path, account="demo", verify=True)


def test_draft_receipt_separates_address_and_use(tmp_path, monkeypatch):
    article(tmp_path, TEXT, layout={"action": FACTS}, source_url="https://example.invalid/info")
    render(tmp_path)
    monkeypatch.setattr(draft.wx, "load_wechat_credentials", lambda **kw: ("demo", "demo"))
    monkeypatch.setattr(draft.wx, "publish_draft", lambda **kw: {"media_id": "sample"})
    html = draft._extract_body((tmp_path / "定稿.html").read_text())
    item = {"title": "海边的村庄", "content": html}
    monkeypatch.setattr(draft.wx, "get_draft", lambda **kw: {"news_item": [item]})
    assert draft.publish_draft(tmp_path)["action"]["source_url_matches"] is None
    item["content_source_url"] = "https://example.invalid/other"
    assert draft.publish_draft(tmp_path)["action"]["source_url_matches"] is False
    item["content_source_url"] = "https://example.invalid/info"
    assert draft.publish_draft(tmp_path)["action"]["source_url_matches"] is True
