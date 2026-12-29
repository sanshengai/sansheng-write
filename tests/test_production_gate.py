"""合成稿与离线回执。预览、交付、历史读回各走自己的入口。"""
from pathlib import Path
import json
from datetime import datetime, timedelta, timezone
import copy
import sys

from PIL import Image
import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import article_plan as ap
import checks
import draft_publish as draft
import handoff
import image_tools
import production_gate as gate
import profile_config as pc
import write


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    pc._reset_cache_for_tests()
    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.setenv(pc.ENV_PROFILE, str(profile))
    monkeypatch.setattr(draft.wx, "load_wechat_credentials", lambda **kw: pytest.fail("不应请求凭证"))
    yield
    pc._reset_cache_for_tests()


def configure(d, *keys, modes=None, **options):
    cfg = {"defaults": {**dict.fromkeys(keys, "prefer"), **options}, "modes": modes or {}}
    brand = {"production": cfg, "identity": {"platform": "wechat", "biz_id": "demo", "nickname": "示例"}}
    (d/"profile/brand.yaml").write_text(yaml.safe_dump(brand, allow_unicode=True), encoding="utf-8")
    pc._reset_cache_for_tests()


def article(d, text="## 风向\n\n潮水落了。", **changes):
    (d/"素材").mkdir(exist_ok=True)
    if not (d/"素材/cover.png").exists():
        Image.new("RGB", (280, 120)).save(d/"素材/cover.png")
    (d/"定稿.md").write_text(text, encoding="utf-8")
    meta = {"title": "沙滩", "mode": "share", **changes}
    (d/"article-meta.yaml").write_text(yaml.safe_dump(meta, allow_unicode=True), encoding="utf-8")
    return meta


def waiver():
    return {"by": "author", "date": "2026-01-02", "quote": "这次就用我自己拍的海岸吧",
            "reason": "本篇采用作者拍摄的现场照片"}


def test_returned_article_all_routes(tmp_path, capfd):
    d = tmp_path
    configure(d, "cover", "lead", "hero", "subtitles", "theme", "song_cover", "tail", podcast="auto")
    meta = article(d, components={"theme": False, "song_cover": False, "podcast": False})
    keys = {"theme", "song_cover", "cover", "lead", "subtitles", "hero", "tail"}
    assert set(ap.build(d, meta)["gaps"]) == keys
    for args in (["plan"], ["plan", "--reading"], ["check", "--json"]):
        assert write.main([*args, str(d)]) == 2
        data = json.loads(capfd.readouterr().out)
        items = data.get("errors", data.get("missing"))
        assert len(items) == len(keys) and all(any(f"（{k}）" in x for x in items) for k in keys)
    assert write.main(["check", str(d)]) == 2
    report = capfd.readouterr().out
    assert "离约定还差 7 项" in report and "检查通过" not in report
    assert write.main(["render", str(d)]) == 0
    report = capfd.readouterr().out
    assert "离约定还差 7 项" in report.split("本地排版检查通过")[-1]
    preview = (d/"preview.html").read_text(encoding="utf-8")
    assert "离约定还差 7 项" in preview.split("</main>")[-1]
    assert "离约定还差" not in (d/"定稿.html").read_text(encoding="utf-8")
    for args in (["handoff"], ["handoff", "--skip-check"], ["handoff", "--wechat-account", "demo"],
                 ["draft", "--dry-run"], ["draft"]):
        assert write.main([*args, str(d)]) == 2
        error = capfd.readouterr().err
        assert all(f"（{key}）" in error for key in keys)
    with pytest.raises(ValueError, match="歌封"):
        handoff.export_wechat_spec(d, account="demo")
    assert not (d/"publish-manifest.json").exists() and not (d/"cover.png").exists()
    assert not (d/"过程记录/_release-attempt.json").exists()


