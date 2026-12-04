import hashlib
import json

import pytest

from scripts import audio_covers as covers
from scripts.article_paths import process_file


@pytest.fixture(autouse=True)
def _no_host_cover_command(monkeypatch):
    """本机 profile 可能配了 music.cover_command；测试默认一律不走外部封面命令，专项用例显式配置。"""
    monkeypatch.delenv(covers.ENV_MUSIC_COVER_COMMAND, raising=False)
    monkeypatch.setattr(covers, "music_cover_config", lambda: {})


def article(tmp_path, name="106-Jev入门与应用"):
    root = tmp_path / name
    root.mkdir()
    (root / "定稿.md").write_text(
        "# Jev 处理小判断\n\n邮件先进入工具，模型分类以后由程序接着处理。\n",
        encoding="utf-8",
    )
    process_file(root, "_music-manifest.json", for_write=True).write_text(
        json.dumps({"theme": {"title": "Jev 的选择题"}}), encoding="utf-8"
    )
    (root / covers.MUSIC_BRIEF).write_text(
        "## 歌名\n\n```text\nJev 的选择题\n```\n\n## 歌词\n\n```text\n三个托盘摆在面前\n只挑一个，别的留给人\n```\n",
        encoding="utf-8",
    )
    return root


def plan(root, **changes):
    data = {
        "schema_version": 3,
        "theme_cover": {
            "subject": "一封信悬在三个空托盘上方，正落向中间那个",
            "lyric_anchor": "三个托盘摆在面前",
            "article_anchor": "邮件先进入工具，模型分类以后由程序接着处理。",
            "palette": "ocean",
            "identity": {"anchor": "Jev", "route": "名字字面义", "reason": "歌名就是 Jev 的选择题，三个托盘即三个选项"},
        },
        "podcast_cover": {
            "subject": "一只信封正被放进三格分拣架中间那一格，那一格刻着 J",
            "article_anchor": "模型分类以后由程序接着处理。",
            "palette": "ember",
            "render": "flat",
            "identity": {"anchor": "Jev", "route": "标号", "reason": "标题首词是 Jev，J 字分拣格直接对上"},
            "glyph": "J",
        },
    }
    data.update(changes)
    process_file(root, covers.COVER_PLAN, for_write=True).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def renderer(monkeypatch):
    prompts = []
    monkeypatch.setenv("SANSHENG_WRITE_IMAGE_ROUTE", "baoyu")  # 这些用例验证旧路径的渲染桩
    monkeypatch.setattr(covers, "resolve_renderer_command", lambda: (["fake-renderer"], "test", []))
    monkeypatch.setattr(covers, "_load_policy", lambda _root: ([{}], []))

    def render(_root, **kw):
        prompts.append(kw["prompt_file"].read_text(encoding="utf-8"))
        kw["output"].write_bytes(b"test-render-output")
        return []

    monkeypatch.setattr(covers, "_render_one", render)
    # 盲配（cover_blind_match.run_blind_match）默认打桩成「跳过、不报错」：
    # 这里的既有用例只关心出图与规划校验，不关心盲配本身；盲配自己的行为
    # （pass/fail/degraded/skipped/接线）由 test_cover_blind_match.py 与
    # 本文件底部两条接线用例专门覆盖。
    monkeypatch.setattr(covers, "run_blind_match", lambda *a, **kw: {"status": "skipped", "errors": [], "warnings": []})
    return prompts


