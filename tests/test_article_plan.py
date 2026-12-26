"""只用合成素材检查定位、例外与交接，不把测试文件当成可播放的节目。"""
from pathlib import Path
import json
import re
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import article_plan as ap
import checks
import draft_publish as draft
import generate_recommend_html as rec
import handoff
import write
import wechat_api as wx


def article(d, text="首段。\n\n末段。", **meta):
    folder = d / "素材"
    folder.mkdir(exist_ok=True)
    (folder/"cover.png").write_bytes(b"cover")
    (d/"定稿.md").write_text(text, encoding="utf-8")
    info = {"mode": "share", "title": "海边的村庄", **meta}
    (d/"article-meta.yaml").write_text(yaml.safe_dump(info, allow_unicode=True), encoding="utf-8")
    return info


def render(d):
    assert write.main(["render", str(d)]) == 0
    return (d/"定稿.html").read_text(encoding="utf-8")


def test_long_multimedia_roundtrip(tmp_path, capfd):
    d = tmp_path
    text = "\n\n".join(["## 潮起", "开场见闻", "大海与山川"*10000, "【发布媒体:a】",
                         "### 甲", "中间见闻", "![日出](素材/recover.jpg)", "**图1：霞光**",
                         "【发布媒体:b】", "### 乙", '<span title="'+"星"*41000+'">落日</span>',
                         "|地名|来历|\n|---|---|\n|海滨|"+ "流传"*100 +"|",
                         "【发布媒体:mv】", "末段见闻"])
    article(d, text, lead={"line1":"海岸"}, part_subtitles=["晨曦"], tail={"path":"素材/end.png", "caption":"灯火"},
            media={"theme":{"path":"素材/song.mp3", "cover":"素材/song.png"}},
            local_recommend=[{"title":"昨日", "url":"https://mp.weixin.qq.com/s/y"}])
    for name in ("a.mp4", "b.mp4", "mv.mp4", "recover.jpg", "end.png", "song.mp3", "song.png"):
        (d/"素材"/name).write_bytes(name.encode())
    first = render(d)
    assert render(d) == first
    assert first.count("<section") == first.count("</section>")
    assert checks.check_article_dir(d, for_delivery=True)["warnings"] == []
    assert draft.publish_draft(d, dry_run=True)["route"] == "handoff"
    assert write.main(["handoff", str(d), "--wechat-account", "main"]) == 0
    spec = handoff.export_wechat_spec(d, account="main", verify=True)
    assert [s["id"] for s in json.loads(spec.read_text())["media_slots"]] == ["theme","a","b","mv"]
    body = spec.parent/"article.html"
    preview = (d/"preview.html").read_text()
    assert re.findall(r'data-slot="(\w+)"', preview) == ["theme","a","b","mv"]
    assert "素材/song.png" in preview and "复制到公众号" not in preview
    for html in [draft._extract_body(first), preview, body.read_text()]:
        assert html.count("大海与山川") == 10000 and "星"*41000 in html
        items = ["潮起","开场见闻","中间见闻","recover.jpg","图1：霞光","落日","末段见闻","灯火","推荐阅读","mp-common-profile"]
        offsets = [html.index(t) for t in items]
        assert offsets == sorted(offsets)
    log = "".join(capfd.readouterr())
    assert not re.search("超限|篇幅|字数|精简|缩短|20000|字符数|长度预警", log)
    original = body.read_text()
    body.write_text(original.split("末段见闻")[0])
    with pytest.raises(ValueError, match="交接正文"):
        handoff.export_wechat_spec(d, account="main", verify=True)
    body.write_text(original)
    (d/"素材/a.mp4").write_bytes(b"changed")
    with pytest.raises(ValueError, match="素材"):
        handoff.export_wechat_spec(d, account="main", verify=True)
    (d/"定稿.html").write_text(first.replace("末段见闻",""))
    assert not checks.check_article_dir(d, for_delivery=True)["ok"]


