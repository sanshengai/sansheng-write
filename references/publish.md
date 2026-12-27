# 交草稿、交接与收尾

只交小红书笔记用[独立离线交接](xhs.md)。只要一条转发语，直接看[最后一节](#朋友圈转发语)。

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

脚本上传图片、创建草稿，再从官方接口读回标题、全文、图文顺序、链接和名片。手动插入的媒体另行核对。内容没变时重跑只核对原草稿，不会新建。加 `--dry-run` 可先在本地检查。

- **改了内容再交**会新建一份，并报出旧草稿的 ID，提醒作者删掉旧的。
- **提示结果不明**，说明请求发出后断了线，草稿可能已经建好。先到公众号草稿箱看有没有这一篇。确认没有，再加 `--confirm-not-created` 重试。
- 平台明确拒绝时，保留同一份源稿和组件。过程记录里的 _release-attempt.json 与 _release-history.jsonl 会记录失败步骤、返回码和稿件指纹。读回失败时保留已建草稿 ID，恢复时先复核原稿。
- 纯图文可以从预览页复制。local_review_only 仅供本地验收，不能直投或把离线封存当成授权。

交付时说明草稿标题、读回结果，以及还要作者手动上传的文件。有[操作说明](layout.md#操作说明)的稿件还需重开核实实际入口。

### 交给分发 Skill

```bash
W="$SKILL/scripts/write.py"
python3 "$W" handoff --wechat-account "$ACCOUNT" --dir "$D"
python3 "$W" verify --wechat-account "$ACCOUNT" --dir "$D"
P="$D/过程记录/publish"
python3 "$DIST/scripts/publish.py" seal "$P/wechat-spec.json" --output "$P/sealed.json"
python3 "$DIST/scripts/publish.py" check "$P/sealed.json"
```

D 是文章目录，ACCOUNT 是分发配置中的账号别名，DIST 是 sansheng-distribute 目录。只取社交平台材料时省去 --wechat-account 即得到 publish-manifest.json。指定账号另产 article.html 和 wechat-spec.json。verify 从源稿对照媒体、图文、推荐和名片，再逐个比对交接正文与素材摘要。手工调整后再按[版式交接](layout.md)对照实际存稿。

seal 和 check 仅做离线封存和核对，分发工具会绑定位置前后文。换文件或改稿后从源头重新渲染、交接、封存。实际提交由分发工具按授权执行，核对原生音视频对应关系和读回证据。用 [verify --readback-template](layout.md#核对已有记录) 取本稿的空白记录，重开后据实采集，再用 verify --readback 复核。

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
