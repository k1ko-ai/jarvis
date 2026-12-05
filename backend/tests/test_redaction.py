from app.security.redaction import redact_obj, redact_text


def test_redacts_common_secret_patterns() -> None:
    secret = "sk-proj-0123456789abcdefghijk"
    assert secret not in redact_text(f"key={secret}")
    assert "[REDACTED:api_key]" in redact_text(f"key={secret}")
    assert "[REDACTED:bearer]" in redact_text("Bearer abc.def-123")
    assert "[REDACTED:credential]" in redact_text("password=hunter2")


def test_redacts_sensitive_identifiers_and_nested_values() -> None:
    result = redact_obj({"profile": ["AB1234567", "12345678901234"]})
    assert result == {"profile": ["[REDACTED:passport]", "[REDACTED:pinfl]"]}


def test_keeps_unrelated_text() -> None:
    assert redact_text("ordinary status") == "ordinary status"