def test_complete_article_and_independent_options(tmp_path):
    d = tmp_path
    configure(d, *set(gate.LABELS)-{"video", "mv", "podcast"}, podcast="auto")
    meta = article(d, "## 落日\n\n正文。\n\n![海面](素材/sea.png)\n\n收尾。\n\n![入口](素材/end.png)",
                   lead={"line1": "落日", "line2": "涨潮", "subtitle": "海边见闻", "image": "素材/hero.png"},
                   part_subtitles=["潮汐"], waivers={"cover": waiver()},
                   local_theme={"audio": "素材/theme.mp3", "cover": "素材/song.jpg", "title": "晚风"},
                   local_recommend=[{"title": "远航", "url": "https://example.org/sea"}])
    for name in ("hero.png", "sea.png", "song.jpg", "end.png"):
        Image.new("RGB", (100, 100)).save(d/"素材"/name)
    (d/"素材/theme.mp3").write_bytes(b"ID3fixture")
    plan = ap.build(d, meta)
    assert not gate.issues(plan) and plan["waived"] == ["cover"]
    for args in (["render"], ["check"], ["draft", "--dry-run"], ["handoff", "--wechat-account", "demo"],
                 ["verify", "--wechat-account", "demo"]):
        assert write.main([*args, str(d)]) == 0
    for key in plan["preferred"]:
        if key != "cover":
            changed = ap.build(d, {**meta, "components": {key: False}})
            assert key in changed["gaps"]
    assert "captions" in ap.build(d, meta, "一。\n\n![](素材/sea.png)")["gaps"]
    assert "tail" in ap.build(d, meta, "![入口](素材/end.png)\n\n[正文链接](https://example.org)")["gaps"]


@pytest.mark.parametrize("bad", [
    None, False, "已确认", {}, {"reason": "作者拍摄的照片"}, {"by": "author", "date": "2026-01-03"},
    {"date": "2026-01-03", "reason": "作者指定首发照片"}, {"by": "author", "reason": "作者指定首发照片"},
    {k: v for k, v in waiver().items() if k != "quote"},
    {**waiver(), "quote": "一 二\t三四五 "}, {**waiver(), "reason": "一二\n三 四五"},
    {**waiver(), "quote": " "}, {**waiver(), "reason": "作者决定本篇不需要主题曲了"},
    {**waiver(), "date": "2099-12-31"}, {**waiver(), "by": "editor"}, {**waiver(), "date": "2026-02-30"},
    {**waiver(), "reason": "作者决定本篇不需要主题曲。"},
    {**waiver(), "reason": "  "}, {**waiver(), "reason": "本篇不需要。"},
])
def test_incomplete_waiver_never_opens_gate(tmp_path, bad):
    d = tmp_path
    configure(d, "theme", "song_cover")
    meta = article(d, music_enabled=False, waivers={"theme": bad, "song_cover": waiver()})
    plan = ap.build(d, meta)
    assert set(plan["gaps"]) == {"theme"}
    with pytest.raises(ValueError, match="waivers"):
        ap.require_ready(plan)


def test_effective_preference_and_explicit_waiver(tmp_path):
    d = tmp_path
    configure(d, "theme", "podcast", modes={"share": {"podcast": "auto"}, "news": {"theme": "auto"}})
    meta = article(d, music_enabled=False, podcast_enabled=False)
    for components in (False, {"theme": False}, {"theme": "auto"}, {}):
        assert set(ap.build(d, {**meta, "components": components})["gaps"]) == {"theme"}
    assert set(ap.build(d, {**meta, "mode": "news"})["gaps"]) == {"podcast"}
    assert not gate.issues(ap.build(d, {**meta, "waivers": {"theme": waiver()}}))
    explicit = ap.build(d, {**meta, "media": {"clip": "absent.mp4"}, "waivers": {"theme": waiver()}})
    with pytest.raises(ValueError, match="clip"):
        ap.require_ready(explicit)


def test_partial_lead_subtitles_and_no_chapters(tmp_path):
    d = tmp_path
    configure(d, "lead", "subtitles")
    meta = article(d, lead={"line1": "岸", "line2": " ", "subtitle": ""}, part_subtitles=["  "])
    plan = ap.build(d, meta)
    assert "line2" in plan["gaps"]["lead"] and "subtitle" in plan["gaps"]["lead"]
    assert "subtitles" in plan["gaps"]
    for subs in (["缺一个"], ["a", None], "ab", ["a", "b", "c"]):
        assert "subtitles" in ap.build(d, {**meta, "part_subtitles": subs}, "## 一\n\n海。\n\n## 二")["gaps"]
    meta = article(d, "## 一\n\n海。\n\n## 二", part_subtitles=["只有一个"])
    assert write.main(["render", str(d), "--no-preview"]) == 0
    assert write.main(["handoff", str(d)]) == 2
    assert not gate.issues(ap.build(d, dict(lead_line1="一", lead_line2="二", lead_subtitle="三"),
                                    "一篇没有章节的短文。\n\n```\n## 示例\n```"))