def test_icon_prompts_have_one_subject_palette_and_no_text(tmp_path, monkeypatch):
    root = article(tmp_path)
    plan(root)
    podcast = root / covers.PODCAST_MANIFEST
    podcast.parent.mkdir(parents=True)
    podcast.write_text("{}")
    prompts = renderer(monkeypatch)
    ready, errors = covers.ensure_audio_covers(root)
    assert not errors and len(ready) == 2
    assert len(prompts) == 2
    theme, podcast_prompt = prompts
    assert "Jev 的选择题" in theme and "三个托盘摆在面前" in theme and "正落向中间那个" in theme
    assert "deep navy" in theme and "aqua cyan" in theme and covers.RENDERS["editorial"] in theme
    assert "full-bleed" in theme and "phone lock screen" in theme
    assert "分拣架" in podcast_prompt and "warm amber" in podcast_prompt and covers.RENDERS["flat"] in podcast_prompt
    assert theme != podcast_prompt
    assert "Strictly no text" in theme and 'ONLY legible characters in the whole image are "J"' in podcast_prompt
    for prompt in prompts:
        assert "ONE subject only" in prompt and "64 pixels" in prompt and 'think of "Jev"' in prompt
        assert "Display title" not in prompt and "Render the supplied display title" not in prompt
        assert "a quiet desk at dawn" not in prompt


def test_meta_and_multiline_frontmatter_are_loaded(tmp_path):
    root = article(tmp_path)
    (root / "定稿.md").write_text("---\ntitle: 前置标题\ndescription: >-\n  分类以后\n  再执行\n---\n# 正文标题\n\n正文内容", encoding="utf-8")
    title, digest, body = covers._article_context(root)
    assert title == "前置标题" and digest == "分类以后 再执行"
    assert not body.startswith("---")
    (root / "article-meta.yaml").write_text("title: 已确认标题\ndigest: 已确认摘要\n", encoding="utf-8")
    assert covers._article_context(root)[:2] == ("已确认标题", "已确认摘要")


@pytest.mark.parametrize("failure", [
    "missing_plan", "empty_plan", "old_schema", "empty_body", "wrong_anchor", "short_anchor",
    "empty_subject", "long_subject", "list_subject", "text_subject", "generic_prop",
    "missing_lyric", "lyric_not_in_brief", "bad_palette", "same_palette", "same_subject",
    "bad_render", "legacy_scene_field", "old_schema_2", "missing_identity", "anchor_not_in_title",
    "podcast_anchor_only_in_song", "bad_route", "short_reason", "metaphor_prop", "long_glyph",
    "glyph_not_in_title",
])
def test_invalid_plan_never_calls_renderer(tmp_path, monkeypatch, failure):
    root = article(tmp_path)
    data = plan(root)
    path = process_file(root, covers.COVER_PLAN)
    theme, podcast = data["theme_cover"], data["podcast_cover"]
    if failure == "missing_plan":
        path.unlink()
    elif failure == "empty_plan":
        path.write_text("{}")
    elif failure == "old_schema":
        data["schema_version"] = 1
    elif failure == "empty_body":
        (root / "定稿.md").write_text("")
    elif failure == "wrong_anchor":
        theme["article_anchor"] = "这是一句在实际正文里面从来没有出现过的话。"
    elif failure == "short_anchor":
        theme["article_anchor"] = "Jev"
    elif failure == "empty_subject":
        theme["subject"] = "  "
    elif failure == "long_subject":
        theme["subject"] = "一间书房里" + "有很多东西" * 20
    elif failure == "list_subject":
        theme["subject"] = "一封信、三个托盘、一只手"
    elif failure == "text_subject":
        theme["subject"] = "三个托盘上方立着歌名的陶土字体"
    elif failure == "generic_prop":
        theme["subject"] = "一盏台灯照着三个托盘"
    elif failure == "missing_lyric":
        del theme["lyric_anchor"]
    elif failure == "lyric_not_in_brief":
        theme["lyric_anchor"] = "这句歌词从来没写进生成单"
    elif failure == "bad_palette":
        theme["palette"] = "sunset"
    elif failure == "same_palette":
        podcast["palette"] = theme["palette"]
    elif failure == "same_subject":
        podcast["subject"] = theme["subject"]
    elif failure == "bad_render":
        theme["render"] = "photoreal"
    elif failure == "legacy_scene_field":
        theme["scene"] = "窗边书桌"
    elif failure == "old_schema_2":
        data["schema_version"] = 2
    elif failure == "missing_identity":
        del theme["identity"]
    elif failure == "anchor_not_in_title":
        theme["identity"]["anchor"] = "Opus"
    elif failure == "podcast_anchor_only_in_song":
        podcast["identity"]["anchor"] = "选择题"
    elif failure == "bad_route":
        theme["identity"]["route"] = "意境"
    elif failure == "short_reason":
        theme["identity"]["reason"] = "像"
    elif failure == "metaphor_prop":
        podcast["subject"] = "一块价签从中间剪开，两半错开"
    elif failure == "long_glyph":
        podcast["glyph"] = "Jev处理"
    elif failure == "glyph_not_in_title":
        podcast["glyph"] = "K"
    if failure in ("podcast_anchor_only_in_song", "metaphor_prop", "long_glyph", "glyph_not_in_title"):
        manifest = root / covers.PODCAST_MANIFEST
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text("{}")
    if failure not in ("missing_plan", "empty_plan"):
        path.write_text(json.dumps(data, ensure_ascii=False))
    prompts = renderer(monkeypatch)
    ready, errors = covers.ensure_audio_covers(root)
    assert errors and not ready and not prompts
    assert not (root / covers.THEME_COVER).exists()


