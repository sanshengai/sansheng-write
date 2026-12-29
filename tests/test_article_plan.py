"""只用合成素材检查定位、例外与交接，不把测试文件当成可播放的节目。"""
from pathlib import Path
import json
import re
import sys

import pytest
from PIL import Image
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
    Image.new("RGB", (280, 120)).save(folder/"cover.png")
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
    for name in ("a.mp4", "b.mp4", "mv.mp4", "song.mp3"):
        (d/"素材"/name).write_bytes(name.encode())
    for name in ("recover.jpg", "end.png", "song.png"):
        Image.new("RGB", (240, 180)).save(d/"素材"/name)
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
    assert write.main(["handoff", str(d)]) == 2  # 全关不能绕过作者约定
    monkeypatch.setattr(ap.pc, "brand", lambda: {})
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


def test_native_replaces_legacy_shell_and_keeps_mv(tmp_path):
    import audio_cards
    d = tmp_path
    info = article(d, "开头。\n\n【发布媒体:mv】\n\n结尾。", layout={"theme_card":"native"},
                   lead={"line1": "早安"}, media={"theme":{"path":"素材/song.mp3","title":"潮声"}})
    audio_cards.upsert_card(d/"定稿.md","theme","旧歌名")
    for filename in ["song.mp3","mv.mp4"]:
        (d/"素材"/filename).write_bytes(b"sample")
    first = render(d)
    assert first == render(d) and first.index("早安") < first.index("【发布媒体:theme】") < first.index("开头。")
    assert draft.publish_draft(d, dry_run=True)["route"] == "handoff"
    with pytest.raises(ValueError, match="原位媒体"):
        draft.publish_draft(d)
    path = handoff.export_wechat_spec(d, account="test")
    data = json.loads(path.read_text())
    assert data["producer_version"] and [s["id"] for s in data["media_slots"]] == ["theme", "mv"]
    assert data["media_slots"][0]["presentation"] == "native"
    body = (path.parent/"article.html").read_text()
    assert body.count("【发布媒体:theme】") == 1
    preview = (d/"preview.html").read_text()
    assert preview.count("<audio ") == preview.count("<video ") == 1
    for output in [first, preview, body]:
        assert "阅读配乐" not in output and "旧歌名" not in output
    with pytest.raises(ValueError, match="配乐框"):
        ap.audit(body + audio_cards.render_card("theme","旧歌名"),ap.build(d,info),(d/"定稿.md").read_text())
    article(d, layout={"theme_card":"native"}, music_enabled=False)
    assert "【发布媒体:" not in render(d)
    assert not json.loads(handoff.export_wechat_spec(d,account="test").read_text())["media_slots"]


def test_old_spec_and_framed_card(tmp_path):
    article(tmp_path, layout={"theme_card":"framed"}, media={"theme":"素材/song.mp3"})
    (tmp_path/"素材/song.mp3").write_bytes(b"sample")
    assert render(tmp_path).count("阅读配乐") == 1
    path = handoff.export_wechat_spec(tmp_path, account="test")
    old = json.loads(path.read_text())
    del old["layout"], old["producer_version"], old["media_slots"][0]["presentation"]
    path.write_text(json.dumps(old))
    assert handoff.export_wechat_spec(tmp_path, account="test",verify=True) == path
    old["assets"][0]["sha256"] = ""
    path.write_text(json.dumps(old))
    with pytest.raises(ValueError,match="素材"):
        handoff.export_wechat_spec(tmp_path, account="test",verify=True)


def test_selected_text_in_body(tmp_path):
    d = tmp_path
    text = ('## 航行\n\n从**岸边**出发。\n\n### 望海\n\n<mark>起风了。</mark>\n\n'
            '我看见<mark class="2">山影</mark>。\n\n***归途***\n\n`**示例**`')
    info = article(d, text, layout={"review_emphasis": True}, part_subtitles=["向海上看"])
    plan = ap.build(d, info)
    assert [p["text"] for p in plan["emphasis"]] == ["岸边","起风了。","山影","归途"]
    assert not ap.build(d,info,"## **航行**\n\n示例\n\n`**海**`")["emphasis"]
    assert any("重点" in s for s in ap.build(d,info,"## 航行\n\n海上。")["review"])
    body = draft._extract_body(render(d))
    ap.audit(body,plan,text)
    assert json.loads(handoff.export_wechat_spec(d, account="test").read_text())["layout"]["emphasis"] == plan["emphasis"]
    for old, new, error in [('向海上看','', '副题'),('TIMELINE_H3_STYLE','', '分项'),
                            ('起风了。', '</span>起风了。<span>', '重点')]:
        with pytest.raises(ValueError,match=error):
            ap.audit(body.replace(old,new),plan,text)


