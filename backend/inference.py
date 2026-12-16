"""Provider adapters. Persist metering for each response, including invalid JSON."""
import json
from datetime import datetime, timezone
import re
from decimal import Decimal, InvalidOperation

import httpx

from . import config, db


class PlanError(Exception):
    """Safe to show to the task owner."""


def measure(task, role, usage):
    if not task:
        return
    incoming = usage.get("input_tokens", usage.get("prompt_tokens"))
    outgoing = usage.get("output_tokens", usage.get("completion_tokens"))
    if not all(type(n) is int and 0 <= n <= 10**10 for n in (incoming, outgoing)):
        incoming = outgoing = None
    cost = None
    if incoming is not None:
        try:
            prices = [Decimal(s) for s in (config.INPUT_RATE, config.OUTPUT_RATE)]
            if all(p.is_finite() and 0 <= p <= 10**6 for p in prices):
                cost = float((incoming * prices[0] + outgoing * prices[1]) / 10**6)
        except InvalidOperation:
            pass
        if not config.INPUT_RATE and not config.OUTPUT_RATE and config.MODEL_BASE in (
                "https://api.deepseek.com", "https://api.deepseek.com/v1"):
            rates = {"deepseek-flash": (.003, .15, .6), "deepseek-v4-pro": (.022, .66, 1.98)}
            if config.MODEL_NAME in rates:
                hit, miss, out = rates[config.MODEL_NAME]
                cached = usage.get("prompt_cache_hit_tokens", 0)
                if type(cached) is not int or not 0 <= cached <= incoming:
                    cached = 0
                now = datetime.now(timezone.utc)
                peak = now.weekday() < 5 and (1 <= now.hour < 4 or 6 <= now.hour < 10)
                cost = (cached*hit + (incoming-cached)*miss + outgoing*out) * (2 if peak else 1) / 1e6
    db.execute("INSERT INTO usage VALUES(?,?,?,?,?,?,?)",
               task, role, config.MODEL_NAME, incoming, outgoing, cost, db.now())


def infer(task, role, instructions, context, image=None):
    if not config.MODEL_KEY:
        raise PlanError("模型密钥未配置")
    prompt = json.dumps(context, ensure_ascii=False)
    chat = config.MODEL_API == "chat"
    if chat:
        content = prompt
        if image:
            content = [{"type": "text", "text": prompt},
                       {"type": "image_url", "image_url": {"url": image}}]
        payload = dict(messages=[dict(role="system", content=instructions), dict(role="user", content=content)],
                       max_tokens=4096)
        if config.MODEL_BASE in ("https://api.deepseek.com", "https://api.deepseek.com/v1"):
            payload.update(thinking={"type": "disabled"}, response_format={"type": "json_object"})
    else:
        content = [dict(type="input_text", text=prompt)]
        if image:
            content.append(dict(type="input_image", image_url=image))
        payload = dict(instructions=instructions, input=[dict(role="user", content=content)],
                       max_output_tokens=4096)
    if task:
        # Atomically reserve a call before it can leave the process, including
        # parallel roles, network failures and retries after a worker restart.
        changed = db.execute("""INSERT INTO model_budget(task,calls) VALUES(?,1)
                                ON CONFLICT(task) DO UPDATE SET calls=calls+1 WHERE calls<6""", task)
        if not changed:
            raise PlanError("模型预算已用完，每个生成任务最多 6 次请求")
    try:
        response = httpx.post(
            config.MODEL_BASE + ("/chat/completions" if chat else "/responses"),
            timeout=httpx.Timeout(120, connect=15),
            headers={"Authorization": "Bearer " + config.MODEL_KEY},
            json=dict(model=config.MODEL_NAME, **payload),
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise PlanError(f"模型请求失败 HTTP {exc.response.status_code}，请检查地址、模型、额度及密钥") from None
    except httpx.HTTPError:
        raise PlanError("模型连接失败或超时") from None
    try:
        data = response.json()
        measure(task, role, data.get("usage") or {})
        if chat:
            text = data["choices"][0]["message"]["content"]
        else:
            text = data.get("output_text") or next(
                c["text"] for msg in data["output"] for c in msg.get("content", [])
                if c.get("type") == "output_text")
        result = json.loads(re.sub(r"^\x60{3}(?:json)?|\x60{3}$", "", text.strip(), flags=re.I))
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (KeyError, ValueError, IndexError, TypeError, AttributeError, StopIteration):
        raise PlanError("模型没有返回有效 JSON 对象") from None
