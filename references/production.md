# 配图与排版

## 先看文段作用与已有材料

```bash
W="$SKILL/scripts/write.py"
python3 "$W" plan --dir "$D"
```

D 是本篇目录。plan 只读源稿、作者配置、作品库和本地素材，不调用生成服务。先看 reading 的开篇、连续正文与[文段意图](layout.md#从正文开始)，再按 missing 补齐已决定要用却缺失的内容。review 留给创作者判断，candidates 只供选择，disabled 记录本篇关闭项。素材未定也能预览，未完成的明确要求不能交接。

作者的 brand.yaml 可设 production.defaults 和 production.modes.share 等模式偏好。essay 侧重观察，share 看实际使用，tutorial 看步骤，news 讲时效。visual.stylebook、visual.brief 管画风，本稿 visual 可覆盖。先看这篇需要什么，再决定标题层级、光线、画面重心和构图。封面看小图辨识度和原图层次，文内海报选具体场景，歌封和视频海报另定用途。

article-meta.yaml 的 components 按项覆盖。空值沿用偏好，auto 按已有材料，prefer 缺时交给作者判断，true 明确要有，false 关闭。components 整体设 false 就只排已有正文。旧稿 music_enabled、podcast_enabled 继续生效，单篇 components 优先。关闭自动制作不会删除已经写入正文的图文，已关闭的媒体仍有位置时先解决冲突。

| 意图 | 字段或材料 |
|---|---|
| 封面与开场 | cover 指向上传封面。lead 填开场、副题和标签，hero 优先取 lead.image 或素材里的 hero 图 |
| 层级 | H2 排为章节、H3 排为分项。subtitles 控制副题，按章填写 part_subtitles，空项可用章题自带的分隔符 |
| 插图、说明和收尾 | images、captions 按正文判断，替代文字和图旁说明分别写。tail 可填路径或带 path、alt、caption 的映射，也能取同名 tail 图。原文已有的尾图就留原位 |
| 听读 | theme、song_cover、podcast 分开选。沿用原音乐清单与 dist/podcast/audio.mp3，或按下方声明 |
| 视频 | video 和 mv 按需选用。已有文件直接定位，未制作时把意图、位置及前后文交给 sansheng-video。新片按它的 brief.md、check_brief.py 和成片验收流程，取回成片与海报后再跑 plan |
| 文末 | recommend 按作品库发表日期和序号取最近三条有效正式链接，排除本篇、重复和已知异号。production.covers 可按链接指定作者目录内的图。local_recommend 可逐项指定 title、url、cover。card 取账号配置 |

指定音视频位置见[正文定位](media.md)。处理并排屏幕、音乐卡、正文重点和横竖片时按[版式交接](layout.md)核对。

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
| 导读栏 | `article-meta.yaml` 的 `lead` 填 `line1`、`line2`、`subtitle`、`tags`，不填就没有 |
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
