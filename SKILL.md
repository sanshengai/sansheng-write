---
name: sansheng-write
description: 写、改、润色或排版中文长文与公众号文章，创作或拆解小红书笔记，也处理文章的标题、配图、主题曲、播客和朋友圈转发语，交付微信草稿箱、官网发布与跨平台交接包。普通短回复、代码文档、晨报或视频制作不触发。
metadata:
  version: "5.4.0"
allowed-tools: [Bash, Read, Write, Edit, Glob, Grep, WebSearch, WebFetch, Agent, TodoWrite]
---

# 中文长文与公众号

只做本次委托的部分。当前指令优先，其次是本篇明确设置、作者偏好和通用做法。文章写到意思说完为止。保留原话、引语、代码和界面文字。批注只用于改稿，事实、数字和亲历须能核对。

| 本次需要 | 开工方式 |
|---|---|
| 小红书单篇、一文多题、视频选段 | 按[笔记计划](references/xhs.md)选择一个问题、依据与练习，用 xhs 单独交接，跳过公众号流程 |
| 只改标题、开头或一句话 | 读原话和相关段落，直接交付局部结果。只有需要模仿作者语气才取原声样本 |
| 新文或大纲 | 读 [写作](references/editorial.md) 和作者的 context.md、voice-anchors.md。先理清各段作用和读者看到的证据，用 new 建稿 |
| 改稿或核事实 | 读 [审稿](references/review.md)，保留未授权改动的部分 |
| 制作图文、封面或接入视频 | 写稿后、出图前先跑 plan，按 [制作](references/production.md) 核对约定、补齐缺项，render 后看预览。只改主题样式读 [设计参数](references/design-tokens.md) |
| 计划含主题曲、歌封或播客 | 按 [音频](references/audio.md) 逐项落实作者约定，例外由作者本人决定并记入本篇 waivers |
| 草稿、分发、发表后收尾或转发语 | 只读 [交付](references/publish.md) 对应小节。用 verify 核对本地交接，保存重开后另核[实际版式](references/layout.md) |

命令入口为 `python3 "$SKILL/scripts/write.py" <命令> --help`。作者目录由 SANSHENG_WRITE_PROFILE_DIR 指定，找不到时运行 scripts/setup_check.py。可编辑源为定稿.md 与 article-meta.yaml。改动后重新渲染，保留源稿中的文字、图片和媒体位置。

写稿、提交草稿、正式发表分别授权。只在确认本人文章与收尾授权后执行 finalize。发布以平台读回为准，结果不明先核对。任何外部生成先确认授权与费用。
