"""Creator Studio API, immutable version branches, attribution and isolation."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image

from backend import api, config, db, media, store


class StudioTest(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.multiple(config, DATA=Path(root), MODEL_KEY="", QA_DIR=""))
        self.enterContext(patch("httpx.post",side_effect=AssertionError("no external calls")))
        options = dict(base_url="http://localhost:4173",headers={"X-Orbit":"1"})
        self.a = self.enterContext(TestClient(api.app,**options))
        self.b = TestClient(api.app,**options)
        self.guest = TestClient(api.app,**options)
        for client in (self.a,self.b):
            client.post("/api/register",json=dict(email=f"{uuid4()}@example.org",password="studio-fixture")).raise_for_status()
        self.seed = self.a.get("/api/games").json()[0]["id"]

    def await_task(self,client,req):
        self.assertEqual(req.status_code,200,req.text)
        tid = req.json()["id"]
        for _ in range(400):
            task = client.get("/api/tasks/"+tid).json()
            if task["state"] in ("failed","succeeded"):
                self.assertEqual(task["state"],"succeeded",task)
                return tid
            time.sleep(.08)
        self.fail("build timeout")

    def create(self,**options):
        return self.await_task(self.a,self.a.post("/api/tasks",json=options))

    def variant(self,client,tid,kind,**changes):
        return self.await_task(client,client.post(f"/api/studio/{tid}/versions",
                               json=dict(kind=kind,changes=changes)))

    def detail(self,tid,client=None):
        return (client or self.a).get("/api/studio/"+tid).raise_for_status().json()

    def setting(self,tid,action,value):
        return self.a.post(f"/api/studio/{tid}/settings",json=dict(action=action,value=value)).raise_for_status()

    def hashes(self,tid):
        key = db.one("SELECT manifest FROM versions WHERE game=?",tid)["manifest"]
        return json.loads(store.get(key))["sha256"]

    def test_private_briefs_and_optimistic_update(self):
        self.assertEqual(self.guest.get("/api/studio").status_code,401)
        self.assertEqual(self.a.get("/api/studio").json()["projects"],[])
        ref=self.a.post("/api/assets",content=media.png(Image.new("RGB",(20,20),"green"))).json()["id"]
        data=dict(prompt="保留未生成的创意",art=dict(reference=ref,actor="generate",vision=True))
        note = self.a.post("/api/notes",json=data).raise_for_status().json()
        url="/api/notes/"+note["id"]
        saved = self.a.get(url).json()
        self.assertFalse(saved["art"]["vision"])
        self.assertEqual(saved["art"]["slots"]["reference"],ref)
        self.assertEqual(self.a.get("/api/tasks").json(),[])
        self.assertEqual(self.b.get(url).status_code,404)
        self.assertEqual(self.b.post("/api/notes",json=data).status_code,400)
        self.assertEqual(self.b.post(url+"/delete",json=note).status_code,409)
        update=dict(note,prompt="第二次修改")
        new = self.a.post("/api/notes",json=update).raise_for_status().json()
        self.assertEqual(self.a.post("/api/notes",json=update).status_code,409)
        self.assertEqual(self.a.get("/api/studio").json()["notes"][0]["prompt"],"第二次修改")
        self.assertEqual(self.a.post(url+"/delete",json=note).status_code,409)
        self.a.post(url+"/delete",json=new).raise_for_status()
        self.assertEqual(self.a.get(url).status_code,404)

    def test_branch_restore_and_publish(self):
        first=self.create(prompt="《草稿》太空打砖块，60秒6分，4条命，每5秒触发2秒护盾",art=dict(actor="generate",background="generate"))
        original=self.hashes(first)
        self.setting(first,"publish",True)
        with patch.object(config,"MODEL_KEY","billing-must-stay-off"):
            second=self.variant(self.a,first,"edit",title="长夜",seconds=75,lives=5,speed=1.1)
            restored=self.variant(self.a,first,"restore")
        doc=self.detail(restored)
        self.assertEqual([v["number"] for v in doc["versions"]],[1,2,3])
        self.assertEqual(doc["versions"][2]["parent"],first)
        self.assertEqual(self.detail(second)["spec"]["seconds"],75)
        self.assertEqual(self.detail(second)["spec"]["program"],doc["spec"]["program"])
        self.assertEqual(self.hashes(second)["actor.png"],original["actor.png"])
        self.assertEqual(self.hashes(restored),original)
        review = self.a.get("/api/tasks/"+second).json()["evaluation"]
        self.assertEqual(review["effects"][0]["every"],5)
        self.assertEqual(len(review["attempts"][-1]["metrics"]["effects"]),1)
        self.assertEqual(self.hashes(first),original)
        self.assertEqual(self.guest.get("/api/games/"+restored).status_code,404)
        self.assertEqual(self.guest.get("/api/games/"+first).status_code,200)
        self.assertEqual(self.a.get("/api/tasks/"+restored).json()["usage"],[])
        fourth=self.create(prompt="改为80秒",parent=restored)
        self.assertEqual(self.a.get("/api/tasks/"+fourth).json()["conversation"][-1]["turn"],4)
        self.assertEqual(self.hashes(fourth)["background.png"],original["background.png"])
        self.setting(first,"archive",True)
        items=self.a.get("/api/studio").json()["projects"]
        self.assertEqual((len(items),items[0]["total"],items[0]["live"],items[0]["archived"]),(1,4,1,1))
        self.assertEqual(self.a.get("/api/tasks").json(),[])
        self.assertEqual(items[0]["release_id"],first)
        self.assertEqual(items[0]["draft_id"],fourth)
        self.setting(second,"archive",False)
        self.setting(first,"publish",False)
        self.assertEqual(self.guest.get("/api/games/"+first).status_code,404)
        self.setting(first,"publish",True)
        self.assertEqual(self.guest.get("/api/games/"+first).status_code,200)

    def test_remix_consent_and_credit(self):
        original = media.png(Image.new("RGB",(64,32),"pink"))
        ref=self.a.post("/api/assets",content=original).json()["id"]
        txt=self.a.post("/api/assets",content=b"private document",headers={"content-type":"text/plain"}).json()["id"]
        first=self.create(prompt="经营咖啡店，60秒6单。private-idea",asset=txt,art=dict(actor="generate",reference=ref))
        url=f"/api/studio/{first}"
        body=dict(kind="remix")
        self.assertEqual(self.guest.post(url+"/versions",json=body).status_code,401)
        self.assertEqual(self.b.post(url+"/versions",json=body).status_code,404)
        self.setting(first,"publish",True)
        self.assertEqual(self.b.post(url+"/versions",json=body).status_code,404)
        self.assertEqual(self.b.get(url).status_code,404)
        self.assertEqual(self.b.post(url+"/settings",json=dict(action="share",value=True)).status_code,404)
        self.setting(first,"share",True)
        for kind in ("edit","restore"):
            self.assertEqual(self.b.post(url+"/versions",json={"kind":kind}).status_code,404)
        fork=self.variant(self.b,first,"remix")
        record=self.b.get("/api/tasks/"+fork).json()
        self.assertIsNone(record["asset"])
        self.assertEqual(len(record["conversation"]),1)
        self.assertNotIn("private-idea",str(record))
        self.assertNotIn(ref,str(record))
        self.assertNotIn(txt,str(record))
        self.assertNotIn("private document",str(record))
        self.assertEqual(len(self.b.get("/api/assets").json()),1)
        self.assertEqual(self.hashes(fork)["actor.png"],self.hashes(first)["actor.png"])
        self.assertEqual(self.detail(fork,self.b)["root"],fork)
        self.setting(first,"share",False)
        self.assertEqual(self.b.post(url+"/versions",json=body).status_code,404)
        child=self.variant(self.b,fork,"edit",seconds=80)
        self.b.post("/api/games/"+child+"/publish").raise_for_status()
        credit=self.guest.get("/api/games/"+child).json()["origin"]
        self.assertEqual(credit["id"],first)
        self.setting(first,"publish",False)
        self.assertIsNone(self.guest.get("/api/games/"+child).json()["origin"]["id"])
        self.assertEqual(self.a.get("/api/studio/"+fork).status_code,404)

    def test_invalid_changes_and_stale_source(self):
        tid=self.variant(self.a,self.seed,"remix")
        url=f"/api/studio/{tid}/versions"
        for change in ({"seconds":121},{"lives":True},{"title":""},{"speed":0},{"rule":"arena"},
                       {"program":{}},{"title":"x"*25},{"scene":8},{}):
            result=self.a.post(url,json=dict(kind="edit",changes=change))
            self.assertEqual(result.status_code,400,result.text)
        self.assertEqual(self.a.post(url,json=dict(kind="edit",build=99,changes={"seconds":22})).status_code,409)
        self.assertEqual(self.a.post(url,json=dict(kind="restore",changes={"title":"x"})).status_code,400)
        self.assertEqual(len(self.detail(tid)["versions"]),1)
        self.assertEqual(self.a.post(f"/api/studio/{tid}/settings",json=dict(action="share",value=1)).status_code,400)

    def test_corrupt_source_cannot_publish(self):
        tid=self.variant(self.a,self.seed,"remix")
        store.put(f"games/{tid}/logic.js",b"corrupt")
        copy=self.a.post(f"/api/studio/{tid}/versions",json=dict(kind="restore")).json()["id"]
        for _ in range(120):
            record=self.a.get("/api/tasks/"+copy).json()
            if record["state"]=="failed":
                break
            time.sleep(.05)
        self.assertIn("校验失败",record["error"])
        self.assertEqual(self.a.post("/api/games/"+copy+"/publish").status_code,409)