def test_browser_notice_is_escaped_and_advisory(tmp_path, capfd):
    import device_groups
    d = tmp_path
    configure(d, "images")
    paths = ["素材/a.png", "素材/b.png"]
    layout = {"device_groups": {"素材/group.png": paths}, "device_sources": {paths[0]: {"kind": "browser"}}}
    article(d, "开头。\n\n![手机截图](素材/group.png)", layout=layout)
    for ref in paths:
        Image.new("RGB", (90, 180)).save(d/ref)
    device_groups.compose(d, layout["device_groups"], config=layout)
    assert write.main(["render", str(d)]) == 0
    assert "浏览器截图" in capfd.readouterr().out and "browser" in (d/"preview.html").read_text(encoding="utf-8")
    assert write.main(["handoff", str(d)]) == 0
    assert "browser" in capfd.readouterr().err


def test_cover_receipt_and_replacement(tmp_path, monkeypatch):
    d = tmp_path
    configure(d, "cover")
    meta = article(d)
    cover = d/"素材/cover.png"
    jobs = d/"jobs.json"
    jobs.write_text(json.dumps([{"id": "banner", "prompt": "morning", "out": "素材/cover.png"}]))
    monkeypatch.setattr(image_tools, "find_sansheng_image_sb", lambda: d/"sb.py")
    row = {"id": "banner", "ok": True, "out": str(cover), "provider": "demo", "model": "demo"}
    from subprocess import CompletedProcess
    def dispatch(item, **kwargs):
        response = json.dumps({"ok": True, "items": [item]})
        monkeypatch.setattr(image_tools.subprocess, "run", lambda *a, **kw: CompletedProcess(a, 0, response))
        image_tools.dispatch_image_plan(jobs, article_dir=d, **kwargs)
    dispatch(row, dry_run=True)
    dispatch({**row, "ok": False})
    dispatch({**row, "out": str(d/"another.png")})
    assert "cover" in ap.build(d, meta)["gaps"]
    dispatch(row)
    assert not gate.issues(ap.build(d, meta))
    renamed = d/"renamed-raw.json"
    renamed.write_bytes((d/gate.COVER_RECORD).read_bytes())
    assert not gate.issues(ap.build(d, {**meta, "cover_record":renamed.name}))
    cover.write_bytes(b"changed")
    assert "cover" in ap.build(d, meta)["gaps"]
    (d/gate.COVER_RECORD).write_text("{")
    assert "cover" in ap.build(d, meta)["gaps"]
    assert "cover" in ap.build(d, {**meta, "cover_record": "../outside"})["gaps"]


def test_native_batch_deliverable(tmp_path):
    d = tmp_path
    configure(d, "cover")
    meta = article(d, cover_record="renamed-batch.json")
    row = dict(id="c", image="main.png", status="passed", ready=True,
               prompt_sha256="a"*64, image_sha256=ap.sha256(d/"素材/cover.png"))
    for update in ({"ready": False}, {"status": "failed"}, {"image_sha256": "b"*64}, {"prompt_sha256": ""}, {}):
        (d/"renamed-batch.json").write_text(json.dumps({"items": [{**row, **update}]}))
        assert ("cover" in ap.build(d, meta)["gaps"]) == bool(update)


def test_empty_and_legacy(tmp_path, monkeypatch):
    d = tmp_path
    configure(d, "theme")
    for text in ("", "  \n", "# 只有标题\n\n<!-- 一段注释 -->"):
        article(d, text)
        for args in (["plan"], ["check"], ["render"], ["handoff"], ["draft", "--dry-run"]):
            assert write.main([*args, str(d)]) == 2
    meta = article(d, lead_line1="单行旧稿", music_enabled=False, components={"lead": "prefer"})
    configure(d, theme="auto")
    for example in (False, True):
        if example:
            monkeypatch.delenv(pc.ENV_PROFILE)
            monkeypatch.setattr(pc, "_load_dotenv", lambda: {})  # 隔离维护者的 .env
            pc._reset_cache_for_tests()
            monkeypatch.setenv(pc.ENV_PROFILE, str(pc.profile_dir()))  # 子进程也用无配置时的默认值
        assert "gaps" not in ap.build(d, meta)
        for args in (["plan"], ["render"], ["check"], ["handoff"], ["draft", "--dry-run"]):
            assert write.main([*args, str(d)]) == 0


