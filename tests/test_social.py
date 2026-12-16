"""V2.5 public projections and cross-account behavior on an isolated database."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import api, config, db, social


class SocialTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.multiple(config, DATA=Path(tmp), MODEL_KEY=""))
        self.guest = self.enterContext(self.client())
        self.author, self.uid = self.account()
        self.fan, self.fid = self.account()
        self.creator = "/api/creators/" + self.uid
        self.other = "/api/creators/" + self.fid
        self.seeds = self.guest.get("/api/games").json()
        self.gid = self.seeds[-1]["id"]
        self.game = "/api/games/" + self.gid
        db.execute("UPDATE games SET owner=? WHERE id=?", self.uid, self.gid)
        db.execute("UPDATE tasks SET owner=?,prompt='secret input' WHERE id=?", self.uid, self.gid)

    def client(self):
        return TestClient(api.app, base_url="http://localhost", headers={"X-Orbit": "1"})

    def account(self):
        c = self.client()
        self.addCleanup(c.close)
        body = dict(email=uuid4().hex+"@example.org", password="test-only-password")
        self.assertEqual(c.post("/api/register", json=body).status_code, 200)
        return c, c.get("/api/me").json()["user"]["id"]

    def test_edit_and_visibility(self):
        body = dict(name=" 小海 ", bio="<b>设计师</b>", avatar=3, owner=self.fid)
        self.assertEqual(self.guest.post("/api/profile", json=body).status_code, 401)
        for patch_ in [dict(name=" "), dict(name="x"*17), dict(bio="x"*161),
                       dict(avatar=True), dict(avatar=6)]:
            self.assertEqual(self.author.post("/api/profile", json=body|patch_).status_code, 400)
        self.assertEqual(self.author.post("/api/profile", json=body).status_code, 200)
        db.initialize()
        result = self.guest.get(self.creator).json()
        user = result["creator"]
        self.assertEqual((user["name"], user["avatar"], user["bio"]), ("小海", 3, body["bio"]))
        self.assertEqual(result["items"][0]["author"], "小海")
        self.assertNotEqual(self.fan.get("/api/me").json()["user"]["name"], "小海")
        self.assertEqual(self.guest.get("/api/creators/missing").status_code, 404)
        self.assertEqual(self.guest.get(self.creator+"?tab=private").status_code, 400)
        self.assertNotIn("email", user)
        self.assertNotIn("password", user)

    def test_follow_graph_and_feed(self):
        path = self.creator+"/follow"
        on = {"enabled": True}
        self.assertEqual(self.guest.post(path, json=on).status_code, 401)
        self.assertEqual(self.author.post(path, json=on).status_code, 400)
        self.assertEqual(self.fan.post(path, json={"enabled": 1}).status_code, 400)
        self.assertEqual(self.fan.post("/api/creators/bad/follow", json=on).status_code, 404)
        for _ in range(2):
            self.assertEqual(self.fan.post(path, json=on).json(), dict(followed=True, fans=1))
        self.assertTrue(self.fan.get(self.creator).json()["creator"]["followed"])
        self.assertFalse(self.guest.get(self.creator).json()["creator"]["followed"])
        self.assertEqual(self.author.get(self.creator+"?tab=fans").json()["items"][0]["id"], self.fid)
        self.assertEqual(self.fan.get(self.other+"?tab=following").json()["items"][0]["id"], self.uid)
        feed = self.other+"?tab=feed"
        self.assertEqual(self.author.get(feed).status_code, 403)
        self.assertEqual(self.fan.get(feed).json()["items"][0]["id"], self.gid)
        for _ in range(2):
            self.assertEqual(self.fan.post(path, json=dict(enabled=False)).json()["fans"], 0)
        self.assertEqual(self.fan.get(feed).json()["items"], [])

    def test_detail_and_withdrawal(self):
        self.fan.post(self.game+"/reaction", json=dict(kind="save", enabled=True))
        self.fan.post(self.game+"/reaction", json=dict(kind="like", enabled=True))
        info = self.fan.get(self.game+"/detail").json()
        self.assertTrue(info["saved"] and info["liked"] and info["controls"] and info["goal"])
        self.assertNotIn(self.gid, [g["id"] for g in info["related"]])
        public = self.guest.get(self.game+"/detail")
        self.assertFalse(public.json()["saved"] or public.json()["liked"])
        for key in ["secret input", "manifest", "program", "password", "email", self.fid]:
            self.assertNotIn(key, public.text)
        self.assertEqual(self.author.get(self.creator).json()["creator"]["likes"], 1)
        self.assertEqual(info["plays"], 0)
        db.execute("UPDATE games SET published=NULL WHERE id=?", self.gid)
        for client in (self.guest, self.fan, self.author):
            self.assertEqual(client.get(self.game+"/detail").status_code, 404)
            self.assertNotIn(self.gid, client.get("/api/rankings").text)
            data = client.get(self.creator).json()
            self.assertEqual(data["items"], [])
            self.assertEqual(data["creator"]["likes"], 0)
        self.assertEqual(self.author.get(self.game).status_code, 200)

    def test_rankings(self):
        self.fan.post(self.game+"/reaction", json=dict(kind="save", enabled=True))
        self.fan.post(self.game+"/reaction", json=dict(kind="like", enabled=True))
        self.fan.post(self.game+"/play", json={})
        for _ in range(2):
            self.fan.post(self.game+"/comments", json={"text": "测试"})
        path = "/api/rankings"
        top = self.guest.get(path).json()["items"][0]
        self.assertEqual((top["position"], top["id"], top["heat"]), (1, self.gid, 6))
        self.assertEqual(self.author.get(path).json(), self.fan.get(path).json())
        self.assertEqual(self.guest.get(path+"?sort=likes").json()["items"][0]["id"], self.gid)
        db.execute("UPDATE games SET published=1 WHERE id=?", self.gid)
        self.assertEqual(self.guest.get(path+"?sort=new").json()["items"][-1]["id"], self.gid)
        games = self.guest.get(path, params={"mode":"收集"}).json()["items"]
        self.assertEqual(len(games), 2)
        self.assertTrue(all(g["tags"].startswith("收集,") for g in games))
        for query in ("sort=oops", "mode=%25", "offset=-1", "offset="+str(2**63)):
            self.assertEqual(self.guest.get(path+"?"+query).status_code, 400)

    def test_stable_pagination(self):
        db.execute("UPDATE games SET published=1")
        with patch.object(social, "PAGE", 3):
            first = self.guest.get("/api/rankings").json()
            last = self.guest.get("/api/rankings", params={"offset":first["next"]}).json()
        self.assertIsNone(last["next"])
        self.assertEqual(last["items"][0]["position"], 4)
        self.assertEqual(first["items"]+last["items"], self.guest.get("/api/rankings").json()["items"])
