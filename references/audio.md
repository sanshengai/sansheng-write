# 主题曲与文章播客

两项都是可选的，依赖 profile 里的配置。先用 plan 找已有音频和封面，直接接入见[正文定位](media.md)。只在确需制作时运行下面的命令。正文定稿后再开始，歌词和节目都从正文来。

## 主题曲

1. 复制 `templates/minimax-music-brief.template.md` 为 `<文章目录>/MiniMax-主题曲生成单.md`，填满所有 `{{…}}`。
   - 歌要属于这篇文章。换到无关文章也成立，就重写。
   - 歌词写完整，重复的副歌也写出来。
   - 封面意象写一个具体静物或光影，画面无字。
2. 生成并接入：

   ```bash
   python3 "$SKILL/scripts/write.py" bgm --dir <文章目录>
   ```

配置了 `music.command` 就自动作曲，配置了 `music.cover_command` 就同时出封面。没配置作曲命令时，把生成单交给作者，拿到音频后运行 `bgm --mp3 <路径>` 接入。`--dry-run` 只检查生成单和将要执行的命令。

## 文章播客

```bash
python3 "$SKILL/scripts/write.py" podcast --dir <文章目录>
```

| 引擎 | 前提 | 说明 |
|---|---|---|
| `notebooklm`（默认） | 装有 `notebooklm` 或 `nlm` 命令，并已登录 | 直接用正文生成双人对谈 |
| `drama3` | profile 配好 `podcast.drama3_script` 和 `podcast.drama3_voice_dir` | 先写对谈剧本，再逐句合成 |

- **登录失效**时脚本会停下并给出登录命令。请作者自己登录，不替他弹出浏览器。
- **生成较慢**，等待超时后重跑同一条命令会接着等原来的任务，不会再建一份。正文改过则重新生成。
- **`drama3` 剧本**放在 `dist/podcast/script.json`，格式为 `[{"voice": "host_a", "text": "……"}]`。`voice` 对应音色目录里的 `<voice>.wav`，参考文字写在同目录 `prompt_text`，每行 `voice|文字`。对谈要像两个人在聊，不是轮流念稿。
- **已有音频**用 `--audio <路径>` 转码接入。

成品统一为 64k 单声道，微信用 MP3，网页用 M4A。

## 接进正文

两条命令都会在 `定稿.md` 里放好音频卡，重跑不会重复。之后重新 `render`，选[原生单卡](layout.md)时只保留主题曲位置。公众号的原生音频由作者手动上传，或交给分发 Skill，见 [publish.md](publish.md)。