def test_readback_only_exact_digest_is_exempt(tmp_path, monkeypatch, capfd):
    d = tmp_path
    article(d, music_enabled=False)
    configure(d, theme="auto")
    assert write.main(["render", str(d)]) == 0
    spec = handoff.export_wechat_spec(d, account="demo")
    dry = draft.publish_draft(d, dry_run=True)
    configure(d, "theme")
    with pytest.raises(ValueError, match="主题曲"):
        handoff.export_wechat_spec(d, account="demo", verify=True)
    stash = d/"过程记录/_release-attempt.json"
    for data in ({}, {"media_id": "old", "content_sha256": "changed"}, {"status": "failed"}):
        stash.write_text(json.dumps(data))
        with pytest.raises(ValueError, match="主题曲"):
            draft.publish_draft(d)
    attempt = {"media_id": "old", "content_sha256": dry["content_sha256"], "digest_version": 2}
    for bad in ({"media_id": " "}, {"status": "failed"}, {"status": "submitting"}):
        stash.write_text(json.dumps({**attempt, **bad}))
        with pytest.raises(ValueError, match="主题曲"):
            draft.publish_draft(d, dry_run=True)
    stash.write_text(json.dumps({**attempt, "status": "created"}))
    body = draft._extract_body((d/"定稿.html").read_text(encoding="utf-8"))
    monkeypatch.setattr(draft.wx, "load_wechat_credentials", lambda **kw: ("demo", "secret"))
    monkeypatch.setattr(draft.wx, "publish_draft", lambda **kw: pytest.fail("禁止重新建稿"))
    monkeypatch.setattr(draft.wx, "get_draft", lambda **kw: {"news_item": [{"title": "沙滩", "content": body}]})
    assert draft.publish_draft(d)["reused_attempt"]
    warning = capfd.readouterr().err
    assert "仅复核已入草稿箱" in warning and "（theme）" in warning
    Image.new("RGB", (280, 120), "red").save(d/"素材/cover.png")
    with pytest.raises(ValueError, match="主题曲"):
        draft.publish_draft(d)

def test_stale_html_does_not_hide_other_gaps(tmp_path, capfd):
    d = tmp_path
    configure(d, "subtitles", "theme")
    article(d, part_subtitles=["海"])
    assert write.main(["render", str(d)]) == 0
    article(d, part_subtitles=["海","山"], music_enabled=False)
    for args in (["handoff"], ["draft", "--dry-run"]):
        capfd.readouterr()
        assert write.main([*args, str(d)]) == 2
        output = capfd.readouterr()
        msg = output.err + output.out
        assert "重新运行" in msg and "（subtitles）" in msg and "（theme）" in msg


def test_old_review_after_profile_and_version_change(tmp_path, monkeypatch):
    d = tmp_path
    configure(d, podcast="auto")
    article(d)
    assert write.main(["render", str(d)]) == 0
    path = handoff.export_wechat_spec(d, account="demo")
    old = json.loads(path.read_text())
    old["producer_version"] = "5.4.0"
    old["layout"]["review"].append("播客待选或制作")
    path.write_text(json.dumps(old))
    monkeypatch.setattr(handoff, "producer_version", lambda: "6.0.0")
    assert handoff.export_wechat_spec(d, account="demo", verify=True) == path
    old["layout"]["review"].append("任意改写")
    path.write_text(json.dumps(old))
    with pytest.raises(ValueError, match="交接单与源稿"):
        handoff.export_wechat_spec(d, account="demo", verify=True)


@pytest.mark.parametrize("mode", ["tutorial", "news"])
def test_song_cover_requires_a_theme(tmp_path, mode):
    d = tmp_path
    configure(d, "theme", "song_cover", modes={mode: {"theme": "auto"}})
    meta = article(d, mode=mode)
    assert not gate.issues(ap.build(d, meta))
    for cmd in (["plan"], ["check"], ["render"], ["handoff"], ["draft", "--dry-run"]):
        assert write.main([*cmd, str(d)]) == 0
    assert set(ap.build(d, {**meta, "mode": "share"})["gaps"]) == {"theme", "song_cover"}
    assert not gate.issues(ap.build(d, {**meta, "mode":"share", "waivers":{"theme":waiver()}}))
    (d/"素材/song.mp3").write_bytes(b"audio")
    meta["local_theme"] = {"audio":"素材/song.mp3"}
    assert "song_cover" in ap.build(d, meta)["gaps"]
    configure(d, "theme", "song_cover", modes={mode: {"theme":"auto", "song_cover":"auto"}})
    assert not gate.issues(ap.build(d, meta))


