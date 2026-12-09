# scripts/ 模块索引（v4.0）

v4.0 彻底移除旧版状态机、文风执法门、Node/jimp 依赖与多平台分发耦合。所有脚本均为纯 Python 3.10+ 确定性工具，无状态可随时单步重跑。

## 统一入口

- `write.py` -- 统一命令行入口，串联所有子命令：`new`、`check`、`images`、`bgm`、`podcast`、`render`、`draft`、`handoff`、`archive`、`finalize`、`physical-archive`。

## 按职责分组

| 分组 | 脚本 | 职责 |
|---|---|---|
| 配置与体检 | `profile_config.py` | 三层配置解析（代码 / profile / data），零硬编码个人路径 |
| | `setup_check.py` | 零 Node.js 环境体检，可选模块未配静默不打扰 |
| | `setup.py` | 交互式可选模块配置引导（music / podcast / website） |
| 防泄底与标点 | `checks.py` | 只抓出版级事故（空文件 / 占位符 / AI 追踪参数 / 缺图 / 不兼容格式 / `——` 破折号检查），**零文风干预** |
| | `normalize_cjk_punctuation.py` | 标点机械归一化（保留代码与引用，支持 `--` 破折号模式） |
| 配图与音频 | `image_tools.py` | Pillow 纯 Python 水印、微信压缩（WebP/AVIF→JPG ≤2MB）与 `sansheng-image` 批量/单张派发 |
| | `bgm_tools.py` | 解析主题曲生成单，调外部 `music.command` + `music.cover_command`（方向 A 无字版画封面），写 `_music-manifest.json` 并插 `AUDIO-CARD` |
| | `podcast_tools.py` | 双主持播客双引擎（`notebooklm-py` 无头 / `drama3` 外部命令），强制 `64k Mono` + `faststart`，绝不弹前台窗口 |
| | `audio_cards.py` | 公众号双音频卡（主题曲 / 播客）单一 HTML 模板与幂等插入 |
| | `music_manifest.py` | `_music-manifest.json` 校验与流媒体码率检查（`check_web_audio_delivery`） |
| 排版与预览 | `md_render.py` | 内置纯 Python Markdown → HTML 渲染器（含 `_vendor/markdown_it`） |
| | `format_layout.py` | 微信公众号 HTML 排版引擎（PART H2 / 时间线 H3 / 表格品牌化 / 导读栏 / 划重点 / 数字卡 / 步骤条 / 对比块 / 暗黑模式提醒 / 主题换皮） |
| | `preview_wrap.py` | 生成离线可点「复制到公众号」的 `preview.html` |
| | `lint_templates.py` | 校验 `templates/*.html` 与 `audio_cards.py` 色值/圆角/微信禁用 CSS |
| 发布与归档 | `draft_publish.py` | 公众号草稿箱幂等创建（`_release-attempt.json` 防重）+ `draft/get` 官方读回校验 |
| | `wechat_api.py` / `wechat_tunnel.py` | 微信公众号官方 API（原子 token 缓存、IP 白名单自动 SSH 隧道） |
| | `handoff.py` | 导出纯 JSON `publish-manifest.json`（schema v4）与浅层素材包，供 `sansheng-distribute` 消费 |
| | `works_registry.py` | 作品库 `works.yaml` 读写与原子更新 |
| | `render_articles_md.py` / `render_works_dashboard.py` / `generate_recommend_html.py` | 派生 `articles.md`、离线作品看板与文末强相关推荐 HTML |
| | `physical_archive.py` | 完结文章 SHA-256 核验与永久物理归档 |
| | `tweet_evidence.py` | 推文原文与截图取证工具（按需调用） |