def test_generic_prop_allowed_when_lyric_or_article_actually_has_it(tmp_path, monkeypatch):
    root = article(tmp_path)
    (root / covers.MUSIC_BRIEF).write_text("```text\n台灯下只剩三个托盘\n```\n", encoding="utf-8")
    plan(root, theme_cover={
        "subject": "一盏台灯的光圈里只有三个托盘",
        "lyric_anchor": "台灯下只剩三个托盘",
        "article_anchor": "邮件先进入工具，模型分类以后由程序接着处理。",
        "palette": "ocean",
        "identity": {"anchor": "Jev", "route": "名字字面义", "reason": "歌名就是 Jev 的选择题，托盘即选项"},
    })
    prompts = renderer(monkeypatch)
    ready, errors = covers.ensure_audio_covers(root)
    assert not errors and len(ready) == 1 and len(prompts) == 1


def test_theme_palette_must_avoid_previous_three_articles(tmp_path, monkeypatch):
    for number, palette in ((103, "moss"), (104, "plum"), (105, "rust"), (102, "ocean")):
        older = tmp_path / f"{number}-旧文"
        older.mkdir()
        process_file(older, covers.COVER_PLAN, for_write=True).write_text(json.dumps({
            "schema_version": 2, "theme_cover": {"palette": palette},
        }), encoding="utf-8")
    # 未升级到 schema 2 的旧规划不参与回避。
    legacy = tmp_path / "101-更旧"
    legacy.mkdir()
    process_file(legacy, covers.COVER_PLAN, for_write=True).write_text(json.dumps({"schema_version": 1, "theme_cover": {"palette": "ink"}}))
    root = article(tmp_path)
    assert covers._recent_theme_palettes(root) == {"105-旧文": "rust", "104-旧文": "plum", "103-旧文": "moss"}

    data = plan(root)
    data["theme_cover"]["palette"] = "plum"
    process_file(root, covers.COVER_PLAN, for_write=True).write_text(json.dumps(data, ensure_ascii=False))
    prompts = renderer(monkeypatch)
    ready, errors = covers.ensure_audio_covers(root)
    assert errors and not ready and not prompts and "plum" in errors[0] and "104-旧文" in errors[0]

    # 102 用过的 ocean 已滑出三篇窗口，可以再用。
    data["theme_cover"]["palette"] = "ocean"
    process_file(root, covers.COVER_PLAN, for_write=True).write_text(json.dumps(data, ensure_ascii=False))
    ready, errors = covers.ensure_audio_covers(root)
    assert not errors and len(ready) == 1


