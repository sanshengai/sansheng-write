# sansheng-write · A Frontier-Model Chinese Long-Form Writing & Publishing Engine (v4.0)

> **Give voice and judgment back to modern LLMs and your own writing samples; keep WeChat typesetting, media processing, idempotent draft upload, and archiving strictly deterministic in pure Python.**

[中文](./README.md) | **English**

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Stars](https://img.shields.io/github/stars/sanshengai/sansheng-write?style=flat)](../../stargazers)
[![Last commit](https://img.shields.io/github/last-commit/sanshengai/sansheng-write)](../../commits/main)

---

## Why v4.0 Deleted 90% of Legacy Rules

Earlier versions (v1--v3) were built for weaker models and accumulated 50 reference docs, POS ratios, bold-density caps, cliché blacklists, and third-party blogger imitation manuals. With modern frontier models, dense prescriptive policing backfired -- producing defensive disclaimers, stiff cadence, and "second-generation AI prose".

v4.0 rebuilds around **Thin Editorial Layer + Hard Engineering Layer**:

1. **Thin, high-freedom editorial layer**: No banned-word lists, no sentence/POS quotas, no external-blogger imitation. Voice comes from 3--5 paragraphs of *your own* favorite writing (`voice-anchors.md`), real inputs, anti-defensive writing (state judgments cleanly without hedging disclaimers), and a 3-question cold read.
2. **Four content modes**: `essay` (full title freedom, BGM on by default), `share` (real screenshots first), `tutorial` (reproducible steps & screenshots first), and `news` (official sources & core shifts first).
3. **Pure-Python deterministic engineering**: Zero Node.js, zero `node_modules`, zero brittle state machines. Built-in Markdown → WeChat HTML rendering, 1-click "Copy to WeChat" offline `preview.html`, Pillow watermarking/compression, idempotent WeChat API draft creation with `draft/get` readback verification, dual-engine headless podcast (`notebooklm-py` / external Drama 3), external-command BGM & direction-A editorial print covers, and a pure-JSON `publish-manifest.json` handoff to downstream multi-platform distributors such as `sansheng-distribute`.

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

Unified stateless CLI (`scripts/write.py`):

```bash
python3 scripts/write.py new "Article Title" --mode essay
python3 scripts/write.py check <article_dir>
python3 scripts/write.py images <article_dir> --compress
python3 scripts/write.py bgm <article_dir>
python3 scripts/write.py podcast <article_dir>
python3 scripts/write.py render <article_dir>
python3 scripts/write.py draft <article_dir>
python3 scripts/write.py handoff <article_dir>
python3 scripts/write.py archive --dir <article_dir>
python3 scripts/write.py finalize <published_url> --dir <article_dir>
```

See [README.md](./README.md) for the complete Chinese documentation and [CHANGELOG.md](./CHANGELOG.md) for v4.0 migration notes.

## License

[MIT](./LICENSE)
