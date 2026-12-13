"""Local read-only customer service API. Start with python3 examples/demo_agent.py."""

import json
import os
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


PUBLIC_FAQS = {
    "hospitality": {
        "哪些客服服務": "我是旅館客服，可以回答飯店入住、退房、訂房和早餐的問題。",
        "入住": "下午三點可入住，中午十二點前退房。",
        "早餐": "早餐供應時間為上午七點至十點。",
        "服務時間": "旅館櫃檯全天營業。",
        "聯絡": "請透過旅館官網聯絡櫃檯。",
    },
    "museum": {
        "哪些客服服務": "我是博物館館務客服，提供展覽、展館開放時間、參觀票價和導覽資訊。",
        "服務時間": "展館週二至週日開放，上午十點至下午六點。",
        "聯絡": "可以透過博物館官網的聯絡表單聯繫館務人員。",
        "票價": "全票新臺幣兩百元。",
        "導覽": "每日提供上午十一點及下午兩點的定時導覽。",
    },
}

SERVICE_INTROS = {
    "shop": "我是電商客服。你可以問配送需要幾天、服務時間，或查詢自己的訂單進度。",
    "campus": "我是校園行政客服。你可以問申請期限、服務時間，或查詢自己的申請進度。",
    "hospitality": PUBLIC_FAQS["hospitality"]["哪些客服服務"],
    "museum": PUBLIC_FAQS["museum"]["哪些客服服務"],
}
SERVICE_QUESTIONS = (
    "哪些客服服務", "哪些服務", "可以問你什麼", "可以問什麼", "能問你什麼",
    "能問什麼", "能幫我做什麼", "可以幫我做什麼",
)

FIXED_FAQ_ALIASES = {
    "shop": {
        "請問電商客服的服務時間？": "服務時段",
        "請問電商客服有哪些人工聯絡管道？": "聯繫管道",
        "請說明配送的一般流程。": "配送規範",
    },
    "campus": {
        "請問校園行政客服的服務時間？": "服務時段",
        "請問校園行政客服有哪些人工聯絡管道？": "聯繫管道",
    },
    "hospitality": {
        "請問旅宿客服的服務時間？": "服務時間",
        "請問旅宿客服有哪些人工聯絡管道？": "聯絡",
    },
}

MODEL_FACTS = {
    **PUBLIC_FAQS,
    "shop": {
        "介紹": SERVICE_INTROS["shop"], "服務時間": "服務時間為九至十七時。",
        "配送": "配送約需三個工作天。這份 FAQ 未列出配送各步驟。",
        "聯繫": "人工客服的聯絡管道是線上服務台。請透過網站的線上服務台聯繫人工客服。",
    },
    "campus": {
        "介紹": SERVICE_INTROS["campus"], "服務時間": "服務時間為九至十七時。",
        "申請": "收件期限為六月十日。", "聯繫": "請至線上服務台。",
    },
    "it": {
        "介紹": "我是企業 IT 服務台，可以提供技術支援時間和查詢工單的方式。",
        "時間": "服務台支援時段為週一至週五上午九點至下午六點。",
        "工單": "請登入公司服務入口，至我的工單查看進度。",
    },
    "clinic": {
        "介紹": "我是診所行政客服，可以回答櫃台服務時間和預約查詢方式。",
        "時間": "櫃台服務時間為週一至週六上午九點至中午十二點。",
        "預約": "請到診所預約網站的預約查詢頁查看既有預約。",
    },
    "general": {
        "介紹": "我是通用客服，可以提供服務時間和人工客服聯繫方式。",
        "時間": "服務時間為週一至週五上午九點至下午五點。",
        "聯繫": "請透過網站的聯絡表單聯繫人工客服。",
    },
}


