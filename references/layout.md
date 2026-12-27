# 交接版式

按需使用以下字段。作者默认值放在品牌文件的 `production.layout`，单篇由 `article-meta.yaml` 的 `layout` 覆盖。设为 `false` 可关闭这些偏好。

```yaml
layout:
  theme_card: native
  review_emphasis: true
  device_groups:
    素材/并排.png: [原屏/甲.png, 原屏/乙.png]
    素材/旧拼图.png: []
```

## 音乐和图文

- `native` 在导读后或作者指定处只留一个主题曲位置。旧机器卡的外框随渲染移除。没有配乐就不放卡，MV 和播客各自选择。旧式 `framed` 仍支持把音频放进框内。平台只能插在外面时先改为 native 并重排，手工替换要连旧框一起处理。保留原生卡的封面和歌名。
- 用 `python3 "$W" images --devices --dir "$D"` 生成多屏 PNG。正文按普通图片引用目标文件。原屏按原像素排入整组白底，透明圆角配细轮廓。另存不同内容须换目标文件名。空列表表示已有成图。也能用 `device_alt_prefixes` 指定已有并排图的替代文字前缀。边缘取样只提示复核，避免误改屏幕中的背景。同图在浅底、深底和读者实际加载的版本各看一次。
- `plan.emphasis` 记录普通正文段落里选定的词句、行号、章节与颜色。`review_emphasis` 在重点空缺或集中时提醒作者通读，允许保留原样。按 `layout` 对照导读、章节和副题、分项、正文重点、图注、末段、名片和推荐。封面核小图主次和实际裁切。文内海报单独核构图，有入口码时在手机宽度和压缩后解码并核目标。手工移稿前后逐段对照源稿及结尾。

## 每条视频单独核对

用 ffprobe 从尺寸、像素比例和旋转求显示宽高比。没有比例信息时注明按方形像素估算。读不到尺寸时在素材声明中填已核实的 `display_ratio: "3:4"`，未知就保留待核。按每条的 `media_slots[].display` 与封面交接，横竖混排不要共用画框。

实际保存并重开后，分别记录编辑器静态框、封面可见范围、播放区和读者预览实测值。播放弹窗另测，排除独立控制条。对照源片同一帧看是否完整、有无额外黑边或拉伸。原生组件写入的比例、封面原图尺寸和能播放都不能单独证明画幅。平台无法还原时记录环境和差异，保留源文件，替换或裁剪先取得授权。

### 核对已有记录

`verify --wechat-account "$ACCOUNT" --dir "$D" --readback "$FILE"` 只检查提供的 JSON。它不会访问平台。示例的两组环境均为虚构尺寸。每个环境的 `videos` 填全本篇视频，按位置标识对应。无主题曲省略 `theme`，无视频省略 `videos`。不具备证据的项保持缺失，结果列为待核。记录里注明网页预览或实机，结论仅适用于已测环境。

```json
{
  "spec_sha256": "本次 wechat-spec.json 的 SHA-256",
  "reopened": true,
  "editor": [{
    "surface": "编辑器及其播放弹窗",
    "theme": {"native_cards":1,"empty_frames":0,"identity_match":true,"presentation":"native"},
    "videos": {"demo":{
      "frame":[300,400],"poster":[300,400],"picture":[360,480],
      "identity_match":true,"poster_match":true,"playing":true,"full_picture":true,"no_added_bars":true
    }}
  }],
  "reader": [{
    "surface": "读者网页预览",
    "theme": {"native_cards":1,"empty_frames":0,"identity_match":true,"presentation":"native"},
    "videos": {"demo":{
      "frame":[270,360],"poster":[270,360],"picture":[270,360],
      "identity_match":true,"poster_match":true,"playing":true,"full_picture":true,"no_added_bars":true
    }}
  }]
}
```

尺寸均按宽、高填写，允许 1% 的取整差异。旧包只比原有字段。需要新记录时从旧稿重新 render、handoff，再核验。
