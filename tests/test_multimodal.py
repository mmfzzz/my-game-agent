"""Local synthetic media only, including the opt-in vision adapter fixture."""
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import imageio_ffmpeg
from fastapi.testclient import TestClient
from PIL import Image

from backend import api, artwork, config, db, media, recheck, store
from backend.pixels import valid_sprite


def clip():
    return subprocess.check_output([
        imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-f","lavfi","-i","testsrc2=size=320x180:rate=20",
        "-t","2","-c:v","libx264","-movflags","frag_keyframe+empty_moov","-f","mp4","pipe:1"])


class MultimediaTest(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.multiple(config,DATA=Path(root),MODEL_KEY="",QA_DIR="",VISION=False))
        self.client = self.enterContext(TestClient(api.app,base_url="http://localhost:4173",headers={"X-Orbit":"1"}))
        self.register("owner")
        self.frame = media.png(Image.new("RGB",(48,36),"#56cc99"))

    def register(self,name):
        self.client.cookies.clear()
        r = self.client.post("/api/register",json=dict(email=name+"@example.org",password="test-password"))
        self.assertEqual(r.status_code,200,r.text)
        return self.client.get("/api/me").json()["user"]["id"]

    def upload(self,data):
        r = self.client.post("/api/assets",content=data)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    def create(self,**options):
        r = self.client.post("/api/tasks",json=options)
        self.assertEqual(r.status_code,200,r.text)
        for _ in range(300):
            task = self.client.get("/api/tasks/"+r.json()["id"]).json()
            if task["state"] in ("succeeded","failed"):
                self.assertEqual(task["state"],"succeeded",task["error"])
                return task
            time.sleep(.1)
        self.fail("generation timed out")

    def test_owner_and_decode(self):
        for data in (b"\x89PNG\r\n\x1a\nfake",media.png(Image.new("RGBA",(32,32))),b"1234ftypisomgarbage"):
            self.assertEqual(self.client.post("/api/assets",content=data).status_code,400)
        im = self.upload(self.frame)
        self.assertEqual(im["width"],48)
        self.assertFalse(im["alpha"])
        self.assertEqual(len(self.client.get("/api/assets").json()),1)
        url = "/api/assets/"+im["id"]+"/preview"
        self.assertEqual(self.client.get(url).status_code,200)
        self.register("other")
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.get("/api/assets").json(),[])
        for art in ({"actor":im["id"]},{"background":im["id"]},{"reference":im["id"]},
                    {"actor":[]},{"reference":"generate"},{"url":"invalid"}):
            self.assertEqual(self.client.post("/api/tasks",json=dict(prompt="星空",art=art)).status_code,400)

    def test_render_inherit_and_recheck(self):
        first = self.create(prompt="《云朵》花园里兔子40秒接住8颗星星",art=dict(actor="generate",background="generate"))
        art = first["art"]
        self.assertEqual(art["design"]["hero"],"bunny")
        self.assertTrue(art["items"]["actor"]["alpha"])
        self.assertEqual(art["items"]["background"]["width"],960)
        self.assertFalse(first["usage"])
        paths = json.loads(store.get(first["manifest"]))
        self.assertTrue({"actor.png","background.png"}<=set(paths["files"]))
        second = self.create(prompt="改为60秒",parent=first["id"])
        self.assertEqual(second["art"]["slots"],art["slots"])
        self.assertEqual(paths["sha256"]["actor.png"],json.loads(store.get(second["manifest"]))["sha256"]["actor.png"])
        self.assertEqual(len(self.client.get("/api/assets").json()),2)
        recheck.recheck(first["id"])
        new = self.client.get("/api/tasks/"+first["id"]).json()
        self.assertNotEqual(new["manifest"],first["manifest"])
        self.assertEqual(paths["sha256"]["background.png"],json.loads(store.get(new["manifest"]))["sha256"]["background.png"])

    def test_video_reference_and_reuse(self):
        ref = self.upload(clip())
        self.assertEqual(len(ref["keyframes"]),4)
        self.assertGreater(ref["change"],0)
        bad = self.client.post("/api/tasks",json=dict(prompt="试试",art={"actor":ref["id"]}))
        self.assertEqual(bad.status_code,400)
        first = self.create(prompt="经营咖啡店，60秒完成6单",art=dict(actor="generate",reference=ref["id"]))
        self.assertFalse(first["art"]["sent"])
        self.assertNotIn(".mp4",json.dumps(json.loads(store.get(first["manifest"]))["files"]))
        second = self.create(prompt="经营农场，60秒完成6单",art=dict(
            actor=first["art"]["slots"]["actor"],background=ref["id"]))
        files = json.loads(store.get(second["manifest"]))["files"]
        self.assertIn("actor.png",files)
        self.assertIn("background.mp4",files)

    def test_vision_consent_and_recipe_fallback(self):
        aid = self.upload(self.frame)["id"]
        owner = self.client.get("/api/me").json()["user"]["id"]
        design = artwork.local_design("机器人",{}).model_dump()
        self.assertFalse(valid_sprite(["............"]*12))
        with patch.object(artwork,"infer",return_value=design) as model:
            for enabled,consent in ((False,True),(True,False),(True,True)):
                tid = str(enabled)+str(consent)
                db.execute("INSERT INTO tasks(id,owner) VALUES(?,?)",tid,owner)
                task = dict(id=tid,owner=owner,mode="model")
                doc = dict(slots=dict(actor="generate",background="",reference=aid),vision=consent)
                db.execute("INSERT INTO artwork VALUES(?,?)",tid,json.dumps(doc))
                with patch.object(config,"VISION",enabled):
                    result = artwork.prepare(task,"生成机器人",lambda *args:None)
                image = model.call_args.args[-1]
                self.assertEqual(bool(image),enabled and consent)
                self.assertNotIn(aid,str(model.call_args.args[3]))
                self.assertEqual(result["sent"],bool(image))
                if image:
                    self.assertTrue(image.startswith("data:image/png;base64,"))
            model.return_value={"invalid":"not a recipe"}
            media.persist(tid,doc)
            result = artwork.prepare(task,"生成机器人",lambda *args:None)
            self.assertIn("warning",result)
            self.assertEqual(result["method"],"本地绘制")

    def test_reference_echo_regression(self):
        # Offline reconstruction of the V2.3 run that exhausted the paid test cap.
        from backend import planner, economy
        ref = self.upload(clip())
        prompt = "《潮汐工坊》海底潜艇经营咖啡店，制作拿铁，60秒完成6单。参考视频的色彩。"
        recipe = dict(scene=1,hero="sub",accent="#f8057e",sky="#2e11bd",horizon="#00fea3",
                      details="bubbles",summary="深海霓虹潜艇咖啡店")
        draft = planner.local_plan(prompt)
        echo = dict(**draft,visual_reference={"scene":1})
        with patch.object(config,"MODEL_KEY","fixture"), patch.object(artwork,"infer",return_value=recipe), \
             patch.object(planner,"infer",side_effect=[draft,echo]) as model, \
             patch.object(economy,"infer",return_value=economy.local_shop(prompt,None)), \
             patch("httpx.post",side_effect=AssertionError("offline")):
            task = self.create(prompt=prompt,art=dict(actor="generate",background="generate",reference=ref["id"]))
        self.assertEqual(model.call_count,2)
        self.assertEqual(task["art"]["method"],"文本模型设计")
        self.assertEqual(task["evaluation"]["status"],"passed")
        self.assertEqual(task["art"]["slots"]["reference"],ref["id"])
        self.assertNotIn("visual_reference",db.one("SELECT spec FROM versions WHERE game=?",task["id"])["spec"])

    def test_video_direction_and_silhouette(self):
        frames = []
        for x in (10,30,50):
            frame = Image.new("RGB",(160,90),"black")
            frame.paste("white",(x,20,x+24,40))
            frames.append(frame)
        self.assertEqual(media.track(frames),"向右移动")
        self.assertEqual(media.track(frames[::-1]),"向左移动")
        self.assertEqual(media.track([frame,frame]),"无明显位移")
        im = Image.new("RGBA",(100,100))
        im.paste("white",(40,5,60,95))
        self.assertEqual(media.shape(im),"竖向主体")
        self.assertFalse(valid_sprite(["....1122...."]*12))
        self.assertTrue(valid_sprite(["..11111111..","..12222221..","..12444421..","..12333321.."]*3))

    def test_legacy_image_and_removal(self):
        im = self.upload(self.frame)
        game = self.create(prompt="收集6颗星星，40秒",asset=im["id"])
        self.assertEqual(game["art"]["slots"]["actor"],im["id"])
        self.assertIn("actor.png",json.loads(store.get(game["manifest"]))["files"])
        child = self.create(prompt="改成50秒",parent=game["id"],art={})
        self.assertIsNone(child["art"])
        self.assertNotIn("actor.png",json.loads(store.get(child["manifest"]))["files"])
