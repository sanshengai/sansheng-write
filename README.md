# sansheng-write · 强模型时代的中文长文写作与出版引擎（v4.0）

> **把「写得像你自己」还给大模型与真实语料，把「绝不出错的排版、音视频、草稿回读与归档」交给确定性 Python 工具。**

**中文** | [English](./README_EN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Stars](https://img.shields.io/github/stars/sanshengai/sansheng-write?style=flat)](../../stargazers)
[![Last commit](https://img.shields.io/github/last-commit/sanshengai/sansheng-write)](../../commits/main)

---

## v4.0 的核心立场：为什么删掉 90% 的旧规则？

前代（v1--v3）诞生于模型能力较弱的年代，堆出了 50 份参考手册、词性比例门、句长配额、套话黑名单和第三方博主模仿手册。实测证明，当底层模型进化到现代强模型后，过密的机械禁令反而制造出「二代 AI 味」-- 免责声明泛滥、句式拘谨、千篇一律的模板腔。

v4.0 彻底重构为**「薄写作层 + 硬工程层」**：

1. **写作层极薄、高自由度**：废除违禁词黑名单、词性/加粗密度门与第三方博主模仿；用作者自己的 3--5 段原声锚点（`voice-anchors.md`）+ 真实素材输入 + 反防御写作原则（直说判断，不堆「仅供参考/各有优劣」垫话）+ 独立冷读三问，让好模型自然写出你的声音。
2. **四种文体模式按需轻重**：`essay`（随笔/观察，标题与修辞完全自由，默认配主题曲）、`share`（体验/分享，真实截图优先）、`tutorial`（实操教程，可复现命令与截图优先）、`news`（资讯快评，官方信源与核心变化优先）。
3. **工程层硬且纯 Python**：零 Node.js、零 `node_modules`、零隐式状态机。纯 Python 渲染微信公众号 HTML、生成一键「复制到公众号」的离线 `preview.html`、Pillow 水印与压缩、幂等创建公众号草稿箱并官方 `draft/get` 读回、导出纯 JSON `publish-manifest.json` 交给下游多平台分发 Skill（如 `sansheng-distribute`）。

---

## 整条工作流一览

```
选题与真实素材 → 1 页大纲 + 标题候选（按文体模式）→ 正文（读原声锚点，零禁词束缚）
   → 冷读三问改稿（找空段、找防御废话、找脱轨腔调）
   → 确定性事故检查（write.py check）
   → 配图 / 主题曲 / 播客（可选，全按需）
   → 微信 HTML 排版 + 一键复制预览（write.py render）
   → 幂等推送公众号草稿箱 + draft/get 读回（write.py draft）
   → 导出 publish-manifest.json 交给多平台分发（write.py handoff）
   → 作品入库 / 录入正式链接 / 网站同步 / 物理归档（archive / finalize / physical-archive）
```

---

## 排版组件与微信兼容

所有排版组件均由纯 Python `format_layout.py` + `templates/` 渲染，自动跟随你 `brand.yaml` 里的主题色换皮，并内置微信暗黑模式兼容提醒（检测 `linear-gradient` 反色风险）：

| 组件 | 用途 |
|---|---|
| 导读栏 | 文首一句话卡片；存在 `素材/hero.png` 时左右分栏，缺图自动退化为全宽导读卡（不强制生图） |
| PART 编号 H2 / 时间线 H3 | 清晰章节层级，自动编号 |
| 划重点卡 / 金句卡 / 提示块 | 左竖条 + 浅色底，暗黑模式安全 |
| 数字卡 / 步骤条 / 对比块 | 通过 HTML 注释指令触发，手机端稳健渲染 |
| 表格品牌化 | 自动列宽计算、2 列术语转卡片、多列支持手机横滑 |
| 主题曲 / 播客音频卡 | 微信原生占位卡，统一文末顺序 |
| 继续往下读 / 信息来源 / 关注卡 | 按作品库自动匹配相关旧文，文末转化闭环 |

运行 `python3 scripts/write.py render <文章目录>` 后，除了生成微信专用 `定稿.html`，还会同时输出 `preview.html` -- 浏览器打开可直接预览并点击「复制到公众号」按钮粘贴到微信后台。

---

## 极简依赖与三档路径

v4.0 **不再需要 Node.js、bun 或 `npm install`**，仅需 Python 3.10+：

```bash
pip install pyyaml pillow
python3 scripts/setup_check.py    # 体检当前可用档位
```

| 档位 | 需要什么 | 能跑什么 |
|---|---|---|
| ① 写作与排版 | `Python 3.10+`、`PyYAML` | 完整写作方法论、事故防泄底检查、Markdown→微信 HTML、`preview.html` 一键复制、作品台账 |
| ② 配图与草稿箱 | 再加 `Pillow` + 微信 `appid/secret`（存 `~/.config/sansheng-write/wechat.env`，权限 600） | 水印与微信压缩、`sansheng-image` 批量（≥4 自动 Batch 5 折）/单张派发、幂等建草稿 + `draft/get` 官方读回 |
| ③ 音频与扩展（全可选） | `ffmpeg` + 自备外部音乐/封面/播客/网站命令 | 主题曲 + 方向 A 无字版画封面、双引擎播客（`notebooklm-py` 无头或 Drama 3，强制 64k 单声道）、独立网站一键同步 |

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

常用统一命令（全部无状态，随时可重跑）：

```bash
python3 scripts/write.py new "文章标题" --mode essay    # 新建文章骨架
python3 scripts/write.py check <文章目录>               # 只查出版事故，零文风干预
python3 scripts/write.py images <文章目录> --compress   # 压缩/水印（或 --plan 派发 sansheng-image）
python3 scripts/write.py bgm <文章目录>                 # 调外部命令出主题曲与版画封面（或 --mp3 手工接入）
python3 scripts/write.py podcast <文章目录>             # 无头生成 64k 单声道双主持播客
python3 scripts/write.py render <文章目录>              # 生成 微信 HTML + preview.html
python3 scripts/write.py draft <文章目录>               # 幂等推送公众号草稿箱 + draft/get 读回
python3 scripts/write.py handoff <文章目录>             # 导出 publish-manifest.json 给多平台分发
python3 scripts/write.py archive --dir <文章目录>               # 写入作品台账 works.yaml
python3 scripts/write.py finalize <正式链接> --dir <文章目录>   # 录入正式链接并可选同步网站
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

本 Skill 专注「写好中文长文 + 做好微信排版/音视频 + 稳妥交公众号草稿箱与归档」。
小红书图文、微博与 X（Twitter）长文分发由独立的 `sansheng-distribute` Skill 承接 -- 两者之间仅通过中性的 `publish-manifest.json`（schema v4）通信，无任何跨仓私有导入耦合。

---

## 致谢与灵感来源

v4.0 的「薄写作层 + 反防御写作 + 硬出版工程」架构吸收了开源社区诸多优秀实践：

- [blader/humanizer](https://github.com/blader/humanizer) 与 [hardikpandya/stop-slop](https://github.com/hardikpandya/stop-slop) -- 识别结构性 AI 腔与空洞修辞
- [Adkid-Zephyr/anti-defensive-writing-Skill](https://github.com/Adkid-Zephyr/anti-defensive-writing-Skill) -- 反防御写作（先删免责垫话，再用实证立论）
- [Gracker/gracker-writing](https://github.com/Gracker/gracker-writing) -- 高自由度编辑心法与冷读自检
- [isjiamu/gzh-design-skill](https://github.com/isjiamu/gzh-design-skill) -- 微信公众号暗黑模式兼容与离线一键复制预览
- [teng-lin/notebooklm-py](https://github.com/teng-lin/notebooklm-py) -- 无头 NotebookLM 播客自动化
- [JimLiu/baoyu-skills](https://github.com/JimLiu/baoyu-skills) -- 早期公众号工程链路启发

---

## License

[MIT](./LICENSE)