def test_make_receipt_and_host_report(tmp_path):
    d = tmp_path
    configure(d, "cover")
    meta = article(d, cover_record="renamed.json")
    row = dict(id="c", status="pending_visual_review", final="wide.png",
               final_sha256=ap.sha256(d/"素材/cover.png"), accepted=False, visual_review="not_run",
               generation=dict(provider="demo", model="demo", raw_sha256="a"*64),
               pixel_check=dict(passed=True, size=[280,120], problems=[]))

    def passes(receipt):
        (d/"renamed.json").write_text(json.dumps(receipt))
        return not gate.issues(ap.build(d, meta))

    assert passes(row)
    host = {**row, "generation": {**row["generation"], "provider":"codex_builtin", "model":None}}
    report = dict(status="pending_visual_review", items=[host], source_unchanged=True, failed=0)
    assert passes(report)
    for bad in ({"status":"failed"}, {"source_unchanged":False}, {"failed":1}):
        assert not passes({**report, **bad})
    for bad in ({"status":"pixel_failed"}, {"pixel_check":{"passed":False}}, {"final_sha256":"0"*64},
                {"pixel_check":None}, {"generation":{}}, {"generation":{**row["generation"], "model":None}}):
        assert not passes({**row, **bad})
    (d/"renamed.json").unlink()
    msg = ap.build(d, meta)["gaps"]["cover"]
    assert "cover_record" in msg and "waivers.cover" in msg and gate.COVER_RECORD in msg


def test_derived_cover_chain(tmp_path):
    d = tmp_path
    configure(d, "cover")
    meta = article(d, cover_record="trace.json")
    log = dict(provider="demo", model="demo", style="example", out="previous/raw.png")
    (d/"source.log").write_text(json.dumps(log))
    for name, color in (("raw.png","blue"), ("sized.png","white"), ("logo.png","green")):
        Image.new("RGB", (200,100), color).save(d/name)
    cover = "素材/cover.png"
    files = {name:ap.sha256(d/name) for name in ("source.log","raw.png","sized.png","logo.png",cover)}
    data = dict(source="sansheng-image", derived=True, receipt="source.log", files=files, steps=[
        dict(op="resize", input="raw.png", output="sized.png"),
        dict(op="brand", input="sized.png", logo="logo.png", output=cover)])

    def valid(item):
        (d/"trace.json").write_text(json.dumps(item))
        return not gate.issues(ap.build(d, meta))

    assert valid(data)
    for idx, key, value in ((1,"input","raw.png"), (1,"output","logo.png"), (0,"input","logo.png"),
                            (0,"op","other"), (1,"logo","missing.png")):
        bad = copy.deepcopy(data)
        bad["steps"][idx][key] = value
        assert not valid(bad)
    for ref in files:
        assert not valid({**data, "files":{**files, ref:"0"*64}})
    for change in ({"steps":[]}, {"derived":False}, {"receipt":"../log"}, {"sha256":"0"*64}):
        assert not valid({**data, **change})
    (d/"raw.png").unlink()
    assert not valid(data)


def test_empty_yaml_and_beijing_waiver_date(tmp_path, monkeypatch):
    d = tmp_path
    configure(d, "lead", "subtitles")
    meta = article(d, "无章小记。", lead={"line1":"一","line2":"二","subtitle":"三"},
                   waivers=None, part_subtitles=None)
    assert not gate.issues(ap.build(d, meta))
    assert "subtitles" in ap.build(d, meta, "## 一\n\n正文。")["gaps"]
    assert "lead" in ap.build(d, {**meta, "waivers":"ok"})["gaps"]

    class FixedTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 1, 2, 16, 5, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(gate, "datetime", FixedTime)
    today = FixedTime.now(timezone(timedelta(hours=8))).date()
    assert gate._approved({**waiver(), "date":today, "reason":"春天的海岸线", "quote":"用 海 岸 线 照 片"})
    assert not gate._approved({**waiver(), "date":(today+timedelta(days=1)).isoformat()})


