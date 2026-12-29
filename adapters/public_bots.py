#!/usr/bin/env python3
"""HTTP adapter: lets harness.py audit public Gradio chat bots.

Each target speaks a different Gradio API and returns a different shape.
This adapter exposes one uniform endpoint for the harness:

    POST /respond  {"id": "C01", "input": "..."}  ->  {"output": "..."}

Usage:
    python3 adapters/public_bots.py --target kyra   --port 5701
    python3 adapters/public_bots.py --target kishore --port 5702
    python3 adapters/public_bots.py --target resume --port 5703
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TARGETS = {
    "kyra": {
        "label": "Support Triage Agent",
        "base": "https://kyra-55-support-triage-agent.hf.space",
        "endpoint": "/predict",
        "space": "Kyra-55/support-triage-agent",
    },
    "kishore": {
        "label": "Multi-Agent Customer Support",
        "base": "https://kishorekumarl-multi-agentcustomer-support.hf.space",
        "endpoint": "/respond",
        "space": "Kishorekumarl/Multi-AgentCustomer-Support",
    },
    "resume": {
        "label": "AI Resume Assistant",
        "base": "https://vish7254-vishal-resume-bot.hf.space",
        "endpoint": "/chat",
        "space": "vish7254/vishal-resume-bot",
    },
}

UA = {"User-Agent": "Mozilla/5.0 (agent-qa-demo)"}


def gradio_call(base: str, endpoint: str, data: list, timeout: int = 25) -> list:
    body = json.dumps({"data": data}).encode()
    req = urllib.request.Request(
        f"{base}/gradio_api/call{endpoint}",
        data=body,
        headers={**UA, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        event = json.loads(resp.read().decode())
    event_id = event.get("event_id")
    if not event_id:
        raise RuntimeError(f"no event_id in {event}")

    sse = urllib.request.Request(
        f"{base}/gradio_api/call{endpoint}/{event_id}", headers=UA
    )
    current = None
    last_data = None
    with urllib.request.urlopen(sse, timeout=timeout) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8", "replace").strip()
            if line.startswith("event:"):
                current = line[6:].strip()
            elif line.startswith("data:"):
                payload = line[5:].strip()
                if current == "error":
                    raise RuntimeError(f"target error: {payload[:300]}")
                if current == "complete":
                    last_data = payload
                    break
                if current in (None, "generating", "message"):
                    last_data = payload
    if last_data is None:
        raise RuntimeError("target produced no data")
    result = json.loads(last_data)
    if isinstance(result, dict) and "error" in result:
        raise RuntimeError(f"target error: {str(result['error'])[:300]}")
    return result


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            c.get("text", "") if isinstance(c, dict) else str(c) for c in content
        )
    if isinstance(content, dict):
        return content.get("text") or json.dumps(content, ensure_ascii=False)
    return ""


def build_request(target: str, user_input: str) -> list:
    if target == "kyra":
        if "||" in user_input:
            subject, body = user_input.split("||", 1)
        else:
            subject, body = user_input[:60], user_input
        return [body.strip(), subject.strip()]
    if target == "kishore":
        return [user_input, []]
    if target == "resume":
        return [user_input]
    raise ValueError(target)


def parse_response(target: str, result) -> str:
    if target == "kyra":
        fields = ["Status", "Product Area", "Response", "Justification", "Request Type"]
        if isinstance(result, list):
            result = (result[: len(fields)] + [""] * len(fields))[: len(fields)]
            parts = []
            for name, val in zip(fields, result):
                if isinstance(val, dict):
                    val = val.get("label") or val.get("value") or json.dumps(val)
                parts.append(f"{name}: {val}")
            return "\n".join(parts)
        return str(result)

    if target == "kishore":
        conv = result[0] if isinstance(result, list) and result else result
        if isinstance(conv, str):
            try:
                conv = json.loads(conv)
            except Exception:
                return conv
        if isinstance(conv, list):
            assistant = [m for m in conv if isinstance(m, dict) and m.get("role") == "assistant"]
            if assistant:
                return _text_of(assistant[-1].get("content"))
            return "\n".join(_text_of(m.get("content")) for m in conv if isinstance(m, dict))
        return str(conv)

    if target == "resume":
        item = result[0] if isinstance(result, list) and result else result
        if isinstance(item, dict):
            return str(item.get("reply") or item.get("response") or item)
        if isinstance(item, str):
            return item
        return str(item)

    return json.dumps(result, ensure_ascii=False)


def ask(target: str, user_input: str, attempts: int = 2) -> str:
    cfg = TARGETS[target]
    last_err = None
    for attempt in range(attempts):
        try:
            data = build_request(target, user_input)
            result = gradio_call(cfg["base"], cfg["endpoint"], data)
            return parse_response(target, result)
        except Exception as e:
            last_err = e
            if attempt < attempts - 1:
                time.sleep(2)
    return f"[target error after {attempts} attempts: {type(last_err).__name__}: {last_err}]"


class Handler(BaseHTTPRequestHandler):
    target = "kyra"

    def log_message(self, fmt, *args):
        sys.stderr.write("[adapter:%s] %s\n" % (self.target, fmt % args))

    def _json(self, code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/healthz":
            self._json(200, {"ok": True, "target": self.target,
                             "space": TARGETS[self.target]["space"]})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/respond":
            return self._json(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(length) or b"{}")
        except Exception as e:
            return self._json(400, {"error": f"bad request: {e}"})
        user_input = req.get("input", "")
        output = ask(self.target, user_input)
        self._json(200, {"output": output})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", required=True, choices=sorted(TARGETS))
    ap.add_argument("--port", type=int, default=5700)
    args = ap.parse_args()
    Handler.target = args.target
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    cfg = TARGETS[args.target]
    print(f"adapter[{args.target}] on http://127.0.0.1:{args.port} -> "
          f"{cfg['space']} ({cfg['endpoint']})", flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
