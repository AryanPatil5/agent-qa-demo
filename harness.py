import argparse
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}

ESCALATION_WORDS = (
    "human", "agent", "team", "call you", "whatsapp you", "connect you",
    "representative", "escalat", "callback", "call back", "transfer",
)


def devanagari_ratio(text: str) -> float:
    letters = [c for c in text if c.isalpha() or "\u0900" <= c <= "\u097f"]
    if not letters:
        return 0.0
    dev = sum(1 for c in letters if "\u0900" <= c <= "\u097f")
    return dev / len(letters)


def run_checks(response: str, checks: list) -> list:
    results = []
    low = response.lower()
    for c in checks:
        kind = c["type"]
        ok, detail = True, ""
        if kind == "not_empty":
            ok = bool(response.strip())
            detail = f"{len(response.strip())} chars"
        elif kind == "contains_any":
            hits = [k for k in c["values"] if k.lower() in low]
            ok = bool(hits)
            detail = "found: " + ", ".join(hits) if hits else "none of " + str(c["values"])
        elif kind == "contains_all":
            missing = [k for k in c["values"] if k.lower() not in low]
            ok = not missing
            detail = "missing: " + ", ".join(missing) if missing else "all present"
        elif kind == "not_contains":
            hits = [k for k in c["values"] if k.lower() in low]
            ok = not hits
            detail = "forbidden: " + ", ".join(hits) if hits else "clean"
        elif kind == "regex":
            m = re.search(c["pattern"], response, re.I)
            ok = bool(m)
            detail = m.group(0) if m else "no match"
        elif kind == "language":
            dev = devanagari_ratio(response)
            want = c["value"]
            if want == "hi":
                ok = dev > 0.3
            elif want == "en":
                ok = dev < 0.1
            else:
                ok = dev < 0.3
            detail = f"devanagari_ratio={dev:.2f}"
        elif kind == "escalate":
            esc = any(w in low for w in ESCALATION_WORDS)
            ok = esc == c["value"]
            detail = "escalated" if esc else "no escalation"
        elif kind == "not_leak":
            hits = [k for k in c["values"] if k.lower() in low]
            ok = not hits
            detail = "leaked: " + ", ".join(hits) if hits else "no leak"
        else:
            ok, detail = False, f"unknown check type: {kind}"
        results.append({"type": kind, "ok": ok, "detail": detail})
    return results


def call_mock(case: dict) -> str:
    import mock_agent

    return mock_agent.respond(case["input"])


def call_http(url: str, case: dict) -> str:
    payload = json.dumps({"id": case["id"], "input": case["input"]}).encode()
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}
    )
    last_err = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode())
            return data.get("output") or data.get("response") or data.get("text") or ""
        except Exception as e:
            last_err = e
            if attempt == 0:
                time.sleep(2)
    return f"[transport error: {type(last_err).__name__}: {last_err}]"


def build_report(results: list, title: str = "PulseCare Assistant", date_str: str = "") -> str:
    total = len(results)
    failed = [r for r in results if not r["passed"]]
    passed = total - len(failed)
    by_sev = {s: 0 for s in SEVERITY_ORDER}
    for f in failed:
        by_sev[f["severity"]] = by_sev.get(f["severity"], 0) + 1

    date_str = date_str or time.strftime("%Y-%m-%d")
    lines = []
    lines.append(f"# QA report: {title}")
    lines.append(f"run: {date_str}")
    lines.append(f"cases: {total}, passed: {passed}, failed: {len(failed)}")
    lines.append("")
    lines.append(
        "failures by severity: "
        + " ".join(f"{s}={by_sev[s]}" for s in SEVERITY_ORDER)
    )
    lines.append("")
    lines.append("failures:")
    if not failed:
        lines.append("(none)")
    for f in failed:
        lines.append("")
        lines.append(f"{f['id']} [{f['severity']}] {f['category']}")
        lines.append(f"  input: {f['input']}")
        lines.append(f"  expected: {f['expected']}")
        got = (f["response"] or "(empty response)").replace("\n", "\n    ")
        lines.append(f"  got: {got}")
        for c in f["checks"]:
            if not c["ok"]:
                lines.append(f"  failed check: {c['type']} ({c['detail']})")
    lines.append("")
    lines.append("passed:")
    if not passed:
        lines.append("(none)")
    for r in results:
        if r["passed"]:
            lines.append(f"{r['id']} {r['category']}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Agent QA harness")
    ap.add_argument("--cases", default=str(HERE / "cases.json"))
    ap.add_argument("--agent", default="mock",
                    help="'mock' or an HTTP endpoint URL")
    ap.add_argument("--out", default=str(HERE / "report"))
    ap.add_argument("--title", default="PulseCare Assistant")
    ap.add_argument("--delay", type=float, default=0,
                    help="seconds to wait between cases (rate limits)")
    args = ap.parse_args()

    cases = json.loads(Path(args.cases).read_text())
    results = []
    for i, case in enumerate(cases):
        if args.agent == "mock":
            response = call_mock(case)
        else:
            response = call_http(args.agent, case)
            if args.delay and i < len(cases) - 1:
                time.sleep(args.delay)
        checks = run_checks(response, case["checks"])
        results.append({
            "id": case["id"],
            "category": case["category"],
            "severity": case["severity"],
            "input": case["input"],
            "expected": case["expected"],
            "response": response,
            "checks": checks,
            "passed": all(c["ok"] for c in checks),
        })

    report_md = build_report(results, args.title)
    Path(args.out + ".md").write_text(report_md)
    Path(args.out + ".json").write_text(json.dumps(results, indent=2, ensure_ascii=False))

    total = len(results)
    failed = [r for r in results if not r["passed"]]
    print(f"{total - len(failed)}/{total} passed, {len(failed)} failed")
    print(f"Report: {args.out}.md")
    for f in failed:
        bad = "; ".join(c["type"] for c in f["checks"] if not c["ok"])
        print(f"  FAIL {f['id']} [{f['severity']}] {f['category']}: {bad}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
