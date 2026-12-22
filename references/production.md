# 配图与排版

正文定下来再做这一步，否则改一段就要重来。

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

  先加 `--dry-run` 可看到将要执行的命令。用哪家服务、是否批量、额度用完怎么办，都由 `sansheng-image` 的配置决定。

- **宿主自带生图工具**：简单插图可直接用，存进 `素材/`。

图片齐了以后统一处理一次：

```bash
python3 "$SKILL/scripts/write.py" images --compress --dir <文章目录>
```

它转换微信不支持的格式、加品牌水印并压缩。扩展名变了会同步改正文引用，原图留在 `过程记录/原图/`，重复运行不会重复加水印。封面不加水印。不想要水印加 `--no-watermark`。

## 排版

```bash
python3 "$SKILL/scripts/write.py" render --dir <文章目录>
```

得到 `定稿.html`（交草稿用）和 `preview.html`（浏览器打开，带一键复制按钮）。看一遍预览再交付，重点看手机宽度下的表格、图片和卡片。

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

推荐阅读和关注卡由脚本根据作品库生成。

改品牌配色和圆角见 [design-tokens.md](design-tokens.md)。
