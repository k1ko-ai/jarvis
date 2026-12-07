"""The exposure guard for phone access (Phase 3M acceptance 2, configuration side)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.ops.tailscale_check import check, main

HOST = "zenbook.tail1234.ts.net:443"


def _serve(proxy: str = "http://127.0.0.1:8000", **extra: Any) -> dict[str, Any]:
    return {"TCP": {"443": {"HTTPS": True}}, "Web": {HOST: {"Handlers": {"/": {"Proxy": proxy}}}}, **extra}


def _codes(status: dict[str, Any] | None, listen: list[str] | None = None) -> list[str]:
    return [p["code"] for p in check(status, 8000, ["127.0.0.1"] if listen is None else listen)]


def test_https_inside_the_tailnet_to_loopback_passes() -> None:
    assert _codes(_serve()) == []
    assert _codes(_serve("http://127.0.0.1:8000/")) == []


def test_funnel_fails() -> None:
    assert _codes(_serve(AllowFunnel={HOST: True})) == ["funnel_on"]
    assert _codes(_serve(AllowFunnel={HOST: False})) == []


def test_raw_tcp_forward_fails() -> None:
    status = _serve()
    status["TCP"]["8443"] = {"TCPForward": "127.0.0.1:8000"}
    assert _codes(status) == ["tcp_forward"]


def test_other_targets_fail() -> None:
    assert _codes(_serve("http://0.0.0.0:8000")) == ["foreign_target", "not_served"]
    assert _codes(_serve("http://192.168.1.5:8000")) == ["foreign_target", "not_served"]
    assert _codes(_serve("http://127.0.0.1:1420")) == ["foreign_target", "not_served"]
    status = _serve()
    status["Web"][HOST]["Handlers"]["/files"] = {"Path": "C:\\Users"}
    assert _codes(status) == ["foreign_target"]


def test_nothing_served_fails() -> None:
    assert _codes(None) == ["not_served"]
    assert _codes({}) == ["not_served"]


def test_a_backend_open_beyond_loopback_fails() -> None:
    assert _codes(_serve(), ["0.0.0.0"]) == ["not_loopback"]
    assert _codes(_serve(), ["127.0.0.1", "::"]) == ["not_loopback"]
    assert _codes(_serve(), []) == ["not_listening"]


def test_command_line(tmp_path: Path, capsys: Any) -> None:
    good = tmp_path / "good.json"
    good.write_text(json.dumps(_serve()), encoding="utf-8")
    assert main(["--status", str(good), "--port", "8000", "--listen", "127.0.0.1"]) == 0
    assert "OK" in capsys.readouterr().out
    bad = tmp_path / "bad.json"
    bad.write_text("\ufeff" + json.dumps(_serve(AllowFunnel={HOST: True})), encoding="utf-8")
    assert main(["--status", str(bad), "--port", "8000", "--listen", "127.0.0.1"]) == 1
    assert "FAIL funnel_on" in capsys.readouterr().out
