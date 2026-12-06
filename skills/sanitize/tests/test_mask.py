#!/usr/bin/env python3
"""Tests for sanitize.mask_secrets, the secrets-only mask a local agent harness runs on
every tool result before the model sees it.

Every credential-shaped value here is joined at runtime, so this file's own source holds
none of the shapes it tests and the self-guard sweep finds nothing in it.
Run: python3 -m unittest discover -s skills/sanitize/tests -v
"""

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sanitize as sz  # noqa: E402

DASH5 = "-" * 5
AT = "@"
GH = "gh" + "p_" + "aB3dE5gH7jK9mN1pQ3sT5vW7yZ9bC1dF3h"
AWS = "AK" + "IA" + "Q7RM2ZX4VB6NC8DE"
JWT = ("ey" + "JhbGciOiJIUzI1NiJ9") + "." + ("ey" + "JzdWIiOiIxMjM0NTY3ODkwIn0") + "." + "dBjftJeZ4CVPmB92K27uhbUJU1p1r"
ANT = "sk" + "-ant-" + "api03-" + "Zx9Kq2Lm8Np4Rs6Tv0Wy3Ab5Cd7Ef1Gh"


def key_block(kind="RSA PRIVATE KEY", end=True):
    body = "MIIEowIBAAKCAQEA7bq9xZ2ksd8f7a6s5d4f3g2h1j0k9l8z7x6c5v4b3n2m1q\n"
    block = f"{DASH5}BEGIN {kind}{DASH5}\n{body}"
    return block + (f"{DASH5}END {kind}{DASH5}\n" if end else "")


class Masks(unittest.TestCase):

    def test_vendor_tokens_are_masked(self):
        for value in (GH, AWS, ANT):
            out = sz.mask_secrets(f"token here: {value} done")
            self.assertNotIn(value, out)
            self.assertIn(sz.CREDENTIAL_MARK, out)

    def test_jwt_is_masked(self):
        self.assertNotIn(JWT, sz.mask_secrets(f"Authorization uses {JWT} now"))

    def test_private_key_block_is_masked_whole(self):
        out = sz.mask_secrets("before\n" + key_block() + "after")
        self.assertNotIn("MIIEow", out)
        self.assertTrue(out.startswith("before\n" + sz.CREDENTIAL_MARK))
        self.assertTrue(out.endswith("after"))

    def test_truncated_private_key_is_masked_to_the_end(self):
        out = sz.mask_secrets("log\n" + key_block(end=False) + "more lines of the key")
        self.assertEqual(out, "log\n" + sz.CREDENTIAL_MARK)

    def test_pgp_private_key_block_is_masked(self):
        out = sz.mask_secrets(key_block("PGP PRIVATE KEY BLOCK"))
        self.assertNotIn("MIIEow", out)

    def test_url_password_is_masked_and_the_rest_kept(self):
        url = "postgres://app_user:Xq7v9Lm2Rt" + AT + "db.internal:5432/main"
        out = sz.mask_secrets(url)
        self.assertNotIn("Xq7v9Lm2Rt", out)
        self.assertTrue(out.startswith("postgres://app_user:"))
        self.assertTrue(out.endswith(AT + "db.internal:5432/main"))

    def test_known_values_are_masked_longest_first(self):
        known = sz.known_value_pattern(["abc123def456", "abc123def456ghi789"])
        out = sz.mask_secrets("x abc123def456ghi789 y abc123def456 z", known)
        self.assertEqual(out, f"x {sz.KNOWN} y {sz.KNOWN} z")

    def test_no_known_values_compiles_to_none(self):
        self.assertIsNone(sz.known_value_pattern([]))
        self.assertIsNone(sz.known_value_pattern(["", ""]))

    def test_short_known_values_are_dropped(self):
        known = sz.known_value_pattern(["1", "abc"])
        self.assertIsNone(known)
        self.assertEqual(sz.mask_secrets("v1.21 abc", known), "v1.21 abc")

    def test_real_passwords_shaped_like_slots_are_masked(self):
        for pw in ("$uperSecret2024", "{Kq8zLm2x}", "<Pa55word!>"):
            with self.subTest(pw=pw):
                out = sz.mask_secrets("postgres://app:" + pw + AT + "db.prod/main")
                self.assertNotIn(pw, out)

    def test_a_token_with_example_appended_is_masked(self):
        self.assertNotIn(GH + "EXAMPLE", sz.mask_secrets(f"t {GH}EXAMPLE"))

    def test_a_long_url_password_is_masked(self):
        pw = "ya29." + "a0AfB_byC9" * 30
        self.assertNotIn(pw, sz.mask_secrets("https://user:" + pw + AT + "host/x"))

    def test_counts_are_tallied(self):
        counts = {}
        sz.mask_secrets(f"{GH} and {AWS}", None, counts)
        self.assertEqual(counts.get("secret"), 2)


