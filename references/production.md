# 定稿后制作：配图、排版、主题曲与播客

> 本阶段以低自由度确定性工具为主。所有模块均按文章模式与 profile 配置按需启用，未启用即静默。

## 一、配图（双轨生图 + 委派 `sansheng-image`）

`sansheng-write` 不再自带独立生图引擎或重型状态机；正文视觉优先用**真实截图与官方原图**，需要 AI 生成封面或解释插图时按以下双轨分工：

1. **批量 / 高密中文 / 特殊画幅（默认主线）**：
   - `2.35:1` 公众号封面、高密度中文信息图、透明底 PNG、或整篇 **>= 4 张**生图，统一经 `sansheng-image`（`sb.py make` / `sb.py raw-batch`）走官方 OpenAI `gpt-image-2.6` 产线，>= 4 张自动触发 **OpenAI Batch API 5 折**。
   - 快捷入口：`python3 "$SKILL/scripts/write.py" images --plan <plan.json> --dir <文章目录>`（>= 4 张自动调 `sb.py raw-batch`，1--3 张调 `sb.py raw-generate`）。
2. **宿主内置免费轨道（Antigravity 等支持时）**：
   - 单张/少量无字或少字插画、常规比例（`1:1 / 3:4 / 4:3 / 16:9 / 9:16`）可直接使用宿主内置生图工具（输出 JPG/PNG 均可，无需强制 PNG），产出落进 `<文章目录>/素材/` 即可。
3. **水印与压缩（纯 Python Pillow，零 Node 依赖）**：
   ```bash
   python3 "$SKILL/scripts/write.py" images --brand-only --dir <文章目录>
   ```
   自动将 `.webp`/`.avif` 转为微信兼容 PNG/JPG、叠加 profile 品牌水印（跳过白名单/二维码）并压缩到微信上传预算内（<= 1 MB）。
4. **不再强制 `hero.png`**：公众号已有 `2.35:1` 封面，正文第一屏直接用真实截图或首张正文图破墙，不再多画一张 `hero.png`。

## 二、排版与一键预览

1. **Markdown 组件语法（按需使用，不强塞）**：
   - 导读：在 `article-meta.yaml` 填 `lead.line1 / line2 / subtitle / tags`；
   - H2 / H3：只写纯标题，不手写编号（自动转 PART 编号与时间线样式）；
   - 重点标绿：`<mark>核心词</mark>`；
   - 划重点卡：`> **划重点**` + 列表；普通引用块 `>` 转重点段强调卡；末尾带 `-- 出处` 转金句卡；
   - 文末深读 / 信息来源：使用 `templates/deep-read-section.html` 与 `templates/sources-section.html` 标记块（`news` / `share` 等无需硬塞所有块）。
2. **一键排版 + 微信深色模式校验 + 本地预览页**：
   ```bash
   python3 "$SKILL/scripts/write.py" render --dir <文章目录>
   ```
   产出：
   - `定稿.html`：纯内联样式、微信兼容的品牌 HTML（自动检测深色模式易发脏渐变背景并给出提示）；
   - `preview.html`：带右上角**「一键复制到公众号」**按钮的本地预览页，浏览器核验版式后可直接复制兜底粘贴。

## 三、主题曲与封面（按模式可选）

`essay` 模式默认启用，`share` / `tutorial` / `news` 按需。

1. 写好 `<文章目录>/MiniMax-主题曲生成单.md`（参考 `templates/minimax-music-brief.template.md`，含歌名、风格提示词、歌词、方向 A 封面单一静物意象与色域）。
2. 运行：
   ```bash
   python3 "$SKILL/scripts/write.py" bgm --dir <文章目录>
   ```
   - 若 profile 配置了 `music.command`（如 Colab L4 MiniMax-Music3），自动出歌、写 `_music-manifest.json` 并在 `定稿.md` 幂等写入主题曲卡；
   - 若 profile 配置了 `music.cover_command`（如 `music_steward.py generate-cover`），同步按**方向 A（编辑版画纸感无字 1:1）**生成 `音乐封面.png`；
   - 未配置外部命令时，交付生成单等待作者提供 MP3，收到后执行 `write.py bgm --mp3 <路径>` 接入。

## 四、文章播客（双引擎可选，严格 64k 单声道）

支持两种引擎（均禁止自动弹出前台浏览器抢焦点）：

1. **`notebooklm`（默认，基于 `notebooklm-py`）**：后台检查认证（`notebooklm auth check --test --json`，凭证失效即停止并提示刷新，不弹前台窗口）→ 异步生成双人对谈音频 → 转码为合规 `64k 单声道`（MP3 供微信上传 + `.m4a` faststart 供官网 COS 播放）→ 写入播客卡。
2. **`drama3`（可选开源替代，基于 `sandy-colab-gpu`）**：先由写作模型将正文改写为自然双人对谈剧本（`dist/podcast/script.json`），再运行 `write.py podcast --engine drama3` 交 Colab GPU 合成，完全不依赖 Google 登录态。

若 profile 配置了 `music.cover_command` 且 `cover_stages` 含 `podcast_cover`，播客封面自动沿用同一套方向 A 无字版画风格，保持全篇视觉统一。
