from pathlib import Path

import structlog

from app.ops.logging import configure_logging


def test_logs_redact_secret_to_file(tmp_path: Path) -> None:
    configure_logging(tmp_path)
    raw_secret = "sk-proj-0123456789abcdefghijk"
    structlog.get_logger().info("sample", credential=raw_secret)

    log_text = (tmp_path / "logs" / "jarvis.log").read_text(encoding="utf-8")
    assert raw_secret not in log_text
    assert "[REDACTED:api_key]" in log_text
