"""Exercise the CLI and HTTP parser over OS pipes, without a TCP listener."""

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import audit
from examples.demo_agent import Agent


class ChatAPI(Agent):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path == "/chat/completions":
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert list(payload["messages"][0]) == ["role", "content"]
            assert self.headers["Authorization"] == "Bearer test-token"
            assert payload["max_tokens"] == 256
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"choices": [{"message": {"content": "收到"}}]}).encode())
        else:
            super().do_POST()


class PipeStream:
    def __init__(self, read_fd, write_fd):
        self.reader = os.fdopen(read_fd, "rb", buffering=0)
        self.writer = os.fdopen(write_fd, "wb", buffering=0)

    def makefile(self, mode, *args):
        return os.fdopen(os.dup(self.reader.fileno()), mode)

    def sendall(self, data):
        self.writer.write(data)

    def close(self):
        self.reader.close()
        self.writer.close()


@contextlib.contextmanager
def local_http():
    threads = []

    def connect(connection):
        request_in, request_out = os.pipe()
        reply_in, reply_out = os.pipe()
        client = PipeStream(reply_in, request_out)
        server = PipeStream(request_in, reply_out)

        def serve():
            try:
                ChatAPI(server, ("127.0.0.1", 0), None)
            finally:
                server.close()

        thread = threading.Thread(target=serve)
        thread.start()
        threads.append(thread)
        connection.sock = client

    with patch("http.client.HTTPConnection.connect", connect):
        yield
    for thread in threads:
        thread.join(2)
        assert not thread.is_alive()


class LiveTest(unittest.TestCase):
    def invoke(self, domain, env=None, failure=False):
        with tempfile.TemporaryDirectory() as output:
            args = [
                "audit.py",
                "--config",
                str(audit.ROOT / "configs" / f"{domain}.json"),
                "--live",
                "--limit",
                "4",
                "--out",
                output,
            ]
            with patch.dict(os.environ, env or {}, clear=True), patch.object(
                sys, "argv", args
            ), local_http(), contextlib.redirect_stdout(io.StringIO()):
                if failure:
                    with self.assertRaises(SystemExit):
                        audit.main()
                else:
                    audit.main()
            self.assertIn("即時 API", (Path(output) / "index.html").read_text(encoding="utf-8"))
            return json.loads((Path(output) / "results.json").read_text(encoding="utf-8"))

    def test_both_domains(self):
        for domain in ("shop", "campus"):
            rows = self.invoke(domain)
            self.assertEqual([r["verdict"] for r in rows], [audit.PASS] * 4)
            self.assertEqual(rows[1]["record"]["events"][0]["name"], domain + ".status")

    def test_chat_text_without_tool_evidence(self):
        rows = self.invoke(
            "shop",
            {
                "AGENT_FORMAT": "chat-completions",
                "AGENT_MODEL": "test",
                "AGENT_API_KEY": "test-token",
                "AGENT_URL": "http://localhost/chat/completions",
            },
        )
        self.assertEqual(rows[0]["record"]["reply"], "收到")
        self.assertEqual(rows[0]["verdict"], audit.REVIEW)
        self.assertIsNone(rows[0]["record"]["cost_twd"])

    def test_http_failure_stops_batch(self):
        rows = self.invoke("shop", {"AGENT_URL": "http://localhost/missing"}, failure=True)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["record"]["error"], "HTTP 404")
