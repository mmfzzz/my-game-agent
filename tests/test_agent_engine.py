"""V2.1 routing, model protocol, dependency isolation and generated code checks."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from pydantic import ValidationError

from backend import config, db, store, worker
from backend.economy import Economy, local_shop
from backend.inference import PlanError
from backend.orchestration import Workflow
from backend.planner import Mission, Spec, local_plan, plan
from backend.program import Program


class EngineTest(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.multiple(config, DATA=Path(root), MODEL_API="chat", MODEL_KEY="fixture",
                                        QA_DIR="", MODEL_NAME="fixture"))
        db.initialize()
        db.execute("INSERT INTO users(id,name) VALUES('owner','tester')")
        with db.connect(write=True) as conn:
            self.tid = worker.submit(conn, "owner", "《田园》经营农场，60 秒完成 6 单")

    def test_parallel_model_plan_and_program(self):
        # A barrier guarantees this test fails if the two independent
        # model roles are serialized. No calls leave the process.
        rendezvous = threading.Barrier(2, timeout=6)
        spec = local_plan("《田园》经营农场，60 秒完成 6 单")

        def provider(url, **opts):
            message = opts["json"]["messages"]
            role = message[0]["content"]
            inputs = json.loads(message[1]["content"])
            if "主控 Agent" in role:
                data = dict(**spec, mission=dict(objective="交付农产品", brief="将小麦磨成面粉",
                                                  stages=2, reuse=False))
            elif "审查员" in role:
                self.assertNotIn("mission", inputs["proposal"])
                data = spec
            elif "节奏设计师" in role:
                rendezvous.wait()
                data = dict(phases=[dict(title="清晨",pace=1,extra=0),dict(title="午市",pace=1,extra=2)])
            else:
                self.assertIn("将小麦磨成面粉", inputs["prompt"])
                rendezvous.wait()
                data = {"resources":["小麦","面粉"], "hint":"收获、磨粉、交货",
                        "actions":[dict(label="收获",delta=[3,0]),dict(label="磨粉",delta=[-2,1]),
                                   dict(label="交货",delta=[0,-1],reward=3)]}
            return httpx.Response(200,request=httpx.Request("POST",url),
                                  json=dict(choices=[dict(message=dict(content=json.dumps(data)))],
                                            usage=dict(prompt_tokens=5,completion_tokens=10)))

        with patch("backend.inference.httpx.post", side_effect=provider):
            worker.build(worker.claim())
        row = db.one("SELECT * FROM tasks WHERE id=?", self.tid)
        self.assertEqual(row["state"],"succeeded",row["error"])
        flow = json.loads(db.one("SELECT document FROM workflows WHERE task=?", self.tid)["document"])
        nodes = {n["name"]:n for n in flow["nodes"]}
        self.assertEqual(flow["objective"], "交付农产品")
        self.assertTrue(all(n["state"]=="done" for n in nodes.values()))
        self.assertEqual(set(nodes["Builder"]["needs"]), {"Economy","Pacing","Designer"})
        self.assertGreaterEqual(nodes["Builder"]["started"],max(nodes[n]["finished"] for n in nodes["Builder"]["needs"]))
        self.assertEqual({r["role"] for r in db.rows("SELECT role FROM usage")},{"Planner","Balance","Economy","Pacing"})
        code = store.get(f"games/{self.tid}/logic.js").decode()
        self.assertIn("state.stock[0] < 2",code)
        self.assertNotIn("收获",code)
        self.assertIn("午市",store.get(f"games/{self.tid}/level.js").decode())

    def test_failure_blocks_dependent_jobs(self):
        flow = Workflow(self.tid,Spec.model_validate(local_plan("打砖块")),Mission(),lambda *_:None)
        def fail(_):
            raise PlanError("失败")
        flow.add("Coder","程序",[],fail)
        flow.add("Builder","构建",["Coder"],lambda _: self.fail("不能构建"))
        flow.add("Publisher","保存",["Builder"],lambda _: self.fail("不能发布"))
        with self.assertRaises(PlanError):
            flow.run()
        self.assertEqual([n["state"] for n in flow.document["nodes"]],["failed","skipped","skipped"])

    def test_invalid_phase_count(self):
        with self.assertRaisesRegex(PlanError, "阶段数"):
            plan("分12个阶段经营工厂",None,"local",lambda *_:None)

    def test_economy_contract(self):
        data = local_shop("经营咖啡店",None)
        data["actions"][0]["label"] = "<script>"
        code = Economy.model_validate(data).compile("workshop")
        self.assertNotIn(b"script",code)
        data["actions"][0]["delta"] = [1,-1,0]
        with self.assertRaises(ValidationError):
            Economy.model_validate(data)
        with self.assertRaises(ValidationError):
            Mission.model_validate({"stages":99,"command":"untrusted"})

    def test_stage_count_and_guards(self):
        spec, mission = plan("经营工厂，分3个阶段，60秒完成6单",None,"local",lambda *_:None)
        self.assertEqual((mission.stages,spec.target),(3,6))
        p = Program(hint="后期护盾",rules=[dict(on="second",every=5,when="always",do="shield",
                                               value=2,after=10,minScore=3)])
        self.assertIn("t>=10 && score>=3",p.compile("hunt").decode())
        with self.assertRaises(PlanError):
            p.compile("jump")
