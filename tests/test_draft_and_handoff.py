# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import draft_publish  # noqa: E402
import handoff  # noqa: E402
import profile_config as pc  # noqa: E402
import wechat_api as wx  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    pc._reset_cache_for_tests()
    monkeypatch.setenv("SANSHENG_WRITE_PROFILE_DIR", str(SKILL_DIR / "profile.example"))
    yield
    pc._reset_cache_for_tests()


def _prepare_article(article_dir: Path) -> None:
    assets = article_dir / "素材"
    assets.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (900, 383), (47, 111, 143)).save(assets / "cover.png")
    Image.new("RGB", (600, 400), (100, 120, 140)).save(assets / "fig1.png")
    (article_dir / "article-meta.yaml").write_text(
        "code: TEST-01\n"
        "title: 幂等草稿测试\n"
        "mode: essay\n"
        "digest: 一句测试摘要\n"
        "cover: 素材/cover.png\n",
        encoding="utf-8",
    )
    (article_dir / "定稿.md").write_text(
        "# 幂等草稿测试\n\n"
        "## 一\n\n"
        "正文内容 -- 干净无事故。\n\n"
        "![图一](素材/fig1.png)\n",
        encoding="utf-8",
    )
    (article_dir / "定稿.html").write_text(
        '<!doctype html><html><body><div id="output">'
        '<p>正文内容</p><img src="素材/fig1.png" data-local-path="素材/fig1.png">'
        "</div></body></html>",
        encoding="utf-8",
    )


def test_draft_publish_dry_run_and_idempotent_readback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _prepare_article(tmp_path)

    dry = draft_publish.publish_draft(tmp_path, dry_run=True)
    assert dry["dry_run"] is True
    assert dry["title"] == "幂等草稿测试"
    assert dry["reusable_media_id"] is None

    calls: dict[str, int] = {"publish": 0, "get": 0}
    monkeypatch.setattr(wx, "load_wechat_credentials", lambda required=True: ("wx_fake_id", "wx_fake_secret"))

    def _fake_publish(**kwargs: Any) -> dict[str, Any]:
        calls["publish"] += 1
        return {"media_id": "MEDIA_12345", "images": [{"url": "https://example.invalid/a.png"}]}

    def _fake_get(*, media_id: str, app_id: str, secret: str) -> dict[str, Any]:
        calls["get"] += 1
        return {
            "news_item": [{
                "title": "幂等草稿测试",
                "content": '<p>正文内容</p><img src="https://example.invalid/a.png">',
            }]
        }

    monkeypatch.setattr(wx, "publish_draft", _fake_publish)
    monkeypatch.setattr(wx, "get_draft", _fake_get)

    r1 = draft_publish.publish_draft(tmp_path, dry_run=False)
    assert r1["media_id"] == "MEDIA_12345"
    assert r1["reused_attempt"] is False
    assert calls == {"publish": 1, "get": 1}

    # 第二次调用：正文 SHA 未变，必须复用 MEDIA_12345，绝不重复调用 publish_draft
    r2 = draft_publish.publish_draft(tmp_path, dry_run=False)
    assert r2["media_id"] == "MEDIA_12345"
    assert r2["reused_attempt"] is True
    assert calls == {"publish": 1, "get": 2}


