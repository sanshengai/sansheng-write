# 配图与排版

## 先看文段作用与已有材料

```bash
W="$SKILL/scripts/write.py"
python3 "$W" plan --dir "$D"
```

D 是本篇目录。plan 只读源稿、作者配置、作品库和本地素材，不调用生成服务。先看 reading 的开篇、连续正文与[文段意图](layout.md#从正文开始)，再按 missing 补齐已决定要用却缺失的内容。review 留给创作者判断，candidates 只供选择，disabled 记录本篇关闭项。素材未定也能预览，未完成的明确要求不能交接。

作者的 brand.yaml 可设 production.defaults 和 production.modes.share 等模式偏好。essay 侧重观察，share 看实际使用，tutorial 看步骤，news 讲时效。visual.stylebook、visual.brief 管画风，本稿 visual 可覆盖。先看这篇需要什么，再决定标题层级、光线、画面重心和构图。封面看小图辨识度和原图层次，文内海报选具体场景，歌封和视频海报另定用途。

作者配置先取 production.defaults，再按 production.modes 的本篇模式覆盖。其中 prefer 是作者的交付约定。plan 和 check 列出缺项并返回 2，render 和预览仍展示进度，handoff 和 draft 等补齐后才能继续。auto 按已有材料处理。没有作者约定时沿用原流程。

article-meta.yaml 的 components 控制本篇制作。true 明确要有，false 关闭，空值沿用作者设置。旧稿 music_enabled、podcast_enabled 仍生效，单篇 components 优先。关掉一个项目、改为 auto 或全部关闭都不能免除作者约定。作者本人决定例外时，在本篇逐项记录本人决定、日期、原话 quote 与具体原因 reason。日期不得晚于北京时间当天，原话和原因去掉空白后各至少 6 个字。程序无法核实原话真伪。封面、正文图、导读图、尾图的本地文件必须能解码，例外不能放行空文件、损坏文件、失效引用或遗留媒体锚点。

```yaml
waivers:
  cover: {by: author, date: "2026-01-03", quote: "这次就用我在海边拍的那张照片", reason: "本篇选用作者亲自拍摄的海岸现场照片"}
```

普通 verify 和空白读回模板也核对约定。已入草稿箱的同版稿件可凭对应的保存重开记录读回，或由内置草稿命令按内容指纹复用同一草稿，缺项仍会在标准错误中提示。旧稿哪怕只改一个错字再交，也要补齐约定和封面回执，或由作者在本篇写明例外。

| 意图 | 字段或材料 |
|---|---|
| 封面与开场 | cover 指向上传封面。约定导读时 lead 的 line1、line2、subtitle 均须有文字，hero 优先取 lead.image 或素材里的 hero 图 |
| 层级 | H2 排为章节、H3 排为分项。约定 subtitles 时，part_subtitles 逐章填写，数量和 H2 一致且每项非空 |
| 插图、说明和收尾 | 约定 captions 时普通插图逐张填写图旁说明或替代文字。tail 可填路径或带 path、alt、caption 的映射，也能取同名 tail 图。原文已有的尾图就留原位 |
| 听读 | theme、song_cover、podcast 分别遵循约定。只有本篇需要或已有主题曲时才核对歌封的 prefer 约定。沿用原音乐清单与 dist/podcast/audio.mp3，或按下方声明 |
| 视频 | video 和 mv 按需选用。已有文件直接定位，未制作时把意图、位置及前后文交给 sansheng-video。新片按它的 brief.md、check_brief.py 和成片验收流程，取回成片与海报后再跑 plan |
| 文末 | recommend 按作品库发表日期和序号取最近三条有效正式链接，排除本篇、重复和已知异号。production.covers 可按链接指定作者目录内的图。local_recommend 可逐项指定 title、url、cover。card 取账号配置 |

指定音视频位置见[正文定位](media.md)。处理并排屏幕、音乐卡、正文重点和横竖片时按[版式交接](layout.md)核对。

## 封面来源

当作者约定使用封面，请在 article-meta.yaml 的 `cover_record` 填稿内回执相对路径，或由作者本人按上例写 `waivers.cover`。回执按内容和当前封面的 SHA-256 核对，可以改名。计划文件和 dry-run 都不能证明成图。

- `make` 可用单图回执或 report.json。核对生成记录、像素检查通过和 final_sha256，目检仍由人完成。
- `batch` 可用 deliverables.json 中通过且已就绪的成品。用 `write.py images --plan` 调用 `raw-batch` 时自动留存带成品摘要的 `过程记录/sansheng-image-cover.json`，默认读取此路径。
- 单图 `generate` 后定尺、加品牌标，使用下列派生 JSON。将 files 各值换成对应实物的完整 SHA-256，文件名均相对稿件目录。保留生成日志原文和同名原图，定尺输出须和加标输入摘要相同，末步输出须为本篇 cover。品牌标也要随稿留存。

```json
{
  "source": "sansheng-image", "derived": true, "receipt": "过程记录/generate.log",
  "files": {
    "过程记录/generate.log": "日志摘要", "过程记录/raw.png": "原图摘要",
    "过程记录/sized.png": "定尺图摘要", "素材/logo.png": "品牌标摘要",
    "素材/cover.jpg": "成品摘要"
  },
  "steps": [
    {"op":"resize", "input":"过程记录/raw.png", "output":"过程记录/sized.png"},
    {"op":"brand", "input":"过程记录/sized.png", "logo":"素材/logo.png", "output":"素材/cover.jpg"}
  ]
}
```

## 配图

先问这张图替读者省了什么。能用真实截图和官方原图就不画。氛围图少而好，不为凑数。封面默认 `2.35:1`，正文图按内容选比例，手机上要看得清。

需要生成时，按手里有什么选一条路：

- **只有想法**（要讲什么、想要什么风格）：交给 `sansheng-image`，由它选画风、组织版式、检查文字。成图放进 `素材/`。
- **已有写好的提示词**：写成计划文件，由本 Skill 转交出图。

  ```bash
  python3 "$SKILL/scripts/write.py" images --plan plan.json --dir <文章目录>
  ```

  ```json
  [
    {"id": "cover", "prompt": "……", "out": "素材/cover.png", "aspect": "2.35:1"},
    {"id": "fig1",  "prompt": "……", "out": "素材/fig1.png",  "aspect": "3:4"}
  ]
  ```

  作者在 visual.directions 下按 role（省略时取 id）配置封面、海报、尾图等方向。只把对应方向附在提示词里。本篇同名设置优先，单个任务设 use_direction 为 false 保持原提示词。

  先加 `--dry-run` 可看到将要执行的命令。用哪家服务、是否批量、额度用完怎么办，都由 `sansheng-image` 的配置决定。

- **宿主自带生图工具**：简单插图可直接用，存进 `素材/`。

只在确需转格式、水印或处理图片时执行。已经验收的图直接使用。

```bash
python3 "$SKILL/scripts/write.py" images --compress --dir <文章目录>
```

它转换微信不支持的格式、加品牌水印并压缩。扩展名变了会同步改正文引用，原图留在 `过程记录/原图/`，重复运行不会重复加水印。封面不加水印。不想要水印加 `--no-watermark`。

## 排版

```bash
python3 "$SKILL/scripts/write.py" render --dir <文章目录>
```

得到 `定稿.html`（交草稿用）和 `preview.html`（图文可复制，音视频在原位用本地播放器预览）。看一遍预览再交付，重点看手机宽度下的表格、图片和卡片。

### 可用组件

普通 Markdown 已经能排出完整文章。组件在确实帮读者看懂时才用。

| 想要 | 这样写 |
|---|---|
| 导读栏 | `article-meta.yaml` 的 `lead` 填 `line1`、`line2`、`subtitle`，可另填 `tags` |
| 章节副标题 | `article-meta.yaml` 的 `part_subtitles`，数量与 H2 一致 |
| 主题色短语 | `<mark>词</mark>`，次色用 `<mark class="2">词</mark>` |
| 划重点 | `> **划重点**`，下面接列表 |
| 强调段 | 普通引用块 `>` |
| 金句 | 引用块末尾写 `-- 出处` |
| 深读、信息来源 | 复制 `templates/deep-read-section.html`、`templates/sources-section.html` 填写 |

数字卡、步骤条和左右对比用注释指令，单独成行：

```html
<!-- stat: 300|美元|赠送额度 ; 90|天|有效期 -->
<!-- steps: 注册 || 创建密钥 || 调用 -->
<!-- compare: 旧做法|手动复制 || 新做法|一键完成 -->
```

核对开头、分节、图与图注、每一处媒体前后文及收尾。媒体预览只代表本地文件，交付走[分发交接](publish.md)。

改品牌配色和圆角见 [design-tokens.md](design-tokens.md)。
