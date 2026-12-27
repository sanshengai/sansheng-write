# sansheng-write · 强模型时代的中文长文写作与出版引擎

> **保留你的写作习惯，让同一份稿件贯穿排版、媒体预览、分发与核验。**

**中文** | [English](./README_EN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Stars](https://img.shields.io/github/stars/sanshengai/sansheng-write?style=flat)](../../stargazers)
[![Last commit](https://img.shields.io/github/last-commit/sanshengai/sansheng-write)](../../commits/main)

---

## 它怎么分工

**写作交给模型和你。** 没有禁用词表、句长配额或仿写手册。动笔前只读两份你自己的东西：`context.md`（你是谁、写给谁）和 `voice-anchors.md`（几段你亲笔写的文字）。参考页讲的是怎么判断，不是必须照填的格式。

**不能出错的部分交给脚本。** 排版、图片格式、草稿上传、读回核对和归档都是纯 Python 命令，每一步可以单独重跑。

**资料用到才读。** `SKILL.md` 只有一张路由表，Agent 按你这次要的东西打开一页参考：

| 你要什么 | 参考页 |
|---|---|
| 新文章、大纲、标题 | `references/editorial.md` |
| 改稿、核事实 | `references/review.md` |
| 配图、排版 | `references/production.md` |
| 文段意图、首尾操作说明、重点色、并排屏幕来源和各端画幅复核 | [版式交接](references/layout.md) |
| 主题曲、播客 | `references/audio.md` |
| 草稿、分发交接、发表后收尾、朋友圈转发语 | `references/publish.md` |
| 换配色 | `references/design-tokens.md` |

四种文章模式（`essay` 随笔、`share` 分享、`tutorial` 教程、`news` 快讯）只决定默认配多少图、要不要音乐，不规定写法。

---

## 一篇文章怎么走完

```
真实素材 → 写稿 → 通读与核实 → check 查事故
   → plan 查看已有材料 → 按需配图、主题曲、播客、视频→ render 排版与预览
   → draft 建公众号草稿并读回（或 handoff 交给分发 Skill，二选一）
   → 你在公众号后台正式发表 → finalize 登记作品库、同步网站
```

只想改一段或要一条转发语时，不会走完整流程。

---

## 排版组件与微信兼容

所有排版组件均由纯 Python `format_layout.py` + `templates/` 渲染，自动跟随你 `brand.yaml` 里的主题色换皮，并内置微信暗黑模式兼容提醒（检测 `linear-gradient` 反色风险）：

| 组件 | 用途 |
|---|---|
| 导读栏 | 文首一句话卡片，填了 `lead` 才出现；有 `素材/hero.png` 时左右分栏 |
| PART 编号 H2 / 时间线 H3 | 清晰章节层级，自动编号 |
| 划重点卡 / 金句卡 / 提示块 | 左竖条 + 浅色底，暗黑模式安全 |
| 数字卡 / 步骤条 / 对比块 | 通过 HTML 注释指令触发，手机端稳健渲染 |
| 表格品牌化 | 自动列宽计算、2 列术语转卡片、多列支持手机横滑 |
| 主题曲 / 播客音频卡 | 微信原生占位卡，统一文末顺序 |
| 继续往下读 / 信息来源 / 关注卡 | 按作品库自动匹配相关旧文，文末转化闭环 |

运行 `python3 scripts/write.py render <文章目录>` 后，除了生成微信专用 `定稿.html`，还会同时输出 `preview.html` -- 纯图文可直接复制。多媒体文章在原处预览播放器，按[制作说明](references/production.md)标注每条音视频，按[交接说明](references/publish.md)导出并核对。

---

## 依赖与三档路径

只需要 Python 3.10+，不需要 Node.js：

```bash
pip install pyyaml pillow
python3 scripts/setup_check.py    # 体检当前可用档位
```

| 档位 | 需要什么 | 能跑什么 |
|---|---|---|
| ① 写作与排版 | `Python 3.10+`、`PyYAML` | 完整写作方法论、事故防泄底检查、Markdown→微信 HTML、`preview.html` 一键复制、作品台账 |
| ② 配图与草稿箱 | 再加 `Pillow` + 微信 `appid/secret`（存 `~/.config/sansheng-write/wechat.env`，权限 600） | 水印与微信压缩、转交 `sansheng-image` 出图、建草稿并从官方接口读回核对 |
| ③ 音频与扩展（全可选） | `ffmpeg` + 自备外部音乐/封面/播客/网站命令 | 主题曲 + 方向 A 无字版画封面、播客（`notebooklm` / `nlm` 命令或 Drama 3，64k 单声道）、独立网站一键同步 |

> 可选模块未配置时完全静默，不报错也不打扰主线。需要启用时运行 `python3 scripts/setup.py`。

---

## 快速上手

```bash
# 1. 体检环境
python3 scripts/setup_check.py

# 2. 复制并填写你的个人 profile（三层分离：代码在仓里，声音与配置在你自己的目录）
cp -r profile.example ~/my-write-profile
export SANSHENG_WRITE_PROFILE_DIR=~/my-write-profile
export SANSHENG_WRITE_DATA_DIR=~/my-articles
export SANSHENG_WRITE_ARCHIVE_DIR=~/article-archive

# 3. 填入你的背景、3-5 段自己最满意的原声段落，以及公众号主题色
$EDITOR ~/my-write-profile/context.md
$EDITOR ~/my-write-profile/voice-anchors.md
$EDITOR ~/my-write-profile/brand.yaml
```

常用命令（都可以单独重跑）：

```bash
python3 scripts/write.py new "文章标题" --mode essay            # 新建文章目录
python3 scripts/write.py plan --dir <文章目录>                 # 阅读路径、材料和缺项。仅看正文可加 --reading
python3 scripts/write.py check --fix --dir <文章目录>           # 归一标点并查出版事故
python3 scripts/write.py images --compress --dir <文章目录>     # 转格式、水印、压缩（--plan 可出图）
python3 scripts/write.py bgm --dir <文章目录>                   # 主题曲与封面
python3 scripts/write.py podcast --dir <文章目录>               # 双人播客
python3 scripts/write.py render --dir <文章目录>                # 微信 HTML 与 preview.html
python3 scripts/write.py draft --dir <文章目录>                 # 公众号草稿并读回核对
python3 scripts/write.py handoff --dir <文章目录>               # 交接包，--wechat-account 另出公众号交接单
python3 scripts/write.py archive --dir <文章目录>               # 登记作品库
python3 scripts/write.py finalize <正式链接> --dir <文章目录>    # 发表后收尾
```

---

## 安装与更新

```bash
# 方式一：Claude Code 插件市场
claude plugin marketplace add sanshengai/sansheng-write
claude plugin install sansheng-write

# 方式二：clone + 软链（适用于 Claude Code / Codex / Antigravity 等兼容 Agent）
git clone https://github.com/sanshengai/sansheng-write.git
ln -s "$(pwd)/sansheng-write" ~/.claude/skills/sansheng-write
```

国内加速可将 clone 地址前缀为 `https://gh-proxy.com/https://github.com/sanshengai/sansheng-write.git`。

更新：插件市场运行 `claude plugin marketplace update && claude plugin update sansheng-write`；软链安装在仓内 `git pull`。版本变更见 [CHANGELOG.md](CHANGELOG.md)。

---

## 多平台分发边界

小红书单篇与一文多题可用 [xhs 命令](references/xhs.md) 核对来源、按篇导出离线交接单。无需社交账号。

小红书、微博、X，以及公众号编辑器里的原生音视频，由独立的 `sansheng-distribute` 承接。两边只通过文件交接：`publish-manifest.json` 提供文章与素材，`wechat-spec.json` 用于公众号草稿。没装它不影响写作、排版和内置草稿。

---

## 致谢与灵感来源

这些开源项目给了本仓启发：

- [blader/humanizer](https://github.com/blader/humanizer) 与 [hardikpandya/stop-slop](https://github.com/hardikpandya/stop-slop) -- 识别结构性 AI 腔与空洞修辞
- [Adkid-Zephyr/anti-defensive-writing-Skill](https://github.com/Adkid-Zephyr/anti-defensive-writing-Skill) -- 反防御写作（先删免责垫话，再用实证立论）
- [Gracker/gracker-writing](https://github.com/Gracker/gracker-writing) -- 高自由度编辑心法与冷读自检
- [isjiamu/gzh-design-skill](https://github.com/isjiamu/gzh-design-skill) -- 微信公众号暗黑模式兼容与离线一键复制预览
- [teng-lin/notebooklm-py](https://github.com/teng-lin/notebooklm-py) -- 无头 NotebookLM 播客自动化
- [JimLiu/baoyu-skills](https://github.com/JimLiu/baoyu-skills) -- 早期公众号工程链路启发

---

## License

[MIT](./LICENSE)