class Keeps(unittest.TestCase):
    """What a coding agent reads every day, which must pass through unchanged."""

    KEEP = [
        "commit 3f2a9c1e8b7d6a5f4e3d2c1b0a9f8e7d6c5b4a39 (HEAD -> develop)",
        "short 3f2a9c1 and a sha256 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
        "id 550e8400-e29b-41d4-a716-446655440000",
        '"integrity": "sha512-z4PhNX7vuL3xVChQ1m2AB9Yg5AULVxXcg/SpIdNs6c5H0NE8XYXysP+DGNKHfuwvY7kxvUdBeoGlODJ6+SfaPg=="',
        "img data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk",
        "map data:application/json;base64,eyJ2ZXJzaW9uIjozLCJzb3VyY2VzIjpbXX0=",
        "AK" + "IAIOSFODNN7" + "EXAMPLE is the documentation key",
        "clone ssh://git" + AT + "github.com/owner/repo.git",
        "DSN postgres://user:${PASSWORD}" + AT + "localhost/db",
        "DSN postgres://user:<password>" + AT + "localhost/db",
        "run disk-usage-report and task-runner-queue-processor now",
        f"{DASH5}BEGIN CERTIFICATE{DASH5}\nMIIDdzCCAl+gAwIBAgIEAgAAuTANBgkq\n{DASH5}END CERTIFICATE{DASH5}",
        f"{DASH5}BEGIN PUBLIC KEY{DASH5}\nMIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8A\n{DASH5}END PUBLIC KEY{DASH5}",
        "contact dev" + AT + "example.org from " + "/" + "Users/someone/project",
        "marker literal [SECRET] in a test file",
    ]

    def test_everyday_text_is_unchanged(self):
        for text in self.KEEP:
            with self.subTest(text=text[:40]):
                self.assertEqual(sz.mask_secrets(text), text)

    def test_empty_and_non_text_pass_through(self):
        self.assertEqual(sz.mask_secrets(""), "")
        self.assertIsNone(sz.mask_secrets(None))


class Linear(unittest.TestCase):
    """Cost grows with the input, not with its square: ten times the input stays well
    under a hundred times the time."""

    HOSTILE = [
        f"{DASH5}BEGIN RSA PRIVATE KEY{DASH5}\n",
        "ey" + "J.",
        "x://a:",
        "ghp_",
        "password=",
        "api_key=",
        "a" * 50 + " ",
    ]

    def _time(self, unit, size):
        text = unit * (size // len(unit))
        start = time.perf_counter()
        sz.mask_secrets(text)
        return time.perf_counter() - start

    def test_hostile_repeats_scale_linearly(self):
        for unit in self.HOSTILE:
            with self.subTest(unit=unit.strip()):
                small = max(self._time(unit, 100_000), 1e-4)
                large = self._time(unit, 1_000_000)
                self.assertLess(large / small, 40, f"{large:.3f}s against {small:.3f}s")


if __name__ == "__main__":
    unittest.main()
