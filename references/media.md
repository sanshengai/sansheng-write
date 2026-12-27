# 在正文定位

例如在开场后、示例中和结尾各自插入一行 `【发布媒体:intro】`、`【发布媒体:demo】`、`【发布媒体:mv】`。标识用字母或数字开头，可含下划线和短横线，每个位置只出现一次。文章根目录、素材和视频目录中唯一同名文件可直接使用，歧义时写明路径。

```yaml
components: {theme: true, song_cover: true, podcast: false}
media:
  theme: {path: 素材/song.mp3, title: 晨光, cover: 素材/song.jpg}
  intro: 素材/片头.mp4
  demo: {path: 素材/体验.mp4, cover: 素材/演示.jpg}
  mv: {path: 素材/短片.mp4, role: mv}
```

theme、podcast 未指定正文位置时排在开场后，已有机器卡按[本篇版式](layout.md)处理。也可在文中标明它们的位置。其他音频填 kind 为 audio。没有 MV 就省去其位置和声明，独立主题曲照常。已有 local_theme 的 audio、title、cover 也可直接用。配对只取文章内的实际文件，缺素材就保留位置，补件后重跑。
