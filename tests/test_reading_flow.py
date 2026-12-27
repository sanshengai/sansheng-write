"""内容全部合成。不同设备、画面与材料缺口须分开报告。"""
from pathlib import Path
import copy
import json
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import article_plan as ap
import device_groups
import handoff
import readback
import reading_flow
import write
from test_article_plan import article, render


def test_logic_without_quotas(tmp_path, capsys):
    short = article(tmp_path, "前门有人。", layout={"reading_review": True})
    flow = ap.build(tmp_path, short)["reading"]
    assert flow["opening"] == [1] and not flow["spans"]
    assert write.main(["plan", str(tmp_path), "--reading"]) == 0
    assert json.loads(capsys.readouterr().out)["opening"] == [1]
    with pytest.raises(ValueError):
        ap.build(tmp_path, short, "")
    story = "日子"*8200
    text = "船回来了。\n\n先靠岸。\n\n## 风起\n\n岸边。\n\n" + story + "**起锚**" + story + "\n\n船回来了。"
    intents = [{"at":"先靠岸", "through":"起锚", "purpose":"从抵达到启程", "choice":"短句换气，动作落色"}]
    info = article(tmp_path, text, layout={"intents":intents,"reading_review":True})
    plan = ap.build(tmp_path, info)
    flow = plan["reading"]
    assert flow["opening"] == [1,3] and flow["spans"][0]["first"] == 3
    assert flow["spans"][0]["cues"] == ["h2","color"]
    assert max(s["chars"] for s in flow["plain_runs"]) >= len(story)
    html = render(tmp_path)
    assert html.count(story) == 2
    spec = json.loads(handoff.export_wechat_spec(tmp_path, account="demo").read_text())
    assert spec["layout"]["reading"]["rendered"]["pending"] == []
    for key in ("船回来了","找不到的原句"):
        intents[0]["at"] = key
        assert any("意图锚点" in r for r in ap.build(tmp_path,info)["reading"]["review"])
    for bad in (None,{},[{}],[{"at":1,"through":1,"purpose":""}],[{"at":5,"through":1,"purpose":"倒序"}]):
        with pytest.raises(ValueError):
            ap.build(tmp_path, {"layout":{"intents":bad}}, text)


def test_blocks_in_order_and_rgb(tmp_path):
    text = "海风起。\n\n收好**风帆**。"
    article(tmp_path,text)
    render(tmp_path)
    path = handoff.export_wechat_spec(tmp_path,account="demo")
    spec = json.loads(path.read_text())
    digest = ap.sha256(path)
    data = readback.template(spec,digest)
    assert readback.evaluate(spec,digest,data)["status"]=="待核"
    data["reopened"] = True
    shade = spec["layout"]["emphasis"][0]["color"]
    rgb = "rgb("+", ".join(str(int(shade[n:n+2],16)) for n in (1,3,5))+")"
    for rows in data["views"].values():
        rows[0].update(environment="sample",blocks=[{"text":"海风起。"},
            {"html":f'收好<span style="color:{rgb}">风帆</span>。'}])
    assert readback.evaluate(spec,digest,data)["status"]=="通过"
    rec = tmp_path/"readback.json"
    rec.write_text(json.dumps(data))
    assert write.main(["verify",str(tmp_path),"--wechat-account","demo","--readback",str(rec)])==0
    for changed in ([{"text":"海风起。"}], [{"text":"海风起。"},{"html":"收好风帆。"}],
                    [{"text":"首段改写"},{"text":"末段被替换"}],list(reversed(data["views"]["web"][0]["blocks"]))):
        bad=copy.deepcopy(data)
        bad["views"]["web"][0]["blocks"]=changed
        assert readback.evaluate(spec,digest,bad)["status"]=="未通过"
    for bad in ({},None,{**data,"spec_sha256":"other"}):
        with pytest.raises(ValueError):
            readback.evaluate(spec,digest,bad)