def test_devices_pixels_white_corners_and_protection(tmp_path):
    import device_groups
    from PIL import Image
    d = tmp_path
    groups = {"素材/a.png":["red.png","blue.png"], "素材/b.png":["red.png","blue.png","red.png"]}
    info = article(d,"![甲](素材/a.png)\n\n![乙](素材/b.png)",layout={"device_groups":groups})
    for color in ("red","blue"):
        Image.new("RGB",(48,96),color).save(d/(color+".png"))
    assert write.main(["images",str(d),"--devices","--dry-run"]) == 0 and not (d/"素材/a.png").exists()
    assert write.main(["images",str(d),"--devices"]) == 0
    plan = ap.build(d,info)
    assert not plan["missing"]
    for item in plan["images"]:
        assert item["white_margin"] and item["transparent_corners"]
        with Image.open(d/item["path"]) as im:
            for ref,(x,y,w,h) in zip(groups[item["path"]],item["screens"],strict=True):
                raw = Image.open(d/ref).convert("RGBA")
                assert im.getpixel((x, y)) != raw.getpixel((0, 0))
                assert im.crop((x,y+5,x+w,y+h-5)).tobytes() == raw.crop((0,5,w,h-5)).tobytes()
            for color in ("white","black"):
                flat = Image.new("RGB",im.size,color)
                flat.paste(im,mask=im.getchannel("A"))
                assert flat.getpixel((0,0)) == Image.new('RGB',(1,1),color).getpixel((0,0))
                assert flat.getpixel((im.width//2,0)) == (255,255,255)
                assert flat.getpixel((im.width//2,3)) == (255,255,255)
    body = draft._extract_body(render(d))
    assert "#cad0d6" not in body
    assert body.count("background:transparent;border:0;box-shadow:none") == 2
    ap.audit(body,plan,(d/"定稿.md").read_text())
    with pytest.raises(ValueError,match="外框"):
        ap.audit(body.replace("border-radius:",""),plan,(d/"定稿.md").read_text())
    Image.new("RGB",(48,96),"green").save(d/"blue.png")
    assert ap.build(d,info)["missing"]
    with pytest.raises(ValueError,match="已有不同内容"):
        device_groups.compose(d,groups)
    with pytest.raises(ValueError,match="指定"):
        device_groups.compose(d,{})
    with pytest.raises(ValueError,match="越出"):
        device_groups.compose(d,{"../escape.png":["red.png","blue.png"]})
    for value in ({"device_groups":{"x":[],"y":["one"]}},{"device_groups":{"":["a","b"]}},
                  {"theme_card":""},{"device_alt_prefixes":[""]}):
        with pytest.raises(ValueError):
            ap.build(d,{**info,"layout":value})


def test_display_aspects_per_slot_and_readback(tmp_path,monkeypatch):
    import copy
    import media_display as md
    from PIL import Image
    assert md.describe(dict(width=720,height=576,sample_aspect_ratio="64:45",
                            side_data_list=[{"rotation":-90}]))["ratio"] == "9:16"
    assert md.describe(dict(width=720,height=576,display_aspect_ratio="4:3"))["ratio"] == "4:3"
    for bad in ("","0:0","9:0","wrong"):
        with pytest.raises(ValueError):
            md.ratio(bad)
    monkeypatch.setattr(md.shutil,"which",lambda _:None)
    d = tmp_path
    assert md.probe(d/"unknown")["ratio"] is None
    media = {"v":{"path":"素材/v.mp4","display_ratio":"9:16","cover":"素材/v.jpg"},
             "mv":{"path":"素材/mv.mp4","display_ratio":"16:9"}}
    article(d,"开头。\n\n【发布媒体:v】\n\n中间。\n\n【发布媒体:mv】\n\n结尾。",media=media)
    for path in ("v.mp4","mv.mp4"):
        (d/"素材"/path).write_bytes(b"sample")
    Image.new("RGB",(90,160),"blue").save(d/"素材/v.jpg")
    render(d)
    preview = (d/"preview.html").read_text()
    assert "aspect-ratio:9/16" in preview and "aspect-ratio:16/9" in preview
    path = handoff.export_wechat_spec(d,account="test")
    spec = json.loads(path.read_text())
    assert spec["media_slots"][0]["display"]["source_poster"] == [90,160]
    def sample(size):
        return dict(frame=size,poster=size,picture=size,playing=True,identity_match=True,poster_match=True,
                    full_picture=True,no_added_bars=True)
    def view(surface):
        return [dict(surface=surface,videos={"v":sample([320,569]),"mv":sample([320,180])})]
    digest = ap.sha256(path)
    record = dict(spec_sha256=digest,reopened=True,editor=view("desktop"),reader=view("mobile"))
    record_path = d/"readback.json"
    record_path.write_text(json.dumps(record))
    assert write.main(["verify",str(d),"--wechat-account","test","--readback",str(record_path)]) == 0
    for bad in ({}, None, {**record,"editor":[]},{**record,"reader":[]},{**record,"spec_sha256":"old"},
                {**record,"reopened":False},{**record,"reader":[{}]}):
        with pytest.raises(ValueError):
            md.check_readback(spec,digest,bad)
    for field,bad in (("frame",[320,240]),("picture",[320,180]),("poster",[]),("picture",None),
                      ("poster_match",False),("no_added_bars",False),("identity_match",False)):
        wrong = copy.deepcopy(record)
        wrong["reader"][0]["videos"]["v"][field]=bad
        with pytest.raises(ValueError,match=field):
            md.check_readback(spec,digest,wrong)


def test_song_readback():
    from media_display import check_readback
    spec = {"media_slots":[{"id":"theme","presentation":"native"}]}
    view = dict(surface="example",theme=dict(native_cards=1,empty_frames=0,identity_match=True,presentation="native"))
    record = dict(spec_sha256="digest",reopened=True,editor=[view],reader=[view])
    check_readback(spec,"digest",record)
    for key, value in [("empty_frames",1),("native_cards",0),("native_cards",2),("presentation","framed")]:
        with pytest.raises(ValueError,match="主题曲"):
            check_readback(spec,"digest",{**record,"reader":[{**view,"theme":{**view["theme"],key:value}}]})


def test_large_group_stays_transparent_in_handoff(tmp_path):
    import random
    from PIL import Image
    d = tmp_path
    groups = {"素材/grid.png":["a.png","b.png"]}
    article(d,"![并排](素材/grid.png)",layout={"device_groups":groups})
    data = random.Random(42).randbytes(500 * 600 * 3)
    for name in ("a.png","b.png"):
        Image.frombytes("RGB",(500,600),data).save(d/name)
    assert write.main(["images",str(d),"--devices"]) == 0
    src = d/"素材/grid.png"
    assert src.stat().st_size > wx.BODY_IMAGE_MAX_BYTES
    render(d)
    path = handoff.export_wechat_spec(d,account="test")
    copy, = (path.parent/"images").glob("group-*.png")
    assert copy.stat().st_size <= wx.BODY_IMAGE_MAX_BYTES
    with Image.open(copy) as im:
        assert im.mode == "RGBA" and im.getpixel((0,0))[3] == 0
    assert copy.name in (path.parent/"article.html").read_text()
    copy.write_bytes(b"")
    with pytest.raises(ValueError,match="副本"):
        handoff.export_wechat_spec(d,account="test",verify=True)


def test_legacy_alt_and_optional_emphasis(tmp_path):
    from PIL import Image
    d = tmp_path
    info = article(d,"![屏幕拼图甲](素材/photo.jpg)\n\n![海边](素材/beach.jpg)",
                   layout={"device_alt_prefixes":["屏幕拼图"]})
    for name in ("photo.jpg","beach.jpg"):
        Image.new("RGB",(300,250),"ivory").save(d/"素材"/name)
    plan = ap.build(d,info)
    assert plan["images"][0]["white_margin"] is False
    assert "role" not in plan["images"][1]
    assert any("纯白" in r for r in plan["review"])
    assert not any("重点" in r for r in ap.build(d,{**info,"layout":False})["review"])
