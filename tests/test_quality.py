"""V2.2 tests. Only local programs, temporary storage and mocked network."""
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from uuid import NAMESPACE_URL, uuid5

import httpx

from backend import config, db, inference, quality, recheck, worker
from backend.program import Program
from tests.real_regression import PROMPTS


class QualityTest(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.multiple(config, DATA=Path(root), MODEL_KEY="", QA_DIR=""))
        db.initialize()
        db.execute("INSERT INTO users(id,name) VALUES('author','test')")

    def build(self, prompt, tid="caad"):
        with db.connect(write=True) as conn:
            task = worker.submit(conn, "author", prompt, mode="local")
            conn.execute("UPDATE tasks SET id=? WHERE id=?", (tid, task))
        worker.build(worker.claim())
        return self.report(tid)

    def report(self, tid):
        return json.loads(db.one("SELECT document FROM evaluations WHERE task=?", tid)["document"])

    def test_explicit_requirements(self):
        catch, shop, brick = [quality.extract(p) for p in PROMPTS]
        self.assertEqual(catch["explicit"], dict(title="极光接力", rule="catch", seconds=40, target=8, lives=3))
        self.assertEqual(shop["explicit"]["stages"], 2)
        self.assertEqual(brick["explicit"]["seconds"], 60)
        self.assertEqual(brick["effects"][0]["event"], "bounce")
        self.assertEqual(brick["effects"][0]["every"], 3)
        extra = quality.extract("波浪轨迹，每5秒获得2秒磁铁，每7秒触发3秒护盾，取消回血")
        self.assertEqual(extra["explicit"], {"wave":True})
        self.assertEqual([r.get("every") for r in extra["effects"]], [5,7,None])
        self.assertFalse(extra["effects"][2]["enabled"])

    def test_browser_modes(self):
        for mode, prompt in {
            "workshop":PROMPTS[1], "breakout":PROMPTS[2], "catch":PROMPTS[0],
            "jump":"跳跃20秒，4条命", "dodge":"波浪轨迹闪避25秒，3条命",
            "arena":"自由挑战40秒收集8颗星星", "snake":"贪吃蛇45秒达到6分",
            "hunt":"收集8颗星星，40秒，取消护盾",
        }.items():
            with self.subTest(mode=mode):
                tid = str(uuid5(NAMESPACE_URL, mode))
                doc = self.build(prompt, tid)
                self.assertEqual(doc["status"], "passed", doc.get("error"))
                self.assertEqual(doc["fields"]["rule"],mode)
                last = doc["attempts"][-1]
                self.assertTrue(all(c["passed"] for c in last["checks"]))
                metrics = last["metrics"]
                self.assertTrue(metrics["restart"])
                self.assertGreater(metrics["wins"],0)
                self.assertEqual(len(metrics["runs"]),3)
                self.assertEqual(metrics["runs"][0]["inputs"],0)
                if mode=="catch":
                    self.assertGreater(metrics["effects"][0]["observed"],0)
                    recheck.recheck(tid)
                    self.assertIn("重新构建", self.report(tid)["attempts"][-1]["report"])
                if mode=="breakout":
                    self.assertEqual(doc["attempts"][0]["action"],"修正机制")

    def test_three_attempts_with_runtime_defect(self):
        compile_original = Program.compile
        count = 0

        def compile_candidate(program, rule):
            nonlocal count
            count += 1
            # The second candidate passes static checks, but loses the event in JS.
            if count==2:
                return b"function respond(){}"
            return compile_original(program,rule)

        with patch.object(Program, "compile", compile_candidate):
            result = self.build("自由挑战40秒8分，每7秒触发2秒磁铁")
        self.assertEqual(result["status"],"passed",result)
        self.assertEqual([a["category"] for a in result["attempts"]], ["contract","runtime","pass"])
        self.assertIn("实际触发", result["attempts"][1]["report"])

    def test_shop_without_upgrade(self):
        doc = self.build("经营农场，60秒完成6单，取消升级")
        self.assertEqual(doc["status"], "passed", doc)
        self.assertEqual(doc["attempts"][0]["action"], "修正机制")
        self.assertFalse(doc["fields"]["upgrade"])
        program = json.loads(db.one("SELECT spec FROM versions")["spec"])["program"]
        self.assertFalse(any(a["upgrade"] for a in program["actions"]))

    def test_retry_limit_and_publication(self):
        failure = dict(ok=False, report="自动试玩未通关", metrics={"runs":[],"wins":0})
        with patch.object(worker,"check_browser",return_value=failure):
            result = self.build("跳跃30秒")
        self.assertEqual(result["status"],"failed")
        self.assertEqual([a["action"] for a in result["attempts"]], ["调整节奏","重新生成逻辑",""])
        self.assertFalse(db.one("SELECT * FROM games"))
        with db.connect(write=True) as conn:
            self.assertEqual(worker.publish(conn,"caad","author"),0)

    def test_adjustments_and_missing_evidence(self):
        with patch.object(worker,"check_browser",return_value=dict(ok=True,report="OK")):
            result = self.build("限时8秒接住100颗星星")
        self.assertEqual(len(result["attempts"]),1)
        self.assertEqual(result["status"],"failed")
        self.assertIn("QA 环境错误",result["error"])
        self.assertEqual(result["fields"]["target"],6)
        self.assertEqual(result["explicit"]["target"],100)
        self.assertEqual(len(result["adjustments"]),2)

    def test_atomic_budget(self):
        with db.connect(write=True) as conn:
            tid = worker.submit(conn, "author", "test", mode="model")

        def attempt(_):
            with self.assertRaises(inference.PlanError) as error:
                inference.infer(tid,"Coder","test",{})
            return str(error.exception)

        with patch.object(config,"MODEL_KEY","fixture"), patch.object(
            inference.httpx,"post",side_effect=httpx.ConnectError("offline")
        ) as post, ThreadPoolExecutor(max_workers=5) as pool:
            errors = list(pool.map(attempt,range(10)))
            self.assertEqual(post.call_count,6)
            self.assertEqual(sum("预算" in e for e in errors),4)
            self.assertEqual(db.one("SELECT calls FROM model_budget WHERE task=?",tid)["calls"],6)
