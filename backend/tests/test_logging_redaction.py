"""P0-7: secrets and synthetic personal identifiers never reach the log file raw."""

import json
import logging
from pathlib import Path

import structlog

from app.ops.logging import configure_logging

FAKE_KEY = "sk-proj-" + "0123456789abcdefghijKLMNOPQRSTuvwxyz"
FAKE_PASSPORT = "AA1234567"  # synthetic


def _read_log(log_file: Path) -> str:
    for handler in logging.getLogger().handlers:
        handler.flush()
    return log_file.read_text(encoding="utf-8")


def test_structlog_event_is_redacted_in_file(tmp_path: Path) -> None:
    log_file = configure_logging(tmp_path)

    # Non-sensitive key names, so the value-pattern rules (not key-based masking) are tested.
    structlog.get_logger().info("sample", upstream=FAKE_KEY, note=f"passport {FAKE_PASSPORT}")

    log_text = _read_log(log_file)
    assert FAKE_KEY not in log_text
    assert FAKE_PASSPORT not in log_text
    assert "[REDACTED:api_key]" in log_text
    assert "[REDACTED:passport]" in log_text


def test_sensitive_keyword_argument_is_redacted(tmp_path: Path) -> None:
    log_file = configure_logging(tmp_path)

    structlog.get_logger().info("login", password="hunter2")

    log_text = _read_log(log_file)
    assert "hunter2" not in log_text
    assert "[REDACTED:credential]" in log_text


def test_plain_stdlib_logger_is_redacted_too(tmp_path: Path) -> None:
    log_file = configure_logging(tmp_path)

    logging.getLogger("uvicorn.error").warning("upstream said %s", FAKE_KEY)

    log_text = _read_log(log_file)
    assert FAKE_KEY not in log_text
    assert "[REDACTED:api_key]" in log_text


def test_log_lines_are_json_and_respect_level(tmp_path: Path) -> None:
    log_file = configure_logging(tmp_path, level="WARNING")

    log = structlog.get_logger()
    log.info("hidden")
    log.warning("shown")

    lines = [json.loads(line) for line in _read_log(log_file).splitlines() if line.strip()]
    events = [line["event"] for line in lines]
    assert "shown" in events
    assert "hidden" not in events
