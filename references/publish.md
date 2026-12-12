# 发布、跨平台交接与正式收尾

## 一、两条公众号草稿路线（同稿只选一条）

### 路线 A：内置官方 API 交草稿（默认）

```bash
python3 "$SKILL/scripts/write.py" draft --dir <文章目录>
```

- 自动上传封面与正文图片为微信远端地址，幂等创建草稿；
- 通过 `_release-attempt.json` 防止网络超时重试导致重复建稿；
- 创建后强制调用官方 `draft/get` 读回核验标题、封面与正文图片，读回通过才算交付完成；
- 报告交付时，同步把需人工上传微信原生的文件整理到文章目录第一层（`cover.png`、主题曲、音乐封面、播客、播客封面）并附一条可直接复制的朋友圈文案。

### 路线 B：交接给 `sansheng-distribute`（需补微信原生音视频或多平台分发时）

```bash
python3 "$SKILL/scripts/write.py" handoff --dir <文章目录>
```

- 在 `<文章目录>/publish-manifest.json` 导出**纯数据中立交接包**（文章元数据、正文 HTML/Markdown 路径、封面与正文图、主题曲/播客文件路径、建议的小红书/微博/X 改写要点与共用 3:4 安全区图声明）；
- 绝不跨仓 import 内部私有函数，由 `sansheng-distribute` 在作者授权内完成微信编辑器原生媒体补全，或小红书 / 微博 / X 预填与账本追踪。
- 小红书与微博默认**共用一套 3:4 竖图（中央 1:1 安全区）**，文案按平台分别适配，避免重复生图。

## 二、正式发表后的自动收尾（`finalize`）

作者在公众号后台完成原创声明、赞赏与正式发布并给出 `mp.weixin.qq.com` 永久链接后，核对本人、本篇及已有收尾授权。参考链接不触发收尾。仅排除官网时可用 `--no-website`，其余写入也需授权。完整收尾命令：

```bash
python3 "$SKILL/scripts/write.py" finalize "<微信永久链接>" --dir <文章目录>
```

执行顺序：
1. **作品库登记**：将文章元数据与永久链接写入 `works.yaml`（单一真源），自动刷新 `articles.md` 与 `作品看板.html`。
2. **官网与云端媒体同步**（仅当 profile 配置 `publish.website_command` 时执行）：
   - 调用配置的官网发布脚本（如 `publish_article.py {code} --json`），一次性完成：主题曲走统一音乐总管 `ingest-track --upload-cos`（AAC-LC 128k `.m4a` + `512×512` WebP 双写上海 COS+R2）、播客压 `64k 单声道 .m4a` 双写 COS+R2、按文件级 pathspec 合回主线并触发 `ship_site.py` 增量上线（~60--80s）；
   - 自动 `HEAD` 探活新文章页与 CDN 音源可访问（兼容 COS CDN 音源与历史 `/song-assets/` 路径）。
3. **朋友圈转发文案**按需要准备，交给作者自行分享。

## 三、朋友圈转发文案

只要转发语时，直接交付可复制的文字，不启动整篇写作或发送。默认给一版，按要求调整版本数。一句话、没有表情也可以。用原文里有依据的细节或判断吸引读者，不替作者虚构亲历。

需要展开时可用 3–7 段，段首表情、链接和结尾引导语按作者偏好与分享场景取舍。需要引导语时参考档案的 `writing.moments_cta`，分享卡片已有链接时避免重复。

## 四、实体搬运归档（`physical-archive`）

所有写者退出后，如需将文章目录从临时工作树搬进独立永久归档根（`SANSHENG_WRITE_ARCHIVE_DIR`）：

```bash
python3 "$SKILL/scripts/write.py" physical-archive --dir <文章目录> [--delete-source]
```

先全量 SHA-256 快照与二次复验，一致后才落盘并写 `_physical-archive-receipt.json`；未传 `--delete-source` 保留源目录。
