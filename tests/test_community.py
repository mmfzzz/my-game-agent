"""Home feed tests use a fresh database without invoking model services."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import api, config, db


class CommunityTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.multiple(config, DATA=Path(tmp), MODEL_KEY=""))
        self.guest = self.enterContext(TestClient(api.app, base_url="http://localhost", headers={"X-Orbit":"1"}))
        self.alice, self.bob = [self.account(name) for name in ("alice","bob")]
        self.game = self.feed(self.guest)[0]
        self.url = "/api/games/" + self.game["id"]

    def account(self, name):
        user = TestClient(api.app, base_url="http://localhost", headers={"X-Orbit":"1"})
        self.addCleanup(user.close)
        result = user.post("/api/register", json=dict(email=name+"@example.org",password="test-fixture-password"))
        self.assertEqual(result.status_code, 200)
        return user

    def feed(self, client):
        response = client.get("/api/games")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_visibility_and_reactions(self):
        path = self.url+"/reaction"
        for kind in ("like","save"):
            data = dict(kind=kind,enabled=True)
            self.assertEqual(self.guest.post(path,json=data).status_code,401)
            for _ in range(2):
                self.assertEqual(self.alice.post(path,json=data).status_code,200)
        self.assertEqual(self.alice.post(path,json=dict(kind="save",enabled="yes")).status_code,400)
        self.assertEqual(self.bob.post(path,json=dict(kind="like",enabled=True)).json()["likes"],2)
        mine, other, guest = [self.feed(c)[0] for c in (self.alice,self.bob,self.guest)]
        self.assertTrue(mine["saved"] and mine["liked"] and other["liked"])
        self.assertFalse(other["saved"] or guest["saved"] or guest["liked"])
        self.assertEqual(guest["likes"],2)
        for kind in ("like","save"):
            self.alice.post(path,json=dict(kind=kind,enabled=False))
        mine = self.feed(self.alice)[0]
        self.assertFalse(mine["liked"] or mine["saved"])
        self.assertEqual(mine["likes"],1)

    def test_comment_access_and_pagination(self):
        path = self.url+"/comments"
        self.assertEqual(self.guest.post(path,json={"text":"hello"}).status_code,401)
        for bad in ["   ", "x"*501, 42, None]:
            self.assertEqual(self.alice.post(path,json={"text":bad}).status_code,400)
        for i in range(21):
            result = self.alice.post(path,json={"text":f"  留言 {i}  "})
            self.assertEqual(result.status_code,200)
        cid = result.json()["id"]
        public = self.guest.get(path).json()
        self.assertEqual(public["count"],21)
        self.assertEqual(len(public["items"]),20)
        self.assertEqual(public["items"][0]["body"],"留言 20")
        self.assertFalse(public["items"][0]["mine"])
        last = self.alice.get(path,params={"before":public["next"]}).json()
        self.assertEqual(len(last["items"]),1)
        self.assertTrue(last["items"][0]["mine"])
        remove = path+f"/{cid}/delete"
        self.assertEqual(self.guest.post(remove,json={}).status_code,401)
        self.assertEqual(self.bob.post(remove,json={}).status_code,404)
        self.assertEqual(self.alice.post(remove,json={}).status_code,200)
        self.assertEqual(self.feed(self.guest)[0]["comments"],20)

    def test_recommendations(self):
        top = lambda c: min(self.feed(c), key=lambda g:g["rank"])
        self.assertEqual(top(self.alice),top(self.bob))
        hunt, related = [g for g in self.feed(self.guest) if g["tags"].startswith("收集")]
        self.alice.post("/api/games/"+hunt["id"]+"/reaction",json=dict(kind="save",enabled=True))
        self.assertEqual(top(self.alice)["id"],related["id"])
        self.assertIn("收集玩法",top(self.alice)["reason"])
        self.assertEqual(top(self.bob)["id"],self.game["id"])
        self.bob.post(self.url+"/play",json={})
        self.assertTrue(top(self.bob)["tags"].startswith("闪避"))
        self.assertEqual(top(self.guest)["id"],self.game["id"])
        self.assertNotIn("visits",top(self.guest))
        self.assertEqual(top(self.alice)["id"],related["id"])

    def test_unpublished(self):
        db.execute("UPDATE games SET published=NULL WHERE id=?",self.game["id"])
        self.assertEqual(len(self.feed(self.alice)),5)
        self.assertEqual(self.alice.post(self.url+"/reaction",json=dict(kind="save",enabled=True)).status_code,404)
        self.assertEqual(self.alice.post(self.url+"/comments",json={"text":"test"}).status_code,404)
        self.assertEqual(self.guest.get(self.url+"/comments").status_code,404)
