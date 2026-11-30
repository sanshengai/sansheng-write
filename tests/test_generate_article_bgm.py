import pytest

from scripts.article_paths import process_file
from scripts.generate_article_bgm import (
    STYLE_POOL,
    build_music_prompt,
    read_article_meta_music,
    resolve_vocal_gender,
)


@pytest.fixture(autouse=True)
def _no_host_music_command(monkeypatch):
    """本机 .env 可能指向配了 music.command 的私有 profile；测试默认一律不走外部命令。"""
    import scripts.generate_article_bgm as bgm

    monkeypatch.delenv(bgm.ENV_MUSIC_COMMAND, raising=False)
    monkeypatch.setattr(bgm, "music_config", lambda: {})


def test_generator_writes_manifest_with_actual_engine_provenance(tmp_path, monkeypatch):
    import json
    import sys
    import scripts.generate_article_bgm as bgm

    article = tmp_path / "1-article"
    article.mkdir()
    (article / "定稿.md").write_text("# 测试文章\n\n正文。\n", encoding="utf-8")

    def fake_generate(_prompt, output_path, _token, _project, _model):
        output_path.write_bytes(b"generated-audio")
        return {"music_duration": 180000, "lyrics": "歌词", "caption": ""}

    monkeypatch.setattr(bgm, "generate_music_lyria3", fake_generate)
    monkeypatch.setattr(bgm, "probe_audio_duration", lambda _path: (180.0, ""))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "generate_article_bgm.py",
            str(article),
            "--oauth-token",
            "test-token",
            "--project",
            "test-project",
            "--song-name",
            "边界之歌",
            "--theme-brief",
            "越过边界之后的平静",
            "--registry-ref",
            "catalog/theme-songs.json",
            "--registry-entry",
            "bio-example",
            "--skip-cover",
        ],
    )

    bgm.main()

    manifest = json.loads(process_file(article, "_music-manifest.json").read_text(encoding="utf-8"))
    theme = manifest["theme"]
    assert theme["playback"]["path"] == "边界之歌.mp3"
    assert theme["playback"]["duration_seconds"] == 180.0
    assert theme["origin"] == {
        "provider": "google-vertex",
        "model": bgm.DEFAULT_LYRIA_MODEL,
        "mode": "api",
    }
    assert theme["registry"] == {
        "reference": "catalog/theme-songs.json",
        "entry": "bio-example",
    }


def test_music_meta_ignores_inline_comments(tmp_path):
    (tmp_path / "article-meta.yaml").write_text(
        "music:\n"
        "  style: cinematic_vocal # 风格说明\n"
        '  model: "lyria-3-pro-preview" # Lyria 模型\n'
        "  gender: female\n"
        "  song_name: '杯中沉浮' # 歌名\n",
        encoding="utf-8",
    )

    assert read_article_meta_music(tmp_path) == {
        "style": "cinematic_vocal",
        "gender": "female",
        "model": "lyria-3-pro-preview",
        "song_name": "杯中沉浮",
    }


def test_shanghai_jazz_soul_uses_its_vintage_room_prompt():
    prompt = build_music_prompt(
        "旧弄堂里的灯光慢慢亮起",
        ["雨巷", "黄铜灯", "夜色"],
        "shanghai_jazz_soul",
        "female",
    )

    assert STYLE_POOL["shanghai_jazz_soul"]["bpm"] == "68"
    assert "classic Shanghai jazz and gentle soul" in prompt
    assert "intimate female voice" in prompt
    assert "softly radiant chorus" in prompt
    assert "feather-light brushed drums" in prompt
    assert "vintage room ambience" in prompt
    assert "beatless" not in prompt
    assert "Avoid: energetic" in prompt


def test_shanghai_jazz_soul_defaults_to_female_but_respects_explicit_gender(tmp_path):
    article_dir = tmp_path / "2-even-article"
    article_dir.mkdir()

    assert resolve_vocal_gender(None, None, article_dir, "shanghai_jazz_soul") == (
        "female",
        "风格默认",
    )
    assert resolve_vocal_gender("male", None, article_dir, "shanghai_jazz_soul") == (
        "male",
        "显式指定",
    )


def test_existing_ambient_styles_remain_beatless_and_drum_free():
    prompt = build_music_prompt("一束微光", ["薄雾"], "ambient_piano", "female")

    assert "beatless and free-flowing" in prompt
    assert "Avoid: energetic" in prompt
    assert "drums" in prompt


