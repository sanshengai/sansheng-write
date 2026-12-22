---
name: sansheng-write
description: 写、改、润色或排版中文长文与公众号文章，也处理文章的标题、配图、主题曲、播客和朋友圈转发语，交付微信草稿箱、官网发布与跨平台交接包。普通短回复、代码文档、晨报或视频制作不触发。
metadata:
  version: "4.0.2"
allowed-tools: [Bash, Read, Write, Edit, Glob, Grep, WebSearch, WebFetch, Agent, TodoWrite]
---

# 中文长文写作与公众号交付

写什么、怎么写由你和作者判断；排版、图片处理、草稿上传和归档由脚本保证。本页足够开工，其余资料用到哪一步再读哪一页。

## 按这次要的东西走

只做用户要的那一段。改一句话不启动配图，要一条转发语不启动整篇写作。

| 用户要什么 | 读这一页 | 做到什么算完 |
|---|---|---|
| 新文章、大纲、标题、换开头 | [editorial.md](references/editorial.md) | `定稿.md` 立得住，事实有出处 |
| 改稿、润色、去 AI 味、核事实 | [review.md](references/review.md) | 只动了该动的地方，说清改了什么 |
| 配图、封面、排版、预览 | [production.md](references/production.md) | `定稿.html` 与 `preview.html` 看过没问题 |
| 主题曲、文章播客 | [audio.md](references/audio.md) | 音频能播，已接进正文 |
| 交草稿、多平台交接、正式发表后收尾、转发语 | [publish.md](references/publish.md) | 有官方读回，或交接单通过检查 |
| 改配色、圆角、模板 | [design-tokens.md](references/design-tokens.md) | 预览里看到新样式 |

动笔或改稿前，先读作者 profile 里的 `context.md`（我是谁、写给谁、有哪些习惯）和 `voice-anchors.md`（作者原声）。位置由 `SANSHENG_WRITE_PROFILE_DIR` 指定，不确定就运行 `scripts/setup_check.py`，它会打印出来。作者写在 profile 里的偏好优先于本 Skill 的默认做法，用户当下说的话优先于两者。

## 四种文章模式

模式决定默认投入，不规定写法。拿不准时按读者打开文章想得到什么来选。

| 模式 | 适合 | 默认制作 |
|---|---|---|
| `essay` | 随笔、复盘、观察、人物 | 封面加少量图，配主题曲 |
| `share` | 工具、产品、开源项目、好物 | 封面加真实截图 |
| `tutorial` | 教程、配置、排错 | 封面加步骤截图 |
| `news` | 新发布、行业事件 | 封面加官方原图，抢时效 |

## 命令

`SKILL` 指本文件所在目录。命令都可以单独重跑，用 `--dir <文章目录>` 指定文章，参数看 `<命令> --help`。

```bash
W="$SKILL/scripts/write.py"
python3 "$W" new "<选题>" --mode essay   # 建文章目录
python3 "$W" check                       # 查出版事故，--fix 顺手归一标点
python3 "$W" images                      # 出图，或处理现有图片
python3 "$W" bgm                         # 主题曲
python3 "$W" podcast                     # 文章播客
python3 "$W" render                      # 排版并生成预览页
python3 "$W" draft                       # 建公众号草稿并读回
python3 "$W" handoff                     # 导出给分发 Skill 的交接包
python3 "$W" archive                     # 登记作品库
python3 "$W" finalize "<正式链接>"        # 正式发表后的收尾
python3 "$W" physical-archive            # 校验后搬到永久归档目录
```

改过 `定稿.md` 就重新 `render`。`draft` 和 `handoff` 会拒绝过期的排版。

## 与其他 Skill 的分工

对方没安装时，写作、排版和草稿照常可用。

- **`sansheng-image`** 决定画风、版式、生图服务和费用。本 Skill 只交代这张图要讲什么、放在哪、什么比例。
- **`sansheng-distribute`** 负责小红书、微博、X，以及公众号编辑器里的原生音视频。本 Skill 用 `handoff` 交接，不代它登录或发布。
- 作曲、配音和网站发布由 profile 里配置的命令完成，没配置就跳过，不必向用户报告缺失。
- 系列课程、晨报、视频各有自己的 Skill。它们可以调用这里的检查、排版和草稿命令，内容规则以它们自己的为准。

## 底线

1. **不编造**：数字、日期、版本、引语和作者的亲身经历都要有来源。查不到就删掉，或写明不知道。
2. **不越权**：写稿、交草稿、正式发表是三次不同的授权。原创声明、赞赏和正式发表由作者本人点。`finalize` 会写作品库、上传音频并更新官网，只在确认是作者本人的这一篇、并且作者要求收尾时运行。随手贴来的参考链接不算。
3. **不谎报**：草稿以官方读回为准。提交结果不明时先去草稿箱核对，不要重复提交。
4. **保留原貌**：引语、代码和界面原文照录。作者写在 `「」` 里的批注按意思执行，不写进正文。
