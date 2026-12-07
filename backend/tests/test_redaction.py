"""Positive and negative cases for every redaction pattern (PHASE_0_SPEC 0.5, 0.9).

All values below are synthetic test data (CG-1: no real personal data).
"""

import pytest

from app.security.redaction import is_sensitive_key, redact, redact_obj, redact_text

FAKE_OPENAI = "sk-proj-" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8S9t0"
FAKE_ANTHROPIC = "sk-ant-api03-" + "Zz9Yy8Xx7Ww6Vv5Uu4Tt3Ss2Rr1Qq0"
FAKE_GOOGLE = "AIza" + "SyA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p"
FAKE_JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ0ZXN0In0.c2lnbmF0dXJlLXRlc3Q"


@pytest.mark.parametrize(
    ("text", "secret", "label"),
    [
        (f"key {FAKE_OPENAI} end", FAKE_OPENAI, "api_key"),
        (f"key {FAKE_ANTHROPIC} end", FAKE_ANTHROPIC, "api_key"),
        (f"key {FAKE_GOOGLE} end", FAKE_GOOGLE, "api_key"),
        ("Authorization: Bearer abc.def-123", "abc.def-123", "bearer"),
        (f"token {FAKE_JWT}", FAKE_JWT, "jwt"),
        ("password=hunter2", "hunter2", "credential"),
        ('{"secret": "opensesame"}', "opensesame", "credential"),
        ("api_key: plainvalue", "plainvalue", "credential"),
        ("card 4111 1111 1111 1111 ok", "4111 1111 1111 1111", "card"),
        ("card 4111-1111-1111-1111 ok", "4111-1111-1111-1111", "card"),
        ("iban GB82WEST12345698765432 ok", "GB82WEST12345698765432", "iban"),
        ("iban DE89 3704 0044 0532 0130 00", "DE89 3704 0044 0532 0130 00", "iban"),
        ("passport AB1234567 issued", "AB1234567", "passport"),
        ("pinfl 12345678901234 ok", "12345678901234", "pinfl"),
        (
            "blob Zx9Qp2Lm7Vt4Rb8Nc1Hd6Kf3Jw5Ys0Ge end",
            "Zx9Qp2Lm7Vt4Rb8Nc1Hd6Kf3Jw5Ys0Ge",
            "secret",
        ),
    ],
)
def test_each_pattern_is_redacted(text: str, secret: str, label: str) -> None:
    result = redact_text(text)
    assert secret not in result
    assert f"[REDACTED:{label}]" in result


@pytest.mark.parametrize(
    "text",
    [
        "ordinary status",
        "card 4111 1111 1111 1112 fails Luhn",
        "iban GB00WEST12345698765432 bad checksum",
        "order 123456789 total 1500000 UZS",
        "phone +998 90 123 45 67",
        "date 2026-12-05T16:46:00Z",
        "path C:\\Users\\owner\\Documents\\Jarvis\\report_2026.xlsx",
        "this_is_a_long_identifier_without_any_digits_inside",
        "git 3f786850e387550fdab836ed7e6dc881de23001b",
        "sk-short",
        # F-4: JARVIS's own backup file names stay readable in the log
        "backup=jarvis-20261207-094313-manual.jbak pre_restore=jarvis-20261207-094603-pre_restore.jbak",
        "status jarvis-20261207-094313-manual.jbak.status.json",
        "file pre-migration-20261206-233932-0002_phase2_chat.db",
    ],
)
def test_unrelated_text_is_kept(text: str) -> None:
    assert redact_text(text) == text


def test_credential_keeps_key_name() -> None:
    assert redact_text("password=hunter2") == "password=[REDACTED:credential]"


def test_api_key_is_not_double_redacted() -> None:
    assert redact_text(f"api_key={FAKE_OPENAI}") == "api_key=[REDACTED:api_key]"


def test_redact_alias_matches_redact_text() -> None:
    assert redact(f"x {FAKE_OPENAI}") == redact_text(f"x {FAKE_OPENAI}")


def test_redacts_nested_values() -> None:
    result = redact_obj({"profile": ["AB1234567", ("12345678901234",)], "n": 5})
    assert result == {"profile": ["[REDACTED:passport]", ("[REDACTED:pinfl]",)], "n": 5}


def test_sensitive_keys_are_redacted_even_for_plain_values() -> None:
    result = redact_obj({"password": "hunter2", "db_password": "x", "input_tokens": 120})
    assert result == {
        "password": "[REDACTED:credential]",
        "db_password": "[REDACTED:credential]",
        "input_tokens": 120,
    }


@pytest.mark.parametrize(
    ("key", "expected"),
    [("Password", True), ("api-key", True), ("refresh_token", True), ("cache_key", False), (3, False)],
)
def test_is_sensitive_key(key: object, expected: bool) -> None:
    assert is_sensitive_key(key) is expected


def test_a_backup_name_does_not_shield_what_is_around_it() -> None:
    text = "card 4111111111111111 jarvis-20261207-094313-manual.jbak x-jarvis-20261207-094313-manual.jbak"
    assert redact_text(text) == (
        "card [REDACTED:card] jarvis-20261207-094313-manual.jbak x-jarvis-[REDACTED:card]-manual.jbak"
    )
