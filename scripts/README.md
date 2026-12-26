# scripts/ 模块索引

给维护者看的。使用时只需要 `write.py`，参数见 `write.py <命令> --help`。纯 Python 3.10+，每步可单独重跑。

## 统一入口

- `write.py` -- 统一命令行入口，串联所有子命令：`new`、`plan`、`check`、`images`、`bgm`、`podcast`、`render`、`draft`、`handoff`、`verify`、`archive`、`finalize`、`physical-archive`。

## 按职责分组

| 分组 | 脚本 | 职责 |
|---|---|---|
| 配置与体检 | `profile_config.py` | 三层配置解析（代码 / profile / data），零硬编码个人路径 |
| | `setup_check.py` | 零 Node.js 环境体检，可选模块未配静默不打扰 |
| | `setup.py` | 交互式可选模块配置引导（music / podcast / website） |
| 防泄底与标点 | `checks.py` | 只抓出版级事故（空文件 / 占位符 / AI 追踪参数 / 缺图 / 不兼容格式 / `——` 破折号检查），**零文风干预** |
| | `normalize_cjk_punctuation.py` | 标点机械归一化（保留代码与引用，支持 `--` 破折号模式） |
| 计划 | `article_plan.py` | 作者偏好、文章覆盖、素材发现、按源稿核对位置与组件 |
| 配图与音频 | `image_tools.py` | Pillow 纯 Python 水印、微信格式转换与压缩（改名会同步正文引用，原图留存），配图计划转交 `sansheng-image` 的 `raw-batch` |
| | `bgm_tools.py` | 解析主题曲生成单，调外部 `music.command` + `music.cover_command`（方向 A 无字版画封面），写 `_music-manifest.json` 并插 `AUDIO-CARD` |
| | `podcast_tools.py` | 双主持播客：`notebooklm` 或 `nlm` 命令（可断点续跑）、`drama3` 逐句合成，成品 64k 单声道 |
| | `audio_cards.py` | 公众号双音频卡（主题曲 / 播客）单一 HTML 模板与幂等插入 |
| | `music_manifest.py` | `_music-manifest.json` 校验与流媒体码率检查（`check_web_audio_delivery`） |
| 排版与预览 | `md_render.py` | 内置纯 Python Markdown → HTML 渲染器（含 `_vendor/markdown_it`） |
| | `format_layout.py` | 微信公众号 HTML 排版引擎（PART H2 / 时间线 H3 / 表格品牌化 / 导读栏 / 划重点 / 数字卡 / 步骤条 / 对比块 / 暗黑模式提醒 / 主题换皮） |
| | `preview_wrap.py` | 生成图文可复制、媒体可本地播放的 `preview.html` |
| | `lint_templates.py` | 校验 `templates/*.html` 与 `audio_cards.py` 色值/圆角/微信禁用 CSS |
| 发布与归档 | `draft_publish.py` | 创建公众号草稿并用 `draft/get` 读回；`_release-attempt.json` 记录提交状态，结果不明时停下待核对 |
| | `wechat_api.py` / `wechat_tunnel.py` | 微信公众号官方 API（原子 token 缓存、IP 白名单自动 SSH 隧道） |
| | `handoff.py` | 导出 `publish-manifest.json`；`--wechat-account` 另出 `wechat-spec.json`，供分发 Skill 的 `publish.py seal` 封存 |
| | `works_registry.py` | 作品库 `works.yaml` 读写与原子更新 |
| | `render_articles_md.py` / `render_works_dashboard.py` / `generate_recommend_html.py` | 派生 `articles.md`、离线作品看板与文末强相关推荐 HTML |
| | `physical_archive.py` | 完结文章 SHA-256 核验与永久物理归档 |
| | `tweet_evidence.py` | 推文原文与截图取证工具（按需调用） |