# ── 历史引擎遗留 model 值必须被挡掉（32 篇存量 article-meta.yaml 里是 MiniMax 时代的值）──
from scripts.generate_article_bgm import resolve_model, DEFAULT_LYRIA_MODEL


def test_atomic_audio_write_preserves_old_file_on_invalid_payload(tmp_path):
    from scripts.generate_article_bgm import _write_audio_atomically

    output = tmp_path / "theme.mp3"
    output.write_bytes(b"last-good-audio")

    try:
        _write_audio_atomically("not-valid-base64", output)
    except Exception:
        pass
    else:
        raise AssertionError("invalid payload should fail")

    assert output.read_bytes() == b"last-good-audio"
    assert not (tmp_path / "theme.mp3.next").exists()


def test_legacy_minimax_model_in_meta_is_ignored():
    """存量 meta 里的 music-2.6-free 不得盖过当前引擎，否则会被原样发给 Vertex 报错。"""
    assert resolve_model(None, "music-2.6-free") == DEFAULT_LYRIA_MODEL
    assert resolve_model(None, "music-2.6") == DEFAULT_LYRIA_MODEL
    assert resolve_model(None, "music-1.5") == DEFAULT_LYRIA_MODEL


def test_meta_lyria_model_is_respected():
    """meta 里已是 lyria-* 的则照用（不能一刀切成默认值，否则等于忽略配置）。"""
    assert resolve_model(None, "lyria-3-pro-preview") == "lyria-3-pro-preview"


def test_cli_model_wins_over_meta():
    """--model 显式传入优先级最高，即便 meta 里有合法值。"""
    assert resolve_model("lyria-3-pro-preview", "music-2.6-free") == "lyria-3-pro-preview"


def test_empty_meta_falls_back_to_default():
    assert resolve_model(None, None) == DEFAULT_LYRIA_MODEL
    assert resolve_model("", "") == DEFAULT_LYRIA_MODEL


# ── 外部命令引擎（profile music.command）──
import json as _json
import shlex as _shlex
import sys as _sys


_BRIEF = """# 主题曲生成单

## 歌名（单独复制）

```text
边界之歌
```

## 与本文的对应

说明文字不应进入任何复制块。

## 音乐风格提示词（单独复制）

```text
Ambient piano, ethereal Mandarin female vocal, 58 BPM.
```

## 歌词（单独复制）

```text
[Verse]
越过边界之后
[Chorus]
风很安静
```
"""

_FAKE_GENERATOR = """
import sys, pathlib
args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
prompt = pathlib.Path(args['--prompt-file']).read_text(encoding='utf-8')
lyrics = pathlib.Path(args['--lyrics-file']).read_text(encoding='utf-8')
assert 'Ambient piano' in prompt and '[Chorus]' in lyrics, (prompt, lyrics)
pathlib.Path(args['--out']).write_bytes(b'ID3' + b'x' * 4096)
pathlib.Path(args['--out']).with_name('argv.txt').write_text(args['--duration'] + '|' + args['--seed'], encoding='utf-8')
"""


def _article_with_brief(tmp_path):
    article = tmp_path / "3-command-article"
    article.mkdir()
    (article / "定稿.md").write_text("# 测试文章\n\n正文。\n", encoding="utf-8")
    (article / "MiniMax-主题曲生成单.md").write_text(_BRIEF, encoding="utf-8")
    return article


def _fake_command(tmp_path, body=_FAKE_GENERATOR):
    script = tmp_path / "fake gen.py"   # 带空格，验证不会被二次切分
    script.write_text(body, encoding="utf-8")
    return (f"{_shlex.quote(_sys.executable)} {_shlex.quote(str(script))} "
            "--prompt-file {prompt_file} --lyrics-file {lyrics_file} --out {output} "
            "--duration {duration} --seed {seed}")


def test_parse_music_brief_reads_three_text_blocks_only(tmp_path):
    from scripts.generate_article_bgm import parse_music_brief

    brief = tmp_path / "brief.md"
    brief.write_text(_BRIEF, encoding="utf-8")
    parsed = parse_music_brief(brief)
    assert parsed["song_name"] == "边界之歌"
    assert parsed["prompt"] == "Ambient piano, ethereal Mandarin female vocal, 58 BPM."
    assert parsed["lyrics"].startswith("[Verse]") and "风很安静" in parsed["lyrics"]
    assert "说明文字" not in _json.dumps(parsed, ensure_ascii=False)