def test_old_spec_requires_matching_reopened_evidence(tmp_path, capfd, monkeypatch):
    import readback
    d = tmp_path
    configure(d, theme="auto")
    monkeypatch.setattr(pc, "visual_config", lambda: {"directions":{"devices":"旧拼图说明"}})
    article(d, "船靠岸了。", music_enabled=False, components={"lead":False})
    assert write.main(["render", str(d)]) == 0
    spec = handoff.export_wechat_spec(d, account="demo")
    record = readback.template(json.loads(spec.read_text()), ap.sha256(spec))
    monkeypatch.setattr(pc, "visual_config", lambda: {"directions":{"devices":"新拼图说明"}})
    configure(d, "theme", "lead")
    args = ["verify", str(d), "--wechat-account", "demo"]
    for extra in ([], ["--readback-template"]):
        assert write.main([*args, *extra]) == 2
        err = capfd.readouterr().err
        assert "（theme）" in err and "（lead）" in err
    file = d/"readback.json"
    cmd = [*args, "--readback", str(file)]
    for bad in (record, {**record, "reopened":True, "spec_sha256":"other"}):
        file.write_text(json.dumps(bad))
        assert write.main(cmd) == 2
        assert "（theme）" in capfd.readouterr().err
    record["reopened"] = True
    for rows in record["views"].values():
        rows[0].update(environment="demo",blocks=[{"text":"船靠岸了。"}])
    file.write_text(json.dumps(record))
    assert write.main(cmd) == 0
    capture = capfd.readouterr()
    assert json.loads(capture.out)["status"] == "通过"
    assert "仅复核已入草稿箱" in capture.err and "（theme）" in capture.err
    (spec.parent/"article.html").write_text("改变已交接正文")
    assert write.main(cmd) == 2
    assert "交接正文" in capfd.readouterr().err


@pytest.mark.parametrize("role", ["cover","images","hero","tail"])
@pytest.mark.parametrize("bad", [b"", b"not an image"])
def test_bad_local_images_are_not_waivable(tmp_path, role, bad):
    d = tmp_path
    configure(d, role)
    refs = {"cover":"素材/cover.png","images":"素材/body.jpg","hero":"素材/hero.png","tail":"素材/tail.png"}
    meta = article(d, "正文。\n\n![图](素材/body.jpg)\n\n收尾。",
                   lead={"line1":"开头","image":refs["hero"]}, tail=refs["tail"], waivers={role:waiver()})
    for ref in refs.values():
        Image.new("RGB", (64,64), "red").save(d/ref)
    assert not gate.issues(ap.build(d, meta))
    (d/refs[role]).write_bytes(bad)
    plan = ap.build(d, meta)
    assert any(refs[role] in issue for issue in plan["missing"])
    with pytest.raises(ValueError):
        ap.require_ready(plan,readback=True)
    for cmd in (["plan"],["check"],["render"],["handoff","--skip-check"],["draft","--dry-run"]):
        assert write.main([*cmd, str(d)]) == 2
    configure(d, **{role:"auto"})
    assert write.main(["check", str(d)]) == 2


def test_tail_can_have_one_final_caption(tmp_path):
    d=tmp_path
    configure(d, "tail")
    meta=article(d)
    Image.new("RGB",(100,60)).save(d/"素材/end.png")
    src = "开头。\n\n![入口海报](素材/end.png)\n\n<section>长按扫码关注</section>"
    assert not gate.issues(ap.build(d,meta,src))
    for end in ("\n\n正文。", "\n\n[链接](https://example.org)", "\n其他正文"):
        assert "tail" in ap.build(d,meta,src+end)["gaps"]


def test_truncated_jpeg_with_readable_header(tmp_path):
    d = tmp_path
    configure(d, "cover")
    meta = article(d, cover="素材/partial.jpg", waivers={"cover":waiver()})
    path = d/meta["cover"]
    Image.new("RGB", (300, 150), "blue").save(path)
    path.write_bytes(path.read_bytes()[:-24])
    with Image.open(path) as header:
        assert header.size == (300,150)
    assert ap.build(d, meta)["missing"] == ["封面无法解码：素材/partial.jpg"]
