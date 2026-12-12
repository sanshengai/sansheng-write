---
name: sansheng-write
description: 写、改、润色或排版中文长文与公众号文章，交付微信草稿箱、官网发布与跨平台交接包。普通短回复、代码文档、晨报或视频制作不触发。
metadata:
  version: "4.0.1"
allowed-tools: [Bash, Read, Write, Edit, Glob, Grep, WebSearch, WebFetch, Agent, TodoWrite]
---

# 中文长文写作与公众号交付引擎

面向强模型时代的轻核硬链写作系统：**把思考与表达的自由还给大模型和作者本人，把排版、媒体、微信接口与防泄底校验交给确定性脚本。**

> 运行要求 Python 3.10+（零 Node 依赖）。配图默认委派同级 `sansheng-image`，社媒多平台分发（小红书 / 微博 / X / 微信原生音视频补全）默认委派同级 `sansheng-distribute`。

## 自由度边界（核心设计原则）

- **高自由度（写作、选材、结构、标题、语感）**：只读 profile 的 `context.md` 与 `voice-anchors.md`（精选 5--8 段作者原声）以及本篇一手素材。不用禁用词表、句式配额或机械模板捆住模型；按内容自然决定节奏与篇幅。
- **中自由度（配图策划、音频生成单、朋友圈文案）**：贴合文章模式与作者偏好，不硬凑数量。
- **低自由度（确定性工程链）**：草稿防泄底扫描、Markdown 排版与深色模式校验、图片水印压缩、微信草稿幂等上传与官方读回、作品库登记与官网发布，统一走 `scripts/write.py`，不靠人肉拼装。

## 先选路径与文章模式

| 本轮要什么 | 怎么做 | 按需读取 |
|---|---|---|
| 新文章（选题 / 大纲 / 正文） | 先拿作者真实起点与一手素材 → 按模式写稿 → 干净冷读与事实核验 | [editorial.md](references/editorial.md)、[review.md](references/review.md) |
| 局部改稿 / 润色 / 去 AI 味 | 只修范围内真问题，不破坏作者原声与事实强度 | [review.md](references/review.md) |
| 定稿后制作（配图 / 音乐 / 播客 / 排版） | `write.py check` → 配图/音频（按模式可选）→ `write.py render` | [production.md](references/production.md) |
| 交草稿 / 跨平台分发 / 正式发表收尾 | `write.py draft` 或 `write.py handoff`；核对本人本篇的收尾授权后 `write.py finalize` | [publish.md](references/publish.md) |

### 四种可调整的参考模式。只在相应制作阶段读取作者偏好。结构、图量和音乐随交付目标调整，局部改字不启动制作。

| 模式 | 典型题材 | 标题与结构 | 视觉默认 | 主题曲 & 播客 |
|---|---|---|---|---|
| `essay` | 随笔、个人复盘、行业洞察、人物与书房 | 标题全自由，作者定即可；允许从真实处境起笔 | 封面 + 少量高质感图/真实截图 | 主题曲默认开，播客按需 |
| `share` | 自研工具、产品、开源项目、好物安利 | 第一屏亮成果与入口，不拿内部返工/门禁当卖点 | **真实截图为主** + 封面 | 可选（不强绑） |
| `tutorial` | 实操教程、配置排错、工具上手 | 结果先行、步骤可复制、附真实报错与回滚 | **步骤截图为主** + 封面 | 默认关（可选） |
| `news` | 新模型发布、行业大事件速评 | 先交代有出处的事实，比较多个对象时可用表；自然交代出处，禁法务免责腔 | **官方原图 + 网友截图** | 默认关（抢时效） |

## 常用 CLI（`scripts/write.py`，无状态幂等）

所有命令支持 `--dir <文章目录>`（默认当前目录）：

```bash
python3 "$SKILL/scripts/write.py" new "<选题名>" --mode essay|share|tutorial|news
python3 "$SKILL/scripts/write.py" check                  # 防泄底与结构硬检（零文风干预）
python3 "$SKILL/scripts/write.py" images --plan ...      # 委派 sansheng-image（>=4 张走 Batch 5 折）或纯 Python 水印压缩
python3 "$SKILL/scripts/write.py" bgm                    # 按 profile music.command 生成主题曲与方向 A 封面
python3 "$SKILL/scripts/write.py" podcast                # notebooklm-py 无弹窗或 drama3 生成 64k 单声道播客
python3 "$SKILL/scripts/write.py" render                 # 排版微信 HTML + 一键复制预览页 preview.html
python3 "$SKILL/scripts/write.py" draft                  # 微信草稿箱幂等创建 + 官方 draft/get 读回
python3 "$SKILL/scripts/write.py" handoff                # 导出中立 publish-manifest.json 交给 sansheng-distribute
python3 "$SKILL/scripts/write.py" finalize <永久链接>    # 作品库登记 + 音频上云 + 官网上线 + 朋友圈文案基线
python3 "$SKILL/scripts/write.py" physical-archive       # SHA-256 复验搬运到永久归档目录
```

## 不可妥协的底线

1. **真实性**：绝不编造数字、日期、版本、引语或第一人称经历；缺事实就去搜，搜不到就删或明确说不知道。
2. **授权与读回**：交草稿须有草稿授权和官方读回，失败复用 `_release-attempt.json`，原创、赞赏和正式发表由作者完成。收尾先核本人账号、文章目录、标题或标识、永久链接和本轮意图。`finalize` 可触发归档、音频上传和官网发布，仅执行已获授权的范围。参考链接、他人文章或归属不明时不触发写入。
3. **标点**：作者正文按配置统一，默认用 `--`。原文引语和代码保留原貌，作者批注不混入成稿。
4. **未启用即静默**：主题曲、播客、社媒分发与官网同步均为可选模块；profile 未配置时静默跳过，不在输出中制造噪声。
