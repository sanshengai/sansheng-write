# 小红书笔记

单独写一篇，或读既有定稿（有 publish-manifest.json 时按其中的 article_dir、files 和素材定位原件）。先找一个读者真的会遇到的问题，把能回答它的片段、证据和这次舍弃的内容列在一起。一个问题就写一篇。拆题时分别换场景、证据或练习，避免只换标题。故事可以落在一个观察或做法上，普通稿不用加品牌、购买理由或话题。系列用固定 series，number 是取稿库内的稳定篇号。

搜索标题用读者会搜的词，封面短句抓一个矛盾。正文另写，可按停顿放表情，话题只留相关的，逐页写 purpose、heading 和 copy。第二页开始给证据，最后让读者带走一个可做的方法。以下是自拟练习，保存为 plan.json。

```json
{"notes":[{
  "number":1,"topic":"影子","series":"窗边观察","question":"影子会往哪边走？",
  "method":"固定物体，隔一段时间描边","omit":["季节变化"],
  "title":"观察影子变化，杯子要挪吗？","cover":"别挪杯子",
  "text":"把杯子放在窗边的纸上，描下影子的边。过一会儿再描一次，两条线重合吗？",
  "tags":["自然观察"],"ai":false,
  "sources":{"a":{"type":"original","ref":"自拟观察活动","fact":"杯子位置保持不变"}},
  "pages":[{"purpose":"说明控制条件","heading":"别挪杯子","copy":"固定杯子的位置，比较两次描出的影子。","source":"a","layout":"plain"}]
}]}
```

- sources 用可追溯的 ref 和能证明的 fact。original 原创，example 设例，reference 转述或目录。exam 要有 region、year（字符串）、name，逐字落在 fact 中。每道题核实原发出处，目录覆盖年限不能证明已逐题核过。练习另列，勿冒充原题或亲历。
- 涉及产品时附 product，relationship 是正文中真实的关系说明，scope 写清品牌自述或实测适用端，source 指向依据。screen 来源带 device、version、date。不同设备、版本与网页分开，自有产品明示，效果不作保证。ai 按实际填布尔值，未核实先留空缺项，交付前复核声明。
- 页面 layout 可选 plain、exam、screen、before_after、diagram、review。改前后写 before、after、after_label，原文逐字可查，自拟内容注明补写。使用图卡工具时按其手册补图源和标注。逐页核对原图、学生身份、题名、公式和图序。
- 已有视频用 video 替换 pages，写 file（已裁好的本地片段）、source、segment（原片起止及依据）、purpose，可加 cover_file、subtitle。只选一个有头有尾的演示，图文留复盘练习。没有合适选段就用图文。检查开头、尾卡、字幕、画面、旁白和封面，剔除旧入口、网址、二维码、海报、名片和下载提示。脚本只查常见文字及字段关系，不能证实外部事实、识别画面或替人签字。

```sh
python3 scripts/write.py xhs plan.json  # 可多次加 --history 旧计划.json，对照已用篇号和问题
python3 scripts/write.py xhs plan.json --note 1 --media media --spec note.json
```

图文在 media 中按序提供 01.png、02.png 等，封面为第一张。可用 sansheng-image 的 sb.py xhs-cards 生成。视频路径相对 media。新交接单沿用合同 v1，交给支持 offline 终点的 sansheng-distribute 执行 seal、check 和 xhs-export，已有交接文件不覆盖。只核题时无需安装下游。需要从作者配置取路径时，在 brand.yaml 的 distribute.channels.xhs 指定 offline_subdir 子目录名，运行 write.py xhs-root 只读查找既有实体归档根（未设时取数据目录）下的子目录。未配置时直接在分发端指定目录。
