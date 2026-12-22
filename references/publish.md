# 交草稿、交接与收尾

只要一条转发语，直接看[最后一节](#朋友圈转发语)。

## 公众号草稿：同一篇只走一条路

| 情况 | 走哪条 |
|---|---|
| 图文为主，音频由作者自己传 | 内置草稿 |
| 要自动补好原生音频、视频，或已在用分发 Skill 管理公众号 | 交给 `sansheng-distribute` |

两条都走会得到两份草稿。已有内置草稿时，脚本会拒绝再导出公众号交接单。

### 内置草稿

```bash
python3 "$SKILL/scripts/write.py" draft --dir <文章目录>
```

脚本上传图片、创建草稿，再从官方接口读回标题、正文和图片核对。内容没变时重跑只核对原草稿，不会新建。加 `--dry-run` 可先在本地检查。

- **改了内容再交**会新建一份，并报出旧草稿的 ID，提醒作者删掉旧的。
- **提示结果不明**，说明请求发出后断了线，草稿可能已经建好。先到公众号草稿箱看有没有这一篇。确认没有，再加 `--confirm-not-created` 重试。
- **没配置微信凭证**时，请作者从 `preview.html` 一键复制到后台。

交付时说明草稿标题、读回结果，以及还要作者手动上传的文件。

### 交给分发 Skill

```bash
python3 "$SKILL/scripts/write.py" handoff --dir <文章目录>
python3 "$SKILL/scripts/write.py" handoff --wechat-account <账号别名> --dir <文章目录>
```

第一条导出 `publish-manifest.json`，内容是文章信息、图片和音频路径，供小红书、微博和 X 改写时取材。第二条另外在 `过程记录/publish/` 生成公众号交接单 `wechat-spec.json`，正文里留好音频位置，账号别名以分发 Skill 的配置为准。

之后转到 `sansheng-distribute`，由它封存、核对授权并执行。各平台怎么改写、怎么发，按它的说明来。

## 正式发表后的收尾

作者在后台发表并给出永久链接后运行。先核对四件事：是作者自己的账号，是这个目录里的这一篇，标题对得上，作者要的是收尾而不只是给你看。

```bash
python3 "$SKILL/scripts/write.py" finalize "<永久链接>" --dir <文章目录>
```

它会登记作品库。profile 配了 `publish.website_command` 时，还会同步音频和文章到官网并检查页面能否打开。不更新官网加 `--no-website`，想先看步骤加 `--dry-run`。

文章彻底完结、没有人再改时，可以搬到永久归档目录：

```bash
python3 "$SKILL/scripts/write.py" physical-archive --dir <文章目录>
```

默认复制并校验，保留源目录。加 `--delete-source` 才会删除源目录，需要作者同意。

## 朋友圈转发语

直接给可复制的文字，不启动写作或发布流程。默认一版，一句话也可以。

从文章里挑一个真实的细节或判断，像对朋友说话。不复述摘要，不替作者编经历。段落、表情和结尾引导语看作者习惯，引导语可参考 profile 的 `writing.moments_cta`。转发卡片本身带链接时，不用再贴一遍。