def test_trace_and_mixed_screens(tmp_path):
    from PIL import Image
    from image_tools import process_article_images
    d=tmp_path
    (d/"素材").mkdir()
    refs, records = [], {}
    for i,size in enumerate(((90,200),(72,144),(224,126))):
        ref=f"素材/x{i}.png"
        refs.append(ref)
        Image.new("RGB",size,(10+i,40,77)).save(d/ref)
        records[ref]=dict(sha256=ap.sha256(d/ref),kind="device" if i<2 else "browser",size=list(size),record=f"sample{i}")
    groups={"素材/group.png":refs}
    cfg=dict(device_groups=groups,device_sources=records,device_fit="equal_height")
    info=article(d, "![对比](素材/group.png)",layout=cfg)
    assert write.main(["images",str(d),"--devices"])==0
    item=ap.build(d,info)["images"][0]
    assert [p[3] for p in item["screens"]]==[126]*3
    assert [p[2] for p in item["screens"]]==[57,63,224]
    assert item["white_margin"] and item["transparent_corners"]
    assert all(c["traced"] for c in item["geometry"]["sources"])
    process_article_images(d)
    assert all(ap.sha256(d/ref)==record["sha256"] for ref,record in records.items())
    good=dict(derived=[[57,126],[63,126],[224,126]],display=[[28,63],[31.5,63],[112,63]],
              identity_match=True,readable=True,white_margin=True,rounded=True)
    def result(record):
        report=readback.Report()
        readback.compare_group(item, record, "group", report)
        return report.result()["status"]
    assert result(good)=="通过" and result({})=="待核"
    for key in ("derived","display"):
        bad=copy.deepcopy(good)
        bad[key][0][0]*=1.6
        assert result(bad)=="未通过"
    assert result({**good,"display":[[100,100]]})=="未通过"
    records[refs[0]].pop("record")
    item=ap.build(d,info)["images"][0]
    assert result(good)=="待核"
    records[refs[0]]["size"]=[90,160]
    assert ap.build(d,info)["missing"]


def test_reject_upstream_widening(tmp_path):
    from PIL import Image
    d=tmp_path
    Image.new("RGB",(100,222),"green").save(d/"raw.png")
    Image.new("RGB",(180,222),"green").save(d/"copy.png")
    groups={"o.png":["copy.png","raw.png"]}
    meta=dict(origin="raw.png",kind="emulator",record="capture",sha256=ap.sha256(d/"raw.png"),size=[100,222])
    cfg=dict(device_sources={"copy.png":meta})
    with pytest.raises(ValueError, match="拉伸"):
        device_groups.compose(d,groups,config=cfg)
    assert not (d/"o.png").exists()
    Image.new("RGB",(50,111),"green").save(d/"copy.png")
    row,=device_groups.compose(d,groups,config=cfg)
    assert row["screens"][0][-2:]==[100,222]
    for attr,value in (("origin","../raw.png"),("sha256",""),("size",[])):
        with pytest.raises(ValueError):
            device_groups.compose(d,groups,config=dict(device_sources={"copy.png":{**meta,attr:value}}))
    for bad in ({},{"empty.png":[]},{"single.png":["raw.png"]}):
        with pytest.raises(ValueError):
            device_groups.compose(d,bad)


def video_fixture():
    spec=dict(layout={"reading":{"rendered":{"pending":[]}}},media_slots=[
        {"id":"tall","display":{"ratio":"9:16","encoded":[720,1280]}},
        {"id":"wide","display":{"ratio":"16:9","encoded":[1280,720]}}])
    row=readback.template(spec,"sample")
    row["reopened"]=True
    for v in spec["media_slots"]:
        key=v["id"]
        size=v["display"]["encoded"]
        frame={"time":1.2,"bars":[0,0,0,0]}
        row["videos"][key]=dict(upload="library" if key=="wide" else "local",source=frame,transcode={**frame,"display":size})
        for surface,views in row["views"].items():
            views[0]["environment"]="example"
            views[0]["videos"][key]=dict(frame=size,poster=size,poster_match=True,identity_match=True,
                poster_fit="contain",poster_complete=True,playing=True,full_picture=True,visible=size,
                decoded=size,picture=size,**frame)
    return spec,row


