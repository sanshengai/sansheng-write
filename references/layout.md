# 交接版式

## 从正文开始

`plan --reading` 只看正文，普通 `plan` 已含这份结果。opening 给出开篇位置，units 按源稿标行、段落类别、原词和材料，plain_runs 定位连续普通文字。含强调的长段仍会拆开统计前后文字。这些位置提醒通读，语义与阅读疲劳由作者判断。作者目录可在 brand.yaml 的 production.layout 设置偏好。单篇用 article-meta.yaml 的 layout 覆盖，false 关闭偏好。

有交接需要时，用原文、行号或媒体标识把起止位置与作用连起来。正文实际标记和素材决定显示效果，choice 仅解释作者考虑。锚点有歧义时重选。平实短讯可以不填。

```yaml
layout:
  reading_review: true
  intents:
    - at: 潮水退了
      through: 站到岸边
      purpose: 让读者对照潮位，知道从哪里上岸
      choice: 先用短段交代动作，随后放同一地点的对照照片
```

在原句上用 `**加粗**` 或 `<mark>词句</mark>` 选主题色。render 报告实际定位和待核行。交接单 layout.reading 保留意图、图注、摘要、标记及 rendered 定位。自定义组件可能重排文字，定位不了就对实物。封面看主次与实际裁切。独立海报若有入口码，核对手机宽度和压缩后的解码目标。

## 音乐和并排截图

theme_card 选 native 只保留一枚原生主题曲卡。移稿时连旧框一起处理。framed 仍支持把播放器放在框内。无需配乐就关 theme 并移除对应位置，播客与 MV 分开决定。

```yaml
layout:
  theme_card: native
  device_fit: equal_height
  device_groups:
    素材/对照.png: [原屏/甲.png, 素材/乙副本.png]
  device_sources:
    原屏/甲.png: {kind: device, size: [1170, 2532], sha256: 填采集时摘要, record: 采集单甲}
    素材/乙副本.png: {origin: 原屏/乙.png, kind: emulator, size: [900, 1600], sha256: 填采集时摘要, record: 采集单乙}
```

- 文件相对本稿目录。kind 可选 device、emulator、browser、unknown。查采集日志和原文件，记录实际屏内宽高、原件 SHA-256 和可回查编号。启动配置、文件名和中间图自己的摘要无法证明原始比例。缺记录保留待核。程序能核对提供的尺寸和文件，不能鉴定设备身份。
- 用 `images --devices` 合成正文已引用的新 PNG。有 origin 时从原件取像素，核对副本比例。等高按最矮屏缩放，其余差异留给宽度和间距。默认 original 保留各屏像素尺寸。看原色、独立边框、浅深底与手机可读性，太小就拆组。旧拼图可填空列表或用 device_alt_prefixes 识别。
- 交接单 geometry 记录采集依据、母版与缩图。upload.projected 是按缩图尺寸计算的参考位置。读回时逐屏量实际内容，排除壳、边框和留白。

## 核对已有记录

先完成 handoff。以下命令只读本地文件。空白模板另存新路径，避免覆盖实测记录。

```sh
python3 "$W" verify --dir "$D" --wechat-account "$ACCOUNT" --readback-template
python3 "$W" verify --dir "$D" --wechat-account "$ACCOUNT" --readback "$FILE"
```

只把同一交接单真实重开后的证据绑定 spec_sha256。填 reopened 和实际环境 environment，保留缺项为空。每种宽度或客户端单独一行。结果分通过、待核、未通过，后两类返回非零。旧式记录只核旧范围。平台操作需另获授权。

| 有什么材料 | 如何填 |
|---|---|
| 正文 | 各端 blocks 按页面次序取实际内容，每个意义单元一项。填 text 和实测 marks（text、color），或直接给该段 html 片段。原生节点、图片、层级和其他结构另核 visual_match。需要定位时附源行 line 和实测次序 order。intent_review 按文段核读者能否看到预期信息。 |
| 并排图 | groups 按成图路径记录。derived 填平台派生图中的各屏宽高，如 `[[90,195],[108,192]]`。display 同样填写页面各屏实际 CSS 宽高。另核身份、可读性、外底与圆角。 |
| 歌曲 | 记录实际原生卡数、空框数、样式和身份。 |

## 视频逐条量画面

源比例按 ffprobe 的像素比例、显示比例和旋转计算。读不到时可用已核实的 display_ratio，未知保留待核。网页、编辑器静态、桌面弹窗、手机微信正文和手机全屏独立记录，未测实机留空。

- videos 按位置填写实际入口 upload，例如本地上传后从素材库插入。看到上传表单不等于已使用。source 和 transcode 对同帧记录 time（秒）与 bars（左、右、上、下），转码另填实际显示宽高 display。内置黑边要回看原构图，缺同帧材料不推断哪个环节造成。
- views 对照身份和封面。frame 量原生框，排除独立控制栏。poster 量静帧所在区域，另记录适配、是否裁切和身份。picture 是播放区，visible 是可见内容，decoded 是实际解码尺寸。宽高均用数组。播放黑边与播放区使用同一套单位。解码正常、能跳播或存储比例正确，都不能证明显示正确。测量结论仅适用于当次环境，任何加工或重新上传先确认授权。