def test_existing_covers_reused_but_force_requires_current_plan(tmp_path, monkeypatch):
    root = article(tmp_path)
    target = root / covers.THEME_COVER
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(b"previous-published-image")
    prompts = renderer(monkeypatch)
    ready, errors = covers.ensure_audio_covers(root)
    assert not errors and ready == [target] and not prompts
    _, errors = covers.ensure_audio_covers(root, force=True)
    assert errors and not prompts
    assert target.read_bytes() == b"previous-published-image"


def test_thumb_sheet_lays_out_site_sizes_and_skips_invalid_images(tmp_path):
    from PIL import Image

    root = article(tmp_path)
    theme = root / covers.THEME_COVER
    Image.new("RGB", (1024, 1024), "#0B1A2E").save(theme)
    broken = root / covers.PODCAST_COVER
    broken.write_bytes(b"not-an-image")
    out = covers.write_thumb_sheet(root, [theme, broken])
    assert out == process_file(root, covers.COVER_THUMBS) and out.is_file()
    assert out.parent.name == "过程记录"   # 核对图是机器产物，不放第一层（审计 E4）
    sheet = Image.open(out)
    assert sheet.height == covers.THUMB_SIZES[0] + 18 + 24  # 一行：只有有效的那张
    assert sheet.width > sum(covers.THUMB_SIZES)
    assert covers.write_thumb_sheet(root, [broken]) is None


def test_metaphor_prop_allowed_when_title_literally_names_it(tmp_path, monkeypatch):
    root = article(tmp_path, name="109-天平")
    (root / "定稿.md").write_text("# Jev 天平实验\n\n邮件先进入工具，模型分类以后由程序接着处理。\n", encoding="utf-8")
    data = plan(root)
    data["podcast_cover"]["subject"] = "一架天平，左盘放着一只信封"
    data["podcast_cover"].pop("glyph")
    process_file(root, covers.COVER_PLAN, for_write=True).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    podcast = root / covers.PODCAST_MANIFEST
    podcast.parent.mkdir(parents=True)
    podcast.write_text("{}")
    renderer(monkeypatch)
    ready, errors = covers.ensure_audio_covers(root)
    assert not errors and len(ready) == 2


def test_glyph_subject_may_describe_its_letters(tmp_path, monkeypatch):
    root = article(tmp_path)
    data = plan(root)
    data["theme_cover"]["subject"] = "三个托盘中间那个上浮雕着 Jev 三个字母"
    data["theme_cover"]["glyph"] = "Jev"
    process_file(root, covers.COVER_PLAN, for_write=True).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    renderer(monkeypatch)
    ready, errors = covers.ensure_audio_covers(root)
    assert not errors and len(ready) == 1


# ---------- 接线：只有本次新出了封面才跑盲配 ----------

def test_blind_match_runs_when_new_cover_generated(tmp_path, monkeypatch):
    root = article(tmp_path)
    plan(root)
    podcast = root / covers.PODCAST_MANIFEST
    podcast.parent.mkdir(parents=True)
    podcast.write_text("{}")
    renderer(monkeypatch)
    calls = []

    def fake_blind_match(article_dir, stage_paths, *, article_title, exclude_seq=None):
        calls.append((article_dir, dict(stage_paths), article_title, exclude_seq))
        return {"status": "pass", "errors": [], "warnings": []}

    monkeypatch.setattr(covers, "run_blind_match", fake_blind_match)
    ready, errors = covers.ensure_audio_covers(root)
    assert not errors and len(ready) == 2
    assert len(calls) == 1
    called_dir, called_paths, called_title, called_seq = calls[0]
    assert called_dir == root
    assert set(called_paths) == {"theme_cover", "podcast_cover"}
    assert called_title == "Jev 处理小判断"
    assert called_seq == 106  # article() 用的目录名前缀 "106-..."