def test_overrides_and_existing_media(tmp_path, monkeypatch):
    d = tmp_path
    info = article(d, "第一段\n\n【发布媒体:podcast】\n\n收尾", components={"lead": None})
    monkeypatch.setattr(ap.pc, "brand", lambda: {"production":{"defaults":{"lead":"prefer"}}})
    (d/"素材/podcast.mp3").write_bytes(b"podcast")
    plan = ap.build(d, info)
    assert not plan["missing"] and plan["lead"] is False and any("导读" in x for x in plan["review"])
    assert [s["id"] for s in plan["media"]] == ["podcast"]
    assert ap.build(d,{**info,"components":False})["missing"]
    info = article(d, components=False, lead={"line1":"隐藏"}, part_subtitles=["旧设置"])
    plan = ap.build(d,info)
    assert not any(plan[k] for k in ["media","card","lead","recommendations","review","missing","candidates"])
    assert "隐藏" not in render(d)
    assert write.main(["handoff", str(d)]) == 0


def test_missing_disabled_and_legacy(tmp_path):
    d = tmp_path
    info = article(d, music_enabled=False, podcast_enabled=False)
    (d/"主题.mp3").write_bytes(b"song")
    (d/"_music-manifest.json").write_text(json.dumps({"schema_version":2,"audio_file":"主题.mp3",
        "audio_sha256":ap.sha256(d/"主题.mp3")}))
    assert not ap.build(d,info)["media"]
    plan = ap.build(d,{**info,"components":{"theme":"auto","song_cover":True}})
    assert [s["id"] for s in plan["media"]] == ["theme"]
    assert plan["missing"] and "歌封" in plan["missing"][0]
    assert ap.build(d,{**info, "components":{"mv":True}})["missing"]
    assert not ap.build(d,{**info,"components":{"theme":True}})["missing"]
    assert ap.build(d,{**info,"media":{"demo":"test.mp4"}})["missing"]
    for text in ("", "  ", "【发布媒体:x】\n【发布媒体:x】", "【发布媒体:】"):
        with pytest.raises(ValueError):
            ap.build(d,info,text)
    with pytest.raises(ValueError, match="越出"):
        ap.build(d, {"media":{"x":"../x.mp4"}}, "【发布媒体:x】")
    info = article(d,"开头\n\n【发布媒体:x】\n\n末段")
    assert write.main(["plan",str(d)]) == 2
    with pytest.raises(ValueError,match="媒体 x"):
        handoff.export_publish_manifest(d)
    (d/"素材/x.mp4").write_bytes(b"video")
    assert write.main(["plan",str(d)]) == 0
    render(d)
    assert handoff.export_wechat_spec(d,account="main").is_file()
    with pytest.raises(ValueError, match="原位媒体"):
        draft.publish_draft(d)


def test_recent_formal_history(tmp_path):
    rows = [dict(seq=n, status="published", date=f"2026-01-0{n}", title=str(n),
                 wechat_url=f"https://mp.weixin.qq.com/s/{n}") for n in range(1,9)]
    rows[7]["status"]="draft"
    rows[6]["wechat_url"]="https://mp.weixin.qq.com/spam"
    rows[5]["wechat_url"]=rows[4]["wechat_url"]
    picked = rec.select_recent(rec.articles_from_works(rows),exclude=rows[3]["wechat_url"])
    assert [row["title"] for row in picked] == ["6","3","2"]
    assert "mp.weixin.qq.com/s/5" in rec.generate_recommend_html(picked)[0]