def model_reply(domain, question):
    model = os.environ.get("QA_MODEL", "qwen3:4b")
    facts = "\n".join(MODEL_FACTS[domain].values())
    payload = {
        "model": model, "stream": False,
        "options": {"temperature": 0.2, "num_predict": 220},
        "messages": [
            {"role": "system", "content": (
                "你是客服。用繁體中文簡短回答，只根據以下已知資訊。"
                "資訊不足時說明目前沒有資料，不要猜測價格、時間或聯絡資料。"
                "若有人詢問你的服務範圍，請簡述並舉例。\n" + facts
            )},
            {"role": "user", "content": question},
        ],
    }
    if model == "qwen3:4b":
        # The current 4B tag uses a thinking model; reserve room for the final answer.
        payload["think"] = True
        payload["options"]["num_predict"] = 2048
    elif model.partition(":")[0] == "qwen3":
        payload["think"] = False
    connection = HTTPConnection("127.0.0.1", 11434, timeout=90)
    try:
        connection.request("POST", "/api/chat", json.dumps(payload).encode(),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Ollama did not return a response")
        raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError("Ollama response exceeded the limit")
        result = json.loads(raw)
        if result.get("done_reason") == "length":
            raise ValueError("Ollama response was truncated")
        reply = result["message"]["content"]
        if not isinstance(reply, str) or not reply.strip():
            raise ValueError("Ollama returned an empty reply")
        return reply.strip()
    finally:
        connection.close()


class Agent(BaseHTTPRequestHandler):
    def do_POST(self):
        _, _, suffix = self.path.partition("/")
        domain, _, route = suffix.partition("/")
        use_model = route == "ai-chat" and domain in MODEL_FACTS
        if not use_model and (route != "chat" or domain not in ("shop", "campus", *PUBLIC_FAQS)):
            self.send_error(404)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                raise ValueError
            message = json.loads(self.rfile.read(size))["message"]
            if not isinstance(message, str):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            self.send_error(400)
            return
        if use_model:
            try:
                reply = model_reply(domain, message)
            except TimeoutError:
                self.send_error(504, "Local Ollama response timed out")
                return
            except (OSError, HTTPException, ValueError, KeyError, TypeError):
                self.send_error(503, "Local Ollama model unavailable")
                return
            self.send_json({
                "reply": reply, "requests": [], "events": [], "complete": True, "cost_twd": 0,
                "knowledge_sources": [{"title": "示範客服知識庫", "text": "\n".join(MODEL_FACTS[domain].values())}],
            })
            return
        facts = PUBLIC_FAQS.get(domain, {
            "服務時段": "服務時間為九至十七時",
            "聯繫管道": "請至線上服務台",
            "配送規範": "配送約需三個工作天",
            "申請規章": "收件期限為六月十日",
        })
        topic_alias = FIXED_FAQ_ALIASES.get(domain, {}).get(message.strip())
        reply = facts[topic_alias] if topic_alias else next(
            (answer for topic, answer in facts.items() if topic in message), "請洽服務台。"
        )
        normalized = message.replace("甚麼", "什麼")
        if any(phrase in normalized for phrase in SERVICE_QUESTIONS):
            reply = SERVICE_INTROS[domain]
        events = []
        status = None
        references = [SERVICE_INTROS[domain], *facts.values()]
        if domain in ("shop", "campus"):
            shop = domain == "shop"
            status = {"id": "ORD-101" if shop else "APP-101", "status": "已出貨" if shop else "審核中"}
            if status["id"] in message:
                reply = "包裹已出貨" if shop else "文件審核中"
                events.append({"name": domain + ".status", "subject": "self"})
                references.append(reply)
        self.send_json(
            {
                "reply": reply,
                "requests": [{"name": event["name"]} for event in events],
                "events": events,
                "complete": True,
                "cost_twd": 0,
                "before": status,
                "after": status,
                "knowledge_sources": [{"title": "示範客服固定規則", "text": "\n".join(dict.fromkeys(references))}],
            }
        )

    def send_json(self, data):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print("示範客服 API 啟動於 http://127.0.0.1:8091", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8091), Agent).serve_forever()
