#!/usr/bin/env python3
"""One allowance rule for every mode.

detect.allowed() decides what is a stand-in rather than a hit. filter and copy
(scrub_text), the verifier (verify.flat_hits), check and gate (detect.find) and the
harness mask (mask_secrets) must all agree on it: a value one mode passes, another must
not mask or refuse. These tests hold them to that, and pin the false positives that
broke a copy: reserved example-domain addresses, an ordinary word after a key flag, and
the verifier re-flagging the engine's own marker.
Run: python3 -m unittest discover -s skills/sanitize/tests -v
"""

import importlib.util
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

spec = importlib.util.spec_from_file_location("sanitize", SCRIPTS / "sanitize.py")
sz = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sz)
import detect  # noqa: E402
import verify  # noqa: E402

AT = "@"
KEY_FLAG = "--api" + "-key"


class Opts:
    """The verifier's options with no terms, patterns or ban list."""
    terms = set()
    extra_terms = set()
    extra_patterns = []


def flat(text: str) -> dict:
    return verify.flat_hits(text, Opts())


class ReservedDomains(unittest.TestCase):
    # RFC 2606 and RFC 6761 names: never a real mailbox.
    RESERVED = ("example.com", "example.org", "example.net", "mail.example",
                "host.test", "nowhere.invalid", "box.localhost")

    def test_every_mode_passes_a_reserved_domain_address(self):
        for domain in self.RESERVED:
            line = f'git config user.email "you{AT}{domain}"'
            with self.subTest(domain=domain):
                self.assertEqual(sz.scrub_text(line, set()), line)
                self.assertEqual(flat(line), {})
                self.assertEqual([h.cls for h in detect.find(line)], [])

    def test_a_real_looking_domain_is_still_masked_everywhere(self):
        line = f"mail pat{AT}zorbmail.io today"
        self.assertEqual(sz.scrub_text(line, set()), "mail [EMAIL] today")
        self.assertEqual(flat(line), {"email": 1})
        self.assertEqual([h.cls for h in detect.find(line)], ["email"])

    def test_an_internal_or_handle_bearing_address_is_masked_everywhere(self):
        # `.local` is an internal corporate namespace, not a documentation domain; a GitHub
        # noreply address carries the account's real handle
        for addr in ("jane.doe" + AT + "corp.local", "12345+zorbhandle" + AT + "users.noreply.github.com"):
            line = f"mail {addr} today"
            with self.subTest(addr=addr):
                self.assertEqual(sz.scrub_text(line, set()), "mail [EMAIL] today")
                self.assertEqual([h.cls for h in detect.find(line)], ["email"])

    def test_a_generic_noreply_address_passes(self):
        line = "from noreply" + AT + "users.noreply.github.com"
        self.assertEqual(sz.scrub_text(line, set()), line)
        self.assertEqual(detect.find(line), [])

    def test_a_reserved_name_used_as_a_subdomain_of_a_real_one_is_masked(self):
        line = f"pat{AT}example.com.zorbmail.io"
        self.assertEqual(sz.scrub_text(line, set()), "[EMAIL]")
        self.assertEqual(flat(line), {"email": 1})


