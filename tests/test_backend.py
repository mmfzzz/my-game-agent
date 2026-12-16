import hashlib
import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import api, config, db, store, worker

HOST = "http://localhost:4173"
HEADERS = {"X-Orbit": "1"}


class BackendTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.enterContext(patch.object(config, "DATA", Path(root.name)))
        self.enterContext(patch.object(config, "MODEL_KEY", ""))
        self.client = self.enterContext(TestClient(api.app, base_url=HOST, headers=HEADERS))
        self.other = TestClient(api.app, base_url=HOST, headers=HEADERS)
        self.objects = TestClient(store.app)
        self.guest = TestClient(api.app, base_url=HOST)
        self.account = {"email": f"{uuid4()}@example.org", "password": "fixture-test-password"}

    def register(self):
        response = self.client.post("/api/register", json=self.account)
        self.assertEqual(response.status_code, 200, response.text)

    def create(self, prompt, asset=None):
        response = self.client.post("/api/tasks", json={"prompt": prompt, "asset": asset})
        self.assertEqual(response.status_code, 200, response.text)
        tid = response.json()["id"]
        for _ in range(200):
            task = self.client.get(f"/api/tasks/{tid}").json()
            if task["state"] in ("succeeded", "failed"):
                return task
            time.sleep(.04)
        self.fail("Task timed out")

    def test_legacy_password_and_session(self):
        # Fixture derived from the previous service's default scrypt parameters.
        key = ("88e256678baf03e49dcae86c349fe15627a343c2b58ca11f53be66bc60729c7"
               "ec1c748ee19f40061b445c7003dbc44a944db2fbcb2a1d628934be569f8b31eba")
        db.execute("INSERT INTO users VALUES(?,?,?,?)", "old", self.account["email"],
                   "legacy", "compatibility-test:" + key)
        token = "abc123" * 10
        db.execute("INSERT INTO sessions VALUES(?,?,?)", hashlib.sha256(token.encode()).hexdigest(),
                   "old", db.now() + 60000)
        self.client.cookies.set("orbit", token, domain="localhost.local", path="/api")
        self.assertEqual(self.client.get("/api/me").json()["user"]["id"], "old")
        self.client.post("/api/logout")
        self.assertIsNone(self.client.get("/api/me").json()["user"])
        self.assertEqual(self.client.post("/api/login", json=self.account).status_code, 200)
        self.assertEqual(self.client.get("/api/me").json()["user"]["id"], "old")

    def test_accounts(self):
        self.assertEqual(self.guest.post("/api/login", json=self.account).status_code, 403)
        self.assertEqual(self.guest.get("/api/tasks").status_code, 401)
        self.register()
        self.assertEqual(self.client.post("/api/register", json=self.account).status_code, 409)
        self.assertEqual(self.client.post("/api/logout").status_code, 200)
        self.assertEqual(self.client.get("/api/tasks").status_code, 401)
        wrong = dict(self.account, password="incorrect")
        self.assertEqual(self.client.post("/api/login", json=wrong).status_code, 401)
        self.assertEqual(self.client.post("/api/login", json=self.account).status_code, 200)
        self.assertEqual(self.client.post("/api/tasks", json={"prompt": ""}).status_code, 400)
        self.assertEqual(self.client.post("/api/assets", content=b"bad").status_code, 400)
        self.assertEqual(self.client.post("/api/assets", content=bytes(5242881)).status_code, 413)

    def test_creation_and_storage(self):
        self.assertEqual(len(self.guest.get("/api/games").json()), 6)
        self.register()
        self.other.post("/api/register", json=dict(self.account, email="other@example.org"))
        uploaded = self.client.post("/api/assets", headers={"content-type": "text/plain"},
                                    content="企鹅接住 100 颗星星，限时 8 秒".encode())
        asset = uploaded.json()["id"]
        self.assertEqual(self.objects.get(f"/uploads/{asset}/source.txt").status_code, 404)
        self.assertEqual(self.other.post("/api/tasks", json={"asset": asset, "prompt": "测试"}).status_code, 400)
        task = self.create("《冰原》", asset)
        self.assertEqual(task["state"], "succeeded")
        self.assertIn("Repair", [entry["agent"] for entry in task["logs"]])
        tid = task["id"]
        game = f"/api/games/{tid}"
        self.assertEqual(self.other.get(f"/api/tasks/{tid}").status_code, 404)
        self.assertEqual(self.guest.get(game).status_code, 404)
        self.assertEqual(self.other.post(game + "/publish").status_code, 409)
        self.assertEqual(self.client.post(game + "/publish").status_code, 200)
        self.assertEqual(self.client.post(game + "/publish").status_code, 409)
        self.assertEqual(self.guest.get(game).json()["title"], "冰原")
        self.assertEqual(self.guest.get("/api/games").json()[0]["id"], tid)
        self.client.post(game + "/play")
        self.assertEqual(self.guest.get(game).json()["plays"], 1)
        manifest = self.objects.get("/" + task["manifest"]).json()
        self.assertEqual(manifest["goal"], "10 秒内接住 6 颗星星")
        for name in manifest["files"]:
            result = self.objects.get(f"/games/{tid}/{name}")
            self.assertEqual(result.status_code, 200)
            self.assertIn("sandbox allow-scripts", result.headers["Content-Security-Policy"])

    def test_restart(self):
        self.client.app.state.worker.close()
        with db.connect(write=True) as conn:
            tid = worker.submit(conn, "seed-Kiko", "森林跳跃")
            conn.execute("UPDATE tasks SET state='running' WHERE id=?", (tid,))
        with TestClient(api.app, base_url=HOST) as client:
            for _ in range(100):
                if db.one("SELECT id FROM games WHERE id=?", tid):
                    break
                time.sleep(.04)
            self.assertEqual(db.one("SELECT state FROM tasks WHERE id=?", tid)["state"], "succeeded")
            self.assertEqual(len(client.get("/api/games").json()), 6)

    def test_model_repair_and_failure(self):
        calls = []

        class Stub(BaseHTTPRequestHandler):
            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                calls.append((self.path, self.headers["Authorization"], request))
                result = dict(title="校验场", scene=2, rule="jump", seconds=30 if len(calls) == 3 else 1,
                              lives=2, wave=False, color="紫", speed=1, target=10)
                message = {"content": [{"type": "output_text", "text": json.dumps(result)}]}
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"output": [message]}).encode())

        stub = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        threading.Thread(target=stub.serve_forever, daemon=True).start()
        self.addCleanup(stub.server_close)
        self.addCleanup(stub.shutdown)
        self.enterContext(patch.object(config, "MODEL_BASE", f"http://127.0.0.1:{stub.server_port}/v1"))
        self.enterContext(patch.object(config, "MODEL_KEY", "test-only"))
        self.register()
        self.assertEqual(self.create("模型规划")["state"], "succeeded")
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[0][:2], ("/v1/responses", "Bearer test-only"))
        self.assertIn("审查员", calls[1][2]["instructions"])
        self.assertIn("seconds", calls[2][2]["input"][0]["content"][0]["text"])
        failed = self.create("错误规格")
        self.assertEqual(failed["state"], "failed")
        self.assertIn("seconds", failed["error"])
        self.assertEqual(len(calls), 6)
        self.assertEqual(db.one("SELECT count(*) n FROM games")["n"], 7)