def test_blind_match_failure_surfaces_as_error_without_dropping_ready(tmp_path, monkeypatch):
    root = article(tmp_path)
    plan(root)
    renderer(monkeypatch)
    monkeypatch.setattr(
        covers, "run_blind_match",
        lambda *a, **kw: {"status": "fail", "errors": ["theme_cover 盲配未通过：模型判给了别篇"], "warnings": []},
    )
    ready, errors = covers.ensure_audio_covers(root)
    assert errors == ["theme_cover 盲配未通过：模型判给了别篇"]
    # 图已经真实渲染出来（供人工检查后改 plan --force 重出），不因盲配失败被抹掉。
    assert ready == [root / covers.THEME_COVER]


def test_blind_match_not_called_when_covers_reused(tmp_path, monkeypatch):
    root = article(tmp_path)
    target = root / covers.THEME_COVER
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(b"already-there")
    renderer(monkeypatch)
    calls = []
    monkeypatch.setattr(covers, "run_blind_match", lambda *a, **kw: calls.append(1) or {"status": "pass", "errors": [], "warnings": []})
    ready, errors = covers.ensure_audio_covers(root)
    assert not errors and ready == [target]
    assert calls == []


def test_blind_match_unavailable_dependency_only_warns(tmp_path, monkeypatch, capsys):
    root = article(tmp_path)
    plan(root)
    renderer(monkeypatch)
    monkeypatch.setattr(covers, "run_blind_match", None)
    ready, errors = covers.ensure_audio_covers(root)
    assert not errors and len(ready) == 1
    assert "cover_blind_match 不可用" in capsys.readouterr().err


def test_reused_covers_keep_recorded_blind_match_failure(tmp_path, monkeypatch):
    """配错后直接重跑 handoff：封面没变，结论照样拦，不再调模型。"""
    from scripts import cover_blind_match as bm

    root = article(tmp_path)
    target = root / covers.THEME_COVER
    target.write_bytes(b"cover-that-failed")
    process_file(root, bm.BLINDMATCH_FILE, for_write=True).write_text(json.dumps({
        "status": "fail",
        "cover_sha256": {"theme_cover": hashlib.sha256(b"cover-that-failed").hexdigest()},
        "results": [{"image": "theme_cover", "chosen_title": "别篇", "confidence": "high",
                     "description": "通用太阳", "correct": False}],
    }), encoding="utf-8")
    renderer(monkeypatch)
    monkeypatch.setattr(bm, "_invoke_model", lambda *a, **k: (_ for _ in ()).throw(AssertionError("model called")))
    ready, errors = covers.ensure_audio_covers(root)
    assert ready == [target]
    assert errors and "通用太阳" in errors[0]


def test_default_route_is_the_stylebook_and_baoyu_is_an_explicit_legacy_switch(monkeypatch, tmp_path):
    monkeypatch.delenv("SANSHENG_WRITE_IMAGE_ROUTE", raising=False)
    monkeypatch.setattr(covers, "_stylebook_root", lambda: tmp_path)
    assert covers.image_route() == "stylebook"
    monkeypatch.setenv("SANSHENG_WRITE_IMAGE_ROUTE", "baoyu")
    assert covers.image_route() == "baoyu"
    monkeypatch.delenv("SANSHENG_WRITE_IMAGE_ROUTE")
    monkeypatch.setattr(covers, "_stylebook_root", lambda: None)
    assert covers.image_route() == "baoyu"  # 没装画风库时不会静默失败，退回旧脚本并由旧路径自己报缺依赖


