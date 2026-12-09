# 设计令牌（Design Tokens · 改配色/主题时按需读）

> 所有配色与圆角均由 profile 的 `brand.yaml` 驱动（未配置时使用 `profile.example/brand.yaml` 的中性 slate 配色）。改品牌视觉一律改 `brand.yaml`，不要在 HTML 模板里写死色号。

## 色彩角色（13 令牌）

| 令牌 | 默认值（slate） | 用途 |
|---|---|---|
| `primary` | `#2F6F8F` | 一级主题色：H3 编号块、表头、`<mark>` 重点、链接主色 |
| `secondary` | `#7FB0C4` | 二级强调色：`<mark class="2">`、辅助标签 |
| `primary_deep` | `#245a75` | 主色深一档（金句装饰） |
| `primary_soft` | `rgba(47,111,143,0.05)` | 强调卡底（划重点、重点段、金句） |
| `row_tint` | `rgba(47,111,143,0.03)` | 表格交替行淡底 |
| `surface_soft` | `#f2f7f9` | 容器模块底（导读、深读、链接、音频卡） |
| `surface_inset` | `#eaf1f5` | 内嵌 URL / 图标底框 |
| `surface` | `#eef0f2` | 内分隔线、表格细线 |
| `border_card` | `#d7e3ea` | 卡片外边框 |
| `text_strong` | `#333333` | 正文深灰 |
| `text_title` | `#26333a` | 模块深色标题与引文 |
| `text_mute` | `#8a929a` | 副标题、图注、出处 |
| `text_link` | `#4a6b7a` | URL 展示文字 |

## 圆角尺度与深色模式红线

- 圆角：`sm=6px`（序号块/URL 框）、`media=8px`（图片）、`card=10px`（卡片/表格）、`module=12px`（导读/深读）、`pill=999px`（胶囊标签）。
- **微信深色模式防发脏**：背景优先纯色或低透明度 `rgba()`；避免在卡片/高亮上使用 `linear-gradient` 渐变背景（容易触发公众号深色模式告警或反色发灰），`write.py render` 与 `check` 会自动提示。
- **两套卡片家族**：强调卡（左 4px 主题竖条 + 淡底，无全框）用于「划重点 / 重点段 / 金句」；容器卡（1px 全边框 + 浅灰底）用于「导读 / 音频 / 链接 / 深读 / 信息来源」。
