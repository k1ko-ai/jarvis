"""Exposure guard for phone access (Phase 3M, SECURITY_ARCHITECTURE §2a).

JARVIS may be reachable from the phone only through ``tailscale serve``: HTTPS inside the
owner's tailnet, proxied to the backend on 127.0.0.1. This check reads the output of
``tailscale serve status --json`` and the addresses the backend listens on, and lists every
way in which the setup is more open than that. ``scripts\\tailscale-check.ps1`` collects the
inputs on Windows; the logic lives here so it is tested.

Run: ``python -m app.ops.tailscale_check --status status.json --port 8000 --listen 127.0.0.1``
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

PROBLEMS = {
    "funnel_on": "Tailscale Funnel is on: JARVIS would be open to the whole internet. Turn it off: "
    "tailscale funnel reset",
    "tcp_forward": "a raw TCP forward is set up in tailscale serve; only HTTPS to 127.0.0.1 is allowed",
    "foreign_target": "tailscale serve publishes something other than the JARVIS backend on 127.0.0.1",
    "not_served": "tailscale serve does not publish JARVIS: run tailscale serve --bg {port}",
    "not_loopback": "the backend listens on {address}, not only on 127.0.0.1",
    "not_listening": "nothing listens on port {port}: is the JARVIS backend running?",
}


def _problem(code: str, **values: Any) -> dict[str, str]:
    return {"code": code, "message": PROBLEMS[code].format(**values)}


def check(status: dict[str, Any] | None, port: int, listen_addresses: list[str]) -> list[dict[str, str]]:
    """Every problem found; an empty list means the setup is as tight as designed."""
    problems: list[dict[str, str]] = []
    status = status or {}
    if any(bool(v) for v in (status.get("AllowFunnel") or {}).values()):
        problems.append(_problem("funnel_on"))
    for spec in (status.get("TCP") or {}).values():
        if isinstance(spec, dict) and (spec.get("TCPForward") or spec.get("TerminateTLS")):
            problems.append(_problem("tcp_forward"))
            break
    target = re.compile(rf"^http://127\.0\.0\.1:{port}/?$")
    served = False
    foreign = False
    for web in (status.get("Web") or {}).values():
        for handler in ((web or {}).get("Handlers") or {}).values():
            proxy = (handler or {}).get("Proxy")
            if isinstance(proxy, str) and target.fullmatch(proxy):
                served = True
            else:
                foreign = True
    if foreign:
        problems.append(_problem("foreign_target"))
    if not served:
        problems.append(_problem("not_served", port=port))
    if not listen_addresses:
        problems.append(_problem("not_listening", port=port))
    for address in sorted(set(listen_addresses)):
        if address not in ("127.0.0.1", "::ffff:127.0.0.1"):
            problems.append(_problem("not_loopback", address=address))
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check that JARVIS is reachable only inside the tailnet.")
    parser.add_argument("--status", type=Path, required=True, help="output of tailscale serve status --json")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--listen", action="append", default=[], help="an address the backend listens on")
    args = parser.parse_args(argv)
    text = args.status.read_text(encoding="utf-8-sig").strip()
    status = json.loads(text) if text else {}
    problems = check(status, args.port, args.listen)
    for problem in problems:
        print(f"FAIL {problem['code']}: {problem['message']}")
    if not problems:
        print("OK: JARVIS is published only inside the tailnet, over HTTPS, to 127.0.0.1.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
