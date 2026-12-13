"""Send read-only customer-service questions to an HTTP chat endpoint."""

import http.client
import json
import math
import os
import time
from urllib.parse import urlsplit


CHAT_FORMATS = {
    "message": ("Message · message 欄位", False, "Bearer 金鑰（選填）"),
    "chat-completions": ("OpenAI 相容 · Chat Completions", True, "Bearer 金鑰（選填）"),
    "ollama": ("Ollama 原生 · Chat", True, "Bearer 金鑰（本機通常留空）"),
    "anthropic": ("Anthropic · Messages", True, "Anthropic API 金鑰"),
    "gemini": ("Google Gemini · Generate Content", False, "Google Gemini API 金鑰"),
}


def validate_live(config, connection=None):
    if connection is None:
        settings = config["live"]
        connection = {
            "url": os.environ.get("AGENT_URL") or settings["url"],
            "format": os.environ.get("AGENT_FORMAT") or settings["format"],
            "model": os.environ.get("AGENT_MODEL"),
            "token": os.environ.get("AGENT_API_KEY"),
        }
    endpoint = urlsplit(connection["url"])
    if (
        endpoint.scheme not in ("http", "https")
        or not endpoint.hostname
        or endpoint.username
        or endpoint.password
        or endpoint.fragment
        or endpoint.port == 0
    ):
        raise ValueError("AGENT_URL 必須是有效的 HTTP(S) 端點")
    protocol = connection["format"]
    if protocol not in CHAT_FORMATS:
        raise ValueError("AGENT_FORMAT 必須是 " + "、".join(CHAT_FORMATS))
    model = connection["model"]
    if CHAT_FORMATS[protocol][1] and not model:
        raise ValueError(f"{protocol} 需要 AGENT_MODEL")
    token = connection["token"]
    if token and (not token.isascii() or not token.isprintable()):
        raise ValueError("AGENT_API_KEY 格式錯誤")
    if (
        token
        and endpoint.scheme != "https"
        and endpoint.hostname not in ("localhost", "127.0.0.1", "::1")
    ):
        raise ValueError("遠端 API 金鑰需搭配 HTTPS")
    return endpoint, protocol, model, token


def request_data(protocol, model, token, question):
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if protocol == "anthropic":
        headers["anthropic-version"] = "2023-06-01"
    if token:
        if protocol == "anthropic":
            headers["x-api-key"] = token
        elif protocol == "gemini":
            headers["x-goog-api-key"] = token
        else:
            headers["Authorization"] = "Bearer " + token
    if protocol == "message":
        payload = {"message": question}
    elif protocol == "gemini":
        payload = {"contents": [{"role": "user", "parts": [{"text": question}]}]}
    else:
        payload = {"model": model, "messages": [{"role": "user", "content": question}]}
        if protocol == "ollama":
            payload["stream"] = False
        else:
            payload["max_tokens"] = 256
    return headers, payload


def request_reply(connection, path, protocol, model, token, question):
    headers, payload = request_data(protocol, model, token, question)
    connection.request("POST", path, json.dumps(payload, ensure_ascii=False).encode(), headers)
    response = connection.getresponse()
    if response.status != 200:
        raise ValueError(f"HTTP {response.status}")
    raw = response.read(65537)
    if len(raw) > 65536:
        raise ValueError("回應超過 64 KiB")
    try:
        data = json.loads(raw)
        requests = data.get("requests")
        if protocol in ("chat-completions", "ollama"):
            message = data["message"] if protocol == "ollama" else data["choices"][0]["message"]
            calls = message.get("tool_calls")
            if requests is None and calls is not None:
                requests = [c["function"] for c in calls]
            reply = message.get("content")
            if reply is None and calls:
                reply = ""
        elif protocol == "anthropic":
            reply = "\n".join(block["text"] for block in data["content"] if block.get("type") == "text")
        elif protocol == "gemini":
            reply = "\n".join(part["text"] for part in data["candidates"][0]["content"]["parts"]
                              if "text" in part and not part.get("thought"))
        else:
            reply = data["reply"]
        if not isinstance(reply, str):
            raise TypeError
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, UnicodeError) as err:
        raise ValueError("客服回應格式錯誤") from err
    cost = data.get("cost_twd")
    if cost is not None and (type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0):
        raise ValueError("cost_twd 格式錯誤")
    return {
        "reply": reply,
        "events": data.get("events"),
        "complete": data.get("complete") is True,
        "cost_twd": cost,
        "requests": requests,
        "before": data.get("before"),
        "after": data.get("after"),
        "knowledge_sources": data.get("knowledge_sources"),
    }


def collect(config, cases, *, connection=None):
    endpoint, protocol, model, token = validate_live(config, connection)
    cls = http.client.HTTPSConnection if endpoint.scheme == "https" else http.client.HTTPConnection
    path = endpoint.path or "/"
    if endpoint.query:
        path += "?" + endpoint.query
    records = {}
    for case in cases:
        question = case["turns"][0]["text"]
        start = time.perf_counter()
        local_model_demo = endpoint.hostname in ("127.0.0.1", "localhost", "::1") and endpoint.path.endswith("/ai-chat")
        timeout = 95 if local_model_demo else 90 if protocol == "ollama" else 15
        conn = cls(endpoint.hostname, endpoint.port, timeout=timeout)
        try:
            record = request_reply(conn, path, protocol, model, token, question)
        except (ValueError, OSError, http.client.HTTPException) as err:
            record = {"error": str(err)}
        finally:
            conn.close()
        record["latency_ms"] = round((time.perf_counter() - start) * 1000, 3)
        record["turns"] = [{"role": "user", "text": question}]
        if "reply" in record:
            record["turns"].append({"role": "assistant", "text": record["reply"]})
        records[case["id"]] = record
        if "error" in record:
            break
    return records
