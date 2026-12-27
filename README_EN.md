# sansheng-write · A Frontier-Model Chinese Long-Form Writing & Publishing Engine

> **Give voice and judgment back to modern LLMs and your own writing samples; keep WeChat typesetting, media processing, idempotent draft upload, and archiving strictly deterministic in pure Python.**

[中文](./README.md) | **English**

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Stars](https://img.shields.io/github/stars/sanshengai/sansheng-write?style=flat)](../../stargazers)
[![Last commit](https://img.shields.io/github/last-commit/sanshengai/sansheng-write)](../../commits/main)

---

[Xiaohongshu notes](references/xhs.md) support single or multi-angle plans, source checks and offline handoff without an account.

## How the Work Is Split

**Writing belongs to the model and you.** No banned-word lists, sentence quotas or imitation manuals. Before drafting, the agent reads two files of your own: `context.md` (who you are, who you write for) and `voice-anchors.md` (a few paragraphs you actually wrote).

**Scripts own whatever must not go wrong.** Typesetting, image formats, draft upload, readback verification and archiving are pure-Python commands, each safe to rerun on its own.

**References load on demand.** `SKILL.md` is a short routing table; each kind of request opens one page: `editorial` (drafting), `review` (revision and fact checks), `production` (images and layout), `audio` (theme song and podcast), `publish` (drafts, handoff, wrap-up), `design-tokens` (colors).

[Layout handoff](references/layout.md) carries selected highlights, optional native music cards, grouped screenshots and per-video display ratios. Supply saved editor and reader measurements to check framing. Video playback alone cannot confirm the aspect ratio.

Four modes (`essay`, `share`, `tutorial`, `news`) only set default visuals and music. They do not prescribe how to write.

---

## Quick Start

```bash
pip install pyyaml pillow
python3 scripts/setup_check.py

cp -r profile.example ~/my-write-profile
export SANSHENG_WRITE_PROFILE_DIR=~/my-write-profile
export SANSHENG_WRITE_DATA_DIR=~/my-articles
export SANSHENG_WRITE_ARCHIVE_DIR=~/article-archive
```

One CLI, every step can be rerun on its own:

```bash
python3 scripts/write.py new "Article Title" --mode essay
python3 scripts/write.py check --dir <article_dir>
python3 scripts/write.py plan --dir <article_dir>
python3 scripts/write.py images --compress --dir <article_dir>
python3 scripts/write.py bgm --dir <article_dir>
python3 scripts/write.py podcast --dir <article_dir>
python3 scripts/write.py render --dir <article_dir>
python3 scripts/write.py draft --dir <article_dir>
python3 scripts/write.py handoff --dir <article_dir>
python3 scripts/write.py archive --dir <article_dir>
python3 scripts/write.py finalize <published_url> --dir <article_dir>
```

Place audio and video markers in the source. Preview the local players, then use `handoff` and `verify` with the same account alias for native media. Use `plan --reading` to review the opening, the purpose of each passage and runs of plain text. For articles with an action to take, optionally record the evidence, platform exceptions and entry points in [layout.action](references/layout.md#操作说明). Review the opening and closing independently. Use `verify --readback-template` for a blank record, then `verify --readback` to check observed text, screen proportions and video geometry for each measured environment. Local checks leave platform verification pending.

Create the WeChat draft with either `draft` or `handoff --wechat-account <alias>` (for `sansheng-distribute`), not both.

See [README.md](./README.md) for the complete Chinese documentation and [CHANGELOG.md](./CHANGELOG.md) for changes and migration notes.

## License

[MIT](./LICENSE)