def test_stylebook_route_generates_covers_through_raw_generate(tmp_path, monkeypatch):
    root = article(tmp_path)
    plan(root)
    monkeypatch.delenv("SANSHENG_WRITE_IMAGE_ROUTE", raising=False)
    sb = tmp_path / "sb"
    (sb / "scripts").mkdir(parents=True)
    (sb / "scripts/sb.py").write_text(
        "import sys, json\nfrom pathlib import Path\n"
        "a = sys.argv\nout = Path(a[a.index('-o') + 1])\nassert 'raw-generate' in a and a[a.index('--aspect') + 1] == '1:1'\n"
        "out.write_bytes(b'x' * 5000)\nprint(json.dumps({'ok': True, 'provider': 'codex', 'model': 'codex-builtin', 'seconds': 2, 'tokens': 1}))\n")
    monkeypatch.setattr(covers, "_stylebook_root", lambda: sb)
    monkeypatch.setattr(covers, "run_blind_match", lambda *a, **kw: {"status": "skipped", "errors": [], "warnings": []})
    ready, errors = covers.ensure_audio_covers(root)
    assert not errors and len(ready) == 1 and ready[0].read_bytes().startswith(b"xxxx")
    logged = (process_file(root, covers.GEN_LOG) if hasattr(covers, "GEN_LOG") else None)
    assert "stylebook-service" in "".join(p.read_text(encoding="utf-8") for p in root.rglob("*.jsonl") if "render" in p.name or "gen" in p.name)


def test_stylebook_route_failure_is_reported_not_swallowed(tmp_path, monkeypatch):
    root = article(tmp_path)
    plan(root)
    monkeypatch.delenv("SANSHENG_WRITE_IMAGE_ROUTE", raising=False)
    sb = tmp_path / "sb"
    (sb / "scripts").mkdir(parents=True)
    (sb / "scripts/sb.py").write_text("import json, sys\nprint(json.dumps({'ok': False, 'kind': 'quota', 'error': '额度用完'}))\nsys.exit(2)\n")
    monkeypatch.setattr(covers, "_stylebook_root", lambda: sb)
    ready, errors = covers.ensure_audio_covers(root)
    assert not ready and any("quota" in e for e in errors)


def test_explicit_sculpted_render_remains_supported(tmp_path, monkeypatch):
    root = article(tmp_path)
    data = plan(root)
    data["theme_cover"]["render"] = "sculpted"
    process_file(root, covers.COVER_PLAN, for_write=True).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    prompts = renderer(monkeypatch)
    ready, errors = covers.ensure_audio_covers(root)
    assert not errors and len(ready) == 1
    assert covers.RENDERS["sculpted"] in prompts[0]
    assert "design it like an app icon" in prompts[0]


# ---------- 外部封面命令插槽（profile music.cover_command / 环境变量 / CLI） ----------

def test_cover_command_generates_theme_cover_without_default_renderer_or_blind_match(tmp_path, monkeypatch):
    import sys

    root = article(tmp_path)
    plan(root)
    captured = tmp_path / "captured.json"
    helper = tmp_path / "fake cover gen.py"
    helper.write_text(
        "import json, sys\nfrom pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "payload = {args[i]: args[i+1] for i in range(0, len(args), 2)}\n"
        f"Path({str(captured)!r}).write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')\n"
        "Path(payload['--out']).write_bytes(b'PNG-EDITORIAL-COVER')\n",
        encoding="utf-8",
    )
    cmd_tpl = f'"{sys.executable}" "{helper}" --stage {{stage}} --motif {{motif}} --palette {{palette}} --song {{song}} --title {{title}} --out {{output}}'
    monkeypatch.setattr(covers, "music_cover_config", lambda: {"cover_command": cmd_tpl})
    # 不配 stylebook 也不配旧渲染器：外部命令接管唯一待出阶段时不得依赖默认渲染链。
    monkeypatch.setattr(covers, "_stylebook_root", lambda: None)
    monkeypatch.setattr(covers, "resolve_renderer_command", lambda: (_ for _ in ()).throw(AssertionError("default renderer called")))
    blind_calls = []
    monkeypatch.setattr(covers, "run_blind_match", lambda *a, **kw: blind_calls.append(1) or {"status": "pass", "errors": [], "warnings": []})

    ready, errors = covers.ensure_audio_covers(root)
    assert not errors and ready == [root / covers.THEME_COVER]
    assert ready[0].read_bytes() == b"PNG-EDITORIAL-COVER"
    assert blind_calls == []  # 外部封面命令默认不跑 46px 图标盲配
    got = json.loads(captured.read_text(encoding="utf-8"))
    assert got["--stage"] == "theme_cover"
    assert got["--palette"] == "ocean"
    assert got["--song"] == "Jev 的选择题"
    assert got["--title"] == "Jev 处理小判断"
    assert "三个空托盘" in got["--motif"]
    log_text = (root / covers.GEN_LOG).read_text(encoding="utf-8")
    assert '"renderer": "external-cover-command"' in log_text