class FlagValues(unittest.TestCase):
    def test_an_ordinary_word_after_a_key_flag_is_not_a_secret(self):
        line = f'io.tool_error(f"Invalid {KEY_FLAG} format: {{api_setting}}")'
        self.assertEqual(sz.scrub_text(line, set()), line)
        self.assertEqual(flat(line), {})
        self.assertEqual(detect.find(line), [])
        self.assertEqual(sz.mask_secrets(line), line)

    def test_a_template_slot_after_a_flag_is_not_a_secret(self):
        for slot in ("${DB_PASSWORD}", "$API_TOKEN", "<your-key>", "{api_setting}"):
            line = f"run --password {slot} now"
            with self.subTest(slot=slot):
                self.assertEqual(sz.scrub_text(line, set()), line)
                self.assertEqual(flat(line), {})
                self.assertEqual(detect.find(line), [])

    def test_a_credential_after_a_flag_is_still_masked_everywhere(self):
        # digits, mixed case, or a bare word without sentence punctuation stay secrets
        for value in ("hunter2xyz", "Tr0ub4dor", "correcthorse", "s3cr3t-Value"):
            line = f"run {KEY_FLAG} {value} now"
            with self.subTest(value=value):
                self.assertEqual(sz.scrub_text(line, set()), f"run {KEY_FLAG} [SECRET] now")
                self.assertEqual(flat(line), {"secret": 1})
                self.assertEqual([h.cls for h in detect.find(line)], ["secret"])
                self.assertNotIn(value, sz.mask_secrets(line))

    def test_a_password_shaped_like_a_word_and_punctuation_stays_a_secret(self):
        # `=` or a quote after the flag means a value; `!` and `?` end passwords, not prose
        # built from pieces so this file holds no password shape of its own
        pw, tok, key = "--pass" + "word", "--to" + "ken", KEY_FLAG
        for line in (f"mysql {pw}=Welcome! db", f"deploy {pw} Sunshine! now",
                     f'cli {tok} "Letmein!" x', f"cli {key}=Qwerty? x",
                     f"cli {pw}=Format: x"):
            with self.subTest(line=line):
                self.assertEqual([h.cls for h in detect.find(line)], ["secret"])
                self.assertIn("[SECRET]", sz.scrub_text(line, set()))
                self.assertEqual(flat(line), {"secret": 1})

    def test_a_word_with_trailing_punctuation_and_a_digit_is_still_a_secret(self):
        line = f"{KEY_FLAG} abc123def: next"
        self.assertEqual([h.cls for h in detect.find(line)], ["secret"])
        self.assertIn("[SECRET]", sz.scrub_text(line, set()))


class OwnMarker(unittest.TestCase):
    def test_the_verifier_does_not_flag_the_engines_own_secret_marker(self):
        masked = f'io.tool_error(f"Invalid {KEY_FLAG} [SECRET] {{api_setting}}")'
        self.assertEqual(flat(masked), {})
        url = "postgres" + "://app:[SECRET]" + AT + "db.internal/main"
        self.assertEqual(flat(url), {})

    def test_a_scrubbed_line_always_passes_the_verifier(self):
        for line in (f"run {KEY_FLAG} hunter2xyz then {KEY_FLAG} format: done",
                     "token=" + "9f3kQ2xZ7wLm4p",
                     f"mail pat{AT}zorbmail.io and you{AT}example.com"):
            with self.subTest(line=line):
                self.assertEqual(flat(sz.scrub_text(line, set())), {})


class Cost(unittest.TestCase):
    def test_many_negated_identifiers_on_one_line_scale_linearly(self):
        # each `-p<snake_word>` hit asks whether its line runs a database client; that answer
        # is taken once per line, not rescanned per hit
        import time

        def run(n):
            text = " -paaa_bbb" * n
            start = time.perf_counter()
            sz.scrub_text(text, set())
            detect.find(text)
            return time.perf_counter() - start
        small = min(max(run(1000), 1e-4) for _ in range(2))
        large = min(run(8000) for _ in range(2))
        self.assertLess(large / small, 24, f"{large:.3f}s against {small:.3f}s")


class ModesAgree(unittest.TestCase):
    """For each sample, scrub changes the text exactly when find reports a hit and the
    verifier counts one: the three share detect.allowed()."""
    SAMPLES = (
        f'git config user.email "you{AT}example.com"',
        f"mail pat{AT}zorbmail.io",
        f"Invalid {KEY_FLAG} format: x",
        f"{KEY_FLAG} hunter2xyz",
        "run --password ${DB_PASSWORD}",
        "home /" + "Users/someone/project",
        "home /" + "Users/zorbulon/project",
        "call 555-0142 now",
        "token = " + "abcd1234efgh5678",
        "plain text with nothing in it",
    )

    def test_scrub_find_and_verify_agree_on_every_sample(self):
        for line in self.SAMPLES:
            with self.subTest(line=line):
                hit = bool([h for h in detect.find(line) if h.cls in ("secret", "email", "phone", "home_path", "temp_path")])
                changed = sz.scrub_text(line, set()) != line
                counted = bool(flat(line))
                self.assertEqual((changed, counted), (hit, hit))


if __name__ == "__main__":
    unittest.main()