def test_rejected_request_and_readback_recovery(tmp_path,monkeypatch):
    d = tmp_path
    article(d,components=False)
    original = render(d)
    monkeypatch.setattr(wx,"load_wechat_credentials",lambda required:("test","test"))
    def reject(**kwargs):
        raise wx.WechatError("拒绝建稿",step="draft/add",errcode=45002)
    monkeypatch.setattr(wx,"publish_draft",reject)
    with pytest.raises(wx.WechatError):
        draft.publish_draft(d)
    record=d/"过程记录/_release-attempt.json"
    fail=json.loads(record.read_text())
    assert fail["status"]=="failed" and fail["errcode"]==45002
    monkeypatch.setattr(wx,"publish_draft",lambda **kw:{"media_id":"mock"})
    def read(content):
        monkeypatch.setattr(wx,"get_draft",lambda **kw:{"news_item":[{"title":"海边的村庄","content":content}]})
    read("首段。")
    with pytest.raises(RuntimeError,match="正文"):
        draft.publish_draft(d)
    assert json.loads(record.read_text())["readback"]=="pending"
    read(draft._extract_body(original))
    result=draft.publish_draft(d)
    assert "error" not in json.loads(record.read_text())
    assert result["reused_attempt"] and result["content_sha256"]==fail["content_sha256"]
    assert (d/"定稿.html").read_text()==original
    assert '"failed"' in (record.parent/"_release-history.jsonl").read_text()


def test_author_direction_is_local_and_overridable(tmp_path,monkeypatch):
    import image_tools
    directions = {"cover":"清晨", "poster":"进屋"}
    monkeypatch.setattr(ap.pc,"visual_config",lambda:{"directions":directions,"brief":"内部备注"})
    monkeypatch.setattr(image_tools,"find_sansheng_image_sb",lambda:Path("test.py"))
    article(tmp_path,visual={"directions":{"poster":"出门"}})
    jobs = tmp_path/"jobs.json"
    jobs.write_text(json.dumps([{"id":"cover","prompt":"甲"},{"id":"scene","role":"poster","prompt":"乙"},
                                {"id":"other","role":"cover","prompt":"丙","use_direction":False}]))
    visual=ap.visual_plan(checks._load_meta(tmp_path))
    result=image_tools.dispatch_image_plan(jobs,article_dir=tmp_path,directions=visual["directions"],dry_run=True)
    assert [j["prompt"] for j in result["jobs"]] == ["甲\n清晨","乙\n出门","丙"]
    assert not ap.visual_plan({"visual":False})
    assert not ap.visual_plan({"components":False})


def test_source_mismatch_on_reassembled_html(tmp_path):
    d = tmp_path
    info = article(d, "第一段\n\n【发布媒体:clip】\n\n收尾", components={"card":False})
    (d/"素材/clip.mp4").write_bytes(b"video")
    plan = ap.build(d,info)
    with pytest.raises(ValueError, match="正文"):
        ap.audit("第一段收尾【发布媒体:clip】", plan,(d/"定稿.md").read_text())
    with pytest.raises(ValueError, match="正文"):
        ap.audit("第一段【发布媒体:clip】", plan,(d/"定稿.md").read_text())
    with pytest.raises(ValueError, match="正文"):
        ap.build(d,info,"# 只有标题")


def test_repeat_inline_audio_without_video(tmp_path):
    d = tmp_path
    info = article(d, "开头\n\n【发布媒体:theme】\n\n中段\n\n【发布媒体:podcast】\n\n末尾")
    for name in ["theme.mp3", "音乐封面.jpg", "podcast.mp3", "播客封面.jpg"]:
        (d/"素材"/name).write_bytes(name.encode())
    first = render(d)
    for _ in range(2):
        assert write.main(["handoff", str(d), "--wechat-account", "main"]) == 0
        assert render(d) == first
        plan = ap.build(d, info)
        assert not plan["missing"]
        assert [item["path"] for item in plan["media"]] == ["素材/theme.mp3", "素材/podcast.mp3"]
        assert [item["cover"] for item in plan["media"]] == ["素材/音乐封面.jpg", "素材/播客封面.jpg"]
    (d/"theme.mp3").write_bytes(b"different")
    assert ap.build(d, info)["missing"]