def test_separate_video_stages_and_surfaces():
    spec,valid=video_fixture()
    def check(record):
        return readback.evaluate(spec,"sample",record)
    assert check(valid)["status"]=="通过"
    for surface in readback.SURFACES:
        case=copy.deepcopy(valid)
        case["views"].pop(surface)
        assert check(case)["status"]=="待核"
    for stage in ("source","transcode","upload"):
        case=copy.deepcopy(valid)
        del case["videos"]["tall"][stage]
        assert check(case)["status"]=="待核"
    for key in ("source","transcode"):
        case=copy.deepcopy(valid)
        case["videos"]["tall"][key]={"time":1.2,"display":[720,1280],"bars":[10,10,0,0]}
        assert check(case)["status"]=="未通过"
    case=copy.deepcopy(valid)
    sample=case["views"]["web"][0]["videos"]["tall"]
    sample.update(frame=[350,263],poster=[350,263],picture=[350,263],visible=[148,263],
                  bars=[101,101,0,0],decoded=[720,1280],data_ratio=0.5625,playing=True)
    errors=[r for r in check(case)["checks"] if r["status"]=="未通过"]
    assert len(errors)==1 and "读者网页" in errors[0]["location"] and "黑边" in str(errors[0])
    for key in ("bars","visible","decoded","time","playing"):
        partial=copy.deepcopy(valid)
        partial["views"]["popup"][0]["videos"]["wide"].pop(key)
        assert check(partial)["status"]=="待核"
    partial=copy.deepcopy(valid)
    partial["views"]["phone"][0]["videos"]["tall"]["time"]=9
    assert check(partial)["status"]=="待核"
    for key,value in (("poster_complete",False),("poster",[160,90]),("identity_match",False)):
        bad=copy.deepcopy(valid)
        bad["views"]["editor"][0]["videos"]["tall"][key]=value
        assert check(bad)["status"]=="未通过"


def test_verify_template_scope_and_intents(tmp_path,capsys):
    article(tmp_path,"我去看海。",layout={"intents":[dict(at="我去",purpose="交代目的地")]})
    render(tmp_path)
    path=handoff.export_wechat_spec(tmp_path,account="demo")
    spec=json.loads(path.read_text())
    capsys.readouterr()
    assert write.main(["verify",str(tmp_path),"--wechat-account","demo","--readback-template"])==0
    data=json.loads(capsys.readouterr().out)
    data["reopened"]=True
    for view in data["views"].values():
        view[0].update(environment="example",blocks=[{"text":"我去看海。"}])
    for value,state in ((None,"待核"),(False,"未通过"),(True,"通过")):
        for view in data["views"].values():
            view[0]["intent_review"]["1-1"]=value
        assert readback.evaluate(spec,ap.sha256(path),data)["status"]==state


def test_unverified_screen_and_invalid_inputs(tmp_path):
    from PIL import Image
    d=tmp_path
    Image.new("RGB",(20,42),"blue").save(d/"one.png")
    Image.new("RGB",(30,51),"red").save(d/"two.png")
    src={"one.png":["two.png","one.png"]}
    with pytest.raises(ValueError,match="拼图"):
        device_groups.compose(d,src)
    for layout in ({"device_sources":[]},{"device_sources":{"one.png":None}},
                   {"device_fit":""},{"reading_review":"true"}):
        with pytest.raises(ValueError):
            ap.build(d,{"layout":layout},"看看。")
    info=article(d,"![示意](out.png)",layout={"device_groups":{"out.png":["one.png","two.png"]}})
    device_groups.compose(d,info["layout"]["device_groups"])
    assert any("原屏来源" in note for note in ap.build(d,info)["reading"]["review"])


def test_old_spec_missing_new_scope(tmp_path):
    article(tmp_path,"写信给昨天。")
    render(tmp_path)
    path=handoff.export_wechat_spec(tmp_path,account="demo")
    spec=json.loads(path.read_text())
    spec["producer_version"]="5.1.0"
    spec["layout"].pop("reading")
    path.write_text(json.dumps(spec))
    assert handoff.export_wechat_spec(tmp_path,account="demo",verify=True)==path
    with pytest.raises(ValueError):
        readback.template(spec,"sample")
    spec["layout"]["card"]=not spec["layout"]["card"]
    path.write_text(json.dumps(spec))
    with pytest.raises(ValueError):
        handoff.export_wechat_spec(tmp_path,account="demo",verify=True)