def test_engine_auto_stays_lyria3_without_command():
    from scripts.generate_article_bgm import resolve_engine, resolve_music_command

    assert resolve_music_command(None, {}) == ""
    assert resolve_engine("auto", "") == "lyria3"
    assert resolve_engine("auto", "gen --out {output}") == "command"


def test_music_command_priority_cli_env_profile(monkeypatch):
    import scripts.generate_article_bgm as bgm

    cfg = {"command": "from-profile"}
    assert bgm.resolve_music_command(None, cfg) == "from-profile"
    monkeypatch.setenv(bgm.ENV_MUSIC_COMMAND, "from-env")
    assert bgm.resolve_music_command(None, cfg) == "from-env"
    assert bgm.resolve_music_command("from-cli", cfg) == "from-cli"


def test_unknown_placeholder_is_rejected():
    from scripts.generate_article_bgm import build_music_command

    with pytest.raises(ValueError):
        build_music_command("gen --token {api_key} --out {output}", {"output": "x.mp3"})


def test_command_engine_end_to_end_writes_manifest_and_card(tmp_path, monkeypatch):
    import scripts.generate_article_bgm as bgm

    article = _article_with_brief(tmp_path)
    monkeypatch.setattr(bgm, "music_config", lambda: {
        "command": _fake_command(tmp_path), "provider": "ExampleLab",
        "model": "example-music-1", "mode": "local-gpu", "default_duration": 170,
    })
    monkeypatch.setattr(bgm, "probe_audio_duration", lambda _path: (171.5, ""))
    monkeypatch.setattr(_sys, "argv", ["generate_article_bgm.py", str(article), "--seed", "9"])

    bgm.main()

    assert (article / "边界之歌.mp3").read_bytes().startswith(b"ID3")
    assert (article / "argv.txt").read_text(encoding="utf-8") == "170|9"
    theme = _json.loads(process_file(article, "_music-manifest.json").read_text(encoding="utf-8"))["theme"]
    assert theme["origin"] == {"provider": "ExampleLab", "model": "example-music-1", "mode": "local-gpu"}
    assert theme["playback"]["duration_seconds"] == 171.5
    assert "风很安静" in (article / "边界之歌-歌词.txt").read_text(encoding="utf-8")
    assert "本文主题曲" in (article / "定稿.md").read_text(encoding="utf-8")
    assert not list(article.glob("*.next*"))


def test_command_failure_keeps_existing_audio(tmp_path, monkeypatch):
    import scripts.generate_article_bgm as bgm

    article = _article_with_brief(tmp_path)
    (article / "边界之歌.mp3").write_bytes(b"last-good-audio")
    failing = _fake_command(tmp_path, "import sys\nopen(sys.argv[sys.argv.index('--out')+1],'wb').write(b'x'*4096)\nsys.exit(3)\n")
    monkeypatch.setattr(bgm, "music_config", lambda: {"command": failing})
    monkeypatch.setattr(bgm, "probe_audio_duration", lambda _path: (170.0, ""))
    monkeypatch.setattr(_sys, "argv", ["generate_article_bgm.py", str(article)])

    with pytest.raises(SystemExit) as exc:
        bgm.main()
    assert exc.value.code == 1
    assert (article / "边界之歌.mp3").read_bytes() == b"last-good-audio"
    assert not process_file(article, "_music-manifest.json").exists()
    assert not list(article.glob("*.next*"))


def test_command_engine_rejects_tiny_output(tmp_path, monkeypatch):
    import scripts.generate_article_bgm as bgm

    article = _article_with_brief(tmp_path)
    tiny = _fake_command(tmp_path, "import sys\nopen(sys.argv[sys.argv.index('--out')+1],'wb').write(b'x')\n")
    monkeypatch.setattr(bgm, "music_config", lambda: {"command": tiny})
    monkeypatch.setattr(_sys, "argv", ["generate_article_bgm.py", str(article)])
    with pytest.raises(SystemExit):
        bgm.main()
    assert not (article / "边界之歌.mp3").exists()


def test_command_engine_requires_lyrics(tmp_path, monkeypatch):
    import scripts.generate_article_bgm as bgm

    article = _article_with_brief(tmp_path)
    (article / "MiniMax-主题曲生成单.md").write_text(_BRIEF.split("## 歌词")[0], encoding="utf-8")
    monkeypatch.setattr(bgm, "music_config", lambda: {"command": _fake_command(tmp_path)})
    monkeypatch.setattr(_sys, "argv", ["generate_article_bgm.py", str(article)])
    with pytest.raises(SystemExit) as exc:
        bgm.main()
    assert exc.value.code == 2