def test_draft_publish_rejects_readback_mismatch_and_local_path_leak(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prepare_article(tmp_path)
    monkeypatch.setattr(wx, "load_wechat_credentials", lambda required=True: ("wx_id", "wx_sec"))
    monkeypatch.setattr(wx, "publish_draft", lambda **kw: {"media_id": "M_BAD", "images": []})

    # 反例 1：读回标题不一致
    monkeypatch.setattr(
        wx, "get_draft", lambda **kw: {"news_item": [{"title": "错标题", "content": "<p>ok</p>"}]}
    )
    with pytest.raises(RuntimeError, match="标题不一致"):
        draft_publish.publish_draft(tmp_path, dry_run=False)

    # 反例 2：读回仍残留 data-local-path
    monkeypatch.setattr(
        wx,
        "get_draft",
        lambda **kw: {"news_item": [{"title": "幂等草稿测试", "content": '<img data-local-path="x">'}]},
    )
    with pytest.raises(RuntimeError, match="data-local-path"):
        draft_publish.publish_draft(tmp_path, dry_run=False)


def test_handoff_exports_schema_v4_and_rejects_missing_draft(tmp_path: Path) -> None:
    _prepare_article(tmp_path)
    manifest_path = handoff.export_publish_manifest(tmp_path)
    assert manifest_path.is_file()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert data["schema_version"] == 4
    assert data["article"]["title"] == "幂等草稿测试"
    assert data["media"]["cover"] == "cover.png"
    assert len(data["media"]["body_images"]) == 1
    assert data["social_hints"]["shared_image_aspect"] == "3:4"

    # 反例：空目录拒绝导出
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    with pytest.raises(RuntimeError):
        handoff.export_publish_manifest(empty_dir)


def _render(article_dir: Path) -> None:
    import write

    assert write.main(["render", "--dir", str(article_dir)]) == 0


def test_rendered_article_can_be_delivered_and_stale_html_is_blocked(tmp_path: Path) -> None:
    """用真实排版产物走一遍，而不是手写 HTML：4.0.x 的检查曾误拦所有正常排版稿。"""
    _prepare_article(tmp_path)
    _render(tmp_path)
    assert draft_publish.publish_draft(tmp_path, dry_run=True)["warnings"] == []
    assert handoff.export_publish_manifest(tmp_path).is_file()

    md = tmp_path / "定稿.md"
    md.write_text(md.read_text(encoding="utf-8") + "\n排版后又加的一段。\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="render"):
        draft_publish.publish_draft(tmp_path, dry_run=True)
    with pytest.raises(RuntimeError, match="render"):
        handoff.export_publish_manifest(tmp_path)
    _render(tmp_path)
    assert draft_publish.publish_draft(tmp_path, dry_run=True)["dry_run"] is True


def test_image_or_cover_change_makes_a_new_draft(tmp_path: Path) -> None:
    _prepare_article(tmp_path)
    _render(tmp_path)
    seen = {draft_publish.publish_draft(tmp_path, dry_run=True)["content_sha256"]}
    for name in ("fig1.png", "cover.png"):
        Image.new("RGB", (640, 480), (200, 10, 10)).save(tmp_path / "素材" / name)
        seen.add(draft_publish.publish_draft(tmp_path, dry_run=True)["content_sha256"])
    assert len(seen) == 3


def test_unknown_submission_is_not_retried_blindly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _prepare_article(tmp_path)
    _render(tmp_path)
    monkeypatch.setattr(wx, "load_wechat_credentials", lambda required=True: ("id", "secret"))
    calls: list[str] = []

    def _fail(step: str, errcode: int | None):
        def run(**_: Any) -> dict[str, Any]:
            calls.append(step)
            raise wx.WechatError("boom", step=step, errcode=errcode)
        return run

    # 微信明确拒绝或建稿前失败：可以直接重试
    for step, code in (("draft/add", 45009), ("uploadimg", None)):
        monkeypatch.setattr(wx, "publish_draft", _fail(step, code))
        with pytest.raises(wx.WechatError):
            draft_publish.publish_draft(tmp_path)
    # 建稿请求发出后断线：结果不明，停下来核对
    monkeypatch.setattr(wx, "publish_draft", _fail("draft/add", None))
    with pytest.raises(wx.WechatError):
        draft_publish.publish_draft(tmp_path)
    n = len(calls)
    with pytest.raises(RuntimeError, match="草稿箱"):
        draft_publish.publish_draft(tmp_path)
    assert len(calls) == n
    with pytest.raises(wx.WechatError):
        draft_publish.publish_draft(tmp_path, confirm_not_created=True)
    assert len(calls) == n + 1


def test_wechat_spec_is_accepted_by_distribute(tmp_path: Path) -> None:
    import subprocess

    import audio_cards

    _prepare_article(tmp_path)
    pod = tmp_path / "dist" / "podcast" / "audio.mp3"
    pod.parent.mkdir(parents=True)
    pod.write_bytes(b"ID3fake")
    audio_cards.upsert_card(tmp_path / "定稿.md", "podcast", "双人对谈")
    _render(tmp_path)
    spec = handoff.export_wechat_spec(tmp_path, account="main")
    data = json.loads(spec.read_text(encoding="utf-8"))
    assert [s["id"] for s in data["media_slots"]] == ["podcast"]
    assert "【发布媒体:podcast】" in (spec.parent / "article.html").read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        handoff.export_wechat_spec(tmp_path, account="中文名")

    publish = SKILL_DIR.parent / "sansheng-distribute" / "scripts" / "publish.py"
    if not publish.is_file():
        pytest.skip("同级没有 sansheng-distribute")
    sealed = spec.parent / "sealed.json"
    for argv in (["seal", str(spec), "--output", str(sealed)], ["check", str(sealed)]):
        r = subprocess.run([sys.executable, str(publish), "--state-dir", str(tmp_path / "state"), *argv], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