def test_cover_command_env_overrides_profile_and_failure_preserves_existing_cover(tmp_path, monkeypatch):
    import sys

    root = article(tmp_path)
    plan(root)
    existing = root / covers.THEME_COVER
    existing.write_bytes(b"original-good-cover")
    bad_script = tmp_path / "fail_cover.py"
    bad_script.write_text("import sys\nsys.stderr.write('boom')\nsys.exit(3)\n", encoding="utf-8")
    monkeypatch.setattr(covers, "music_cover_config", lambda: {"cover_command": "unused"})
    monkeypatch.setenv(covers.ENV_MUSIC_COVER_COMMAND, f'"{sys.executable}" "{bad_script}" --out {{output}}')

    ready, errors = covers.ensure_audio_covers(root, force=True)
    assert not ready and any("exit=3" in e and "boom" in e for e in errors)
    assert existing.read_bytes() == b"original-good-cover"
    assert not (root / "音乐封面.next.png").exists()


def test_cover_command_rejects_missing_or_empty_output_and_unknown_placeholder(tmp_path, monkeypatch):
    import sys

    root = article(tmp_path)
    plan(root)
    noop = tmp_path / "noop.py"
    noop.write_text("from pathlib import Path; import sys; Path(sys.argv[1]).write_bytes(b'')\n", encoding="utf-8")
    monkeypatch.setenv(covers.ENV_MUSIC_COVER_COMMAND, f'"{sys.executable}" "{noop}" {{output}}')
    ready, errors = covers.ensure_audio_covers(root)
    assert not ready and any("缺失或为空" in e for e in errors)

    monkeypatch.setenv(covers.ENV_MUSIC_COVER_COMMAND, f'"{sys.executable}" "{noop}" {{unknown_field}}')
    ready2, errors2 = covers.ensure_audio_covers(root)
    assert not ready2 and any("未知占位符" in e for e in errors2)


def test_cover_command_only_handles_theme_by_default_while_podcast_keeps_default_route(tmp_path, monkeypatch):
    import sys

    root = article(tmp_path)
    plan(root)
    podcast = root / covers.PODCAST_MANIFEST
    podcast.parent.mkdir(parents=True)
    podcast.write_text("{}")
    helper = tmp_path / "ok_cover.py"
    helper.write_text("from pathlib import Path; import sys; Path(sys.argv[1]).write_bytes(b'EXT-THEME')\n", encoding="utf-8")
    prompts = renderer(monkeypatch)
    monkeypatch.setattr(covers, "music_cover_config", lambda: {
        "cover_command": f'"{sys.executable}" "{helper}" {{output}}',
    })
    blind_stages = []
    monkeypatch.setattr(
        covers, "run_blind_match",
        lambda _d, stage_paths, **_kw: blind_stages.append(set(stage_paths)) or {"status": "pass", "errors": [], "warnings": []},
    )

    ready, errors = covers.ensure_audio_covers(root)
    assert not errors and len(ready) == 2
    assert (root / covers.THEME_COVER).read_bytes() == b"EXT-THEME"
    assert (root / covers.PODCAST_COVER).read_bytes() == b"test-render-output"
    assert len(prompts) == 1  # 只有 podcast_cover 走默认渲染链
    assert blind_stages == [{"podcast_cover"}]  # 只有非外部命令生成的阶段跑图标盲配
