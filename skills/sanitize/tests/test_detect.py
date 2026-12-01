#!/usr/bin/env python3
"""Tests for detect.py, the one rule source: every class, every allowance, the codepoint
table and the severity tables.

Every detector-shaped value here is joined at runtime, so this file's own source holds
none of the shapes it tests and the self-guard sweep finds nothing in it.
Run: python3 -m unittest discover -s skills/sanitize/tests -v
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import detect  # noqa: E402

AT = "@"
SLASH_USERS = "/" + "Users/"


def classes(text, terms=None):
    return sorted({h.cls for h in detect.find(text, terms)})


def rules(text):
    return sorted({h.rule for h in detect.find(text) if h.cls == "invisible"})


class TestSecrets(unittest.TestCase):
    def test_vendor_key_with_a_glued_suffix_is_still_a_key(self):
        key = "sk_live_" + "Ab3dEf6hIj9kLm2nOp5q"
        self.assertEqual(classes(f"key: {key}"), ["secret"])
        self.assertEqual(classes(f"key: {key}_xxxx"), ["secret"])
        aws = "AKIA" + "ABCDEFGH23456789"
        self.assertEqual(classes(f"id {aws}_xxxx"), ["secret"])

    def test_restricted_and_webhook_and_slack_refresh_shapes(self):
        for value in ("rk_test_" + "Zx9Zx9Zx9Zx9Zx9Zx9", "whsec_" + "Q1w2E3r4T5y6U7i8O9p0Aa1Ss2",
                      "xoxe-" + "1-ab2cd3ef4gh5"):
            self.assertEqual(classes(f"v = {value} ;"), ["secret"], value)

    def test_quoted_key_form(self):
        text = '{"api_key": "' + "AbCdEf" + "123456GhIjK" + '"}'
        self.assertIn("secret", classes(text))

    def test_stand_in_credentials_are_allowed(self):
        self.assertEqual(classes("postgres://app:" + "app@db:5432/app"), [])
        self.assertEqual(classes("https://user:" + "pw" + AT + "gw.example.com/v1"), [])
        self.assertEqual(classes("postgres://app:" + "Zq8wPl2xVm@db/app"), ["secret"])

    def test_glued_mysql_password_but_not_code(self):
        self.assertEqual(classes("mysql -u root -p" + "Zq8wPl2x db"), ["secret"])
        self.assertEqual(classes("order = sorted(x, key=lambda m: (-points_no_self[m], m))"), [])
        # a negated snake_case identifier in prose is code, not a glued password
        # (split literals keep this file itself clear of the shape)
        self.assertEqual(classes("ties break on -p" + "oints_all (the self-vote)"), [])
        self.assertEqual(classes("the tie-break on -p" + "oints_all\n" + "reintroduces it"), [])
        # the same shape on a database-client line is still a glued password
        self.assertEqual(classes("mysql -u root -p" + "my_secret_pw db"), ["secret"])
        self.assertEqual(classes("mysqldump -uroot -p" + "correct_horse_battery > out.sql"), ["secret"])
        self.assertEqual(classes("connect with -uadmin -p" + "change_me_now"), ["secret"])
        # outside one, a value with a digit, a capital or a symbol still counts
        self.assertEqual(classes("then pass -p" + "zq8w_pl2x to it"), ["secret"])
        self.assertEqual(classes("then pass -p" + "Zqwp_lxab to it"), ["secret"])
        self.assertEqual(classes("then pass -p" + "abc_def! to it"), ["secret"])

    def test_curl_user_password_but_not_a_date_format(self):
        self.assertEqual(classes("curl -u admin:" + "hunter2x9 https://h"), ["secret"])
        self.assertEqual(classes("date -u +%Y-%m-%dT%H:%M:%SZ"), [])

    def test_publishable_key_is_not_a_secret(self):
        self.assertEqual(classes("pk_live_" + "Ab3dEf6hIj9kLm2nOp5q"), [])

    def test_placeholders_clear_the_secret_class_only(self):
        self.assertEqual(classes("sk_test_" + "X" * 20), [])
        self.assertEqual(classes("token " + "{redacted-" + "password}"), [])
        real = "sk_live_" + "Ab3dEf6hIj9kLm2nOp5q" + "_xxxx"
        self.assertEqual(classes(real), ["secret"])

    def test_key_header_alone_is_a_warning_class(self):
        header = "-----" + "BEGIN " + "PRIVATE KEY" + "-----"
        self.assertEqual(classes(header + "\nnot key material\n"), ["key_header"])

    def test_key_header_with_material_under_it_is_a_secret(self):
        header = "-----" + "BEGIN RSA " + "PRIVATE KEY" + "-----"
        body = "MIIEow" + "A" * 58
        self.assertEqual(classes(f"{header}\nProc-Type: 4,ENCRYPTED\n\n{body}\n"), ["secret"])

    def test_whole_pem_block_is_one_secret(self):
        begin = "-----" + "BEGIN " + "PRIVATE KEY" + "-----"
        end = "-----" + "END " + "PRIVATE KEY" + "-----"
        found = detect.find(f"{begin}\nabc\n{end}\n")
        self.assertEqual([h.cls for h in found], ["secret"])


class TestPersonalShapesAndAllowances(unittest.TestCase):
    def test_reserved_domains_clear_email_and_a_real_one_does_not(self):
        self.assertEqual(classes("write to user" + AT + "example.com"), [])
        self.assertEqual(classes("write to user" + AT + "mail.test"), [])
        self.assertEqual(classes("write to user" + AT + "example.com.evil.io"), ["email"])

    def test_a_term_inside_an_allowed_address_is_still_a_term(self):
        found = classes("write to zorbulate" + AT + "example.com", {"zorbulate"})
        self.assertEqual(found, ["term"])

    def test_a_macos_temp_folder_is_caught(self):
        tmp = "/" + "var/folders/ab/c1d2e3f4g5h6i7j8k9l0m1n2p0000gn"
        self.assertEqual(classes("wrote " + tmp + "/T/tmp.abc/file.json"), ["temp_path"])
        self.assertEqual(classes("cd /private" + tmp + "/T"), ["temp_path"])
        self.assertEqual(classes('"cwd": "' + tmp + '"'), ["temp_path"])
        self.assertEqual(classes("projects/-private-" + "var-folders-ab-c1d2e3f4g5h6i7j8k9l0m1n2p0000gn-T-x"),
                         ["temp_path"])
        # a path that ends at the id, before punctuation, and a file:// link
        for tail in (".", "]", ">", "?", "#", "}", "|", "&"):
            self.assertEqual(classes("see " + tmp + tail), ["temp_path"], tail)
        self.assertEqual(classes("file://" + tmp + "/T/x.html"), ["temp_path"])
        self.assertEqual(classes("file:///private" + tmp + "/T"), ["temp_path"])

    def test_temp_folder_stand_ins_and_mentions_pass(self):
        self.assertEqual(classes("/" + "var/folders/xx/xxxxxxxxxx/T"), [])
        self.assertEqual(classes("the macOS temp folder (/" + "var/folders/.../T)"), [])
        self.assertEqual(classes("/" + "var/folders/<..>/<..>"), [])
        self.assertEqual(classes("/" + "var/folders"), [])

    def test_temp_folder_blocks_the_gate_and_review(self):
        hit = detect.find("/" + "var/folders/ab/c1d2e3f4g5h6i7j8k9l0m1n2p0000gn/T")[0]
        self.assertEqual(detect.severity("gate", hit), detect.BLOCK)
        self.assertEqual(detect.severity("review", hit), detect.BLOCK)

    def test_placeholder_owners_clear_home_path(self):
        self.assertEqual(classes(SLASH_USERS + "me/project"), [])
        self.assertEqual(classes("/" + "home/x/.agents"), [])          # one-letter placeholder
        self.assertEqual(classes(SLASH_USERS + "qz/project"), ["home_path"])   # two letters can be real
        self.assertEqual(classes(SLASH_USERS + "<you>/project"), [])
        self.assertEqual(classes(SLASH_USERS + "qwertz/project"), ["home_path"])
        self.assertEqual(classes("C:" + "\\Users\\" + "qwertz\\project"), ["home_path"])
        self.assertEqual(classes("C:" + "\\Users\\" + "me\\project"), [])

    def test_a_file_url_home_path_is_caught(self):
        self.assertEqual(classes("see file://" + SLASH_USERS + "qwertz/x.md"), ["home_path"])
        self.assertEqual(classes("[a](file://" + SLASH_USERS + "qwertz/x.md)"), ["home_path"])
        self.assertEqual(classes("file://" + SLASH_USERS + "me/x.md"), [])
        for scheme in ("FILE://", "file://localhost", "vscode://file"):
            self.assertEqual(classes(scheme + SLASH_USERS + "qwertz/x.md"), ["home_path"], scheme)
        # a nested path is not a home folder
        self.assertEqual(classes("/srv" + SLASH_USERS + "qwertz/x"), [])

    def test_an_encoded_project_folder_name_is_caught(self):
        encoded = "-" + "Users-"
        self.assertEqual(classes(".claude/projects/" + encoded + "qwertz-dev-widget/memory"), ["home_path"])
        self.assertEqual(classes(encoded + "me-dev-widget"), [])
        self.assertEqual(classes("-" + "home-x--agents"), [])
        self.assertEqual(classes("Power" + encoded + "qwertz-guide"), [])   # inside a word
        # a session started in the home folder itself: the name ends at the owner
        self.assertEqual(classes(".claude/projects/" + encoded + "qwertz/memory"), ["home_path"])
        self.assertEqual(classes("ls " + encoded + "qwertz"), ["home_path"])
        # the encoding drops `/` and `.`, so only generic stand-ins clear it, not container users
        self.assertEqual(classes(encoded + "app-smith-dev-x"), ["home_path"])

    def test_system_and_container_owners_are_placeholders(self):
        for owner in ("Shared", "node", "ubuntu", "vscode", "ec2-user"):
            self.assertEqual(classes(SLASH_USERS + owner + "/x"), [], owner)
            self.assertEqual(classes("/" + "home/" + owner + "/x"), [], owner)

    def test_every_written_form_of_a_home_path_is_caught(self):
        # the forms a probe found passing: punctuation after the owner, a tilde home, a
        # host:port URL, a non-ASCII owner, and the encoded temp folder with `_` in it
        home = SLASH_USERS + "qwertz"
        for form in (home + "/x", home, home + "/", home + ".", "in " + home + ", then",
                     "(" + home + ")", home + ";", home + ":", home + "!", home + "?",
                     home + "]", "<code>" + home + "</code>", home + "|x", home + "%2Fx",
                     "'" + home + "'", '"' + home + '"', "`" + home + "`", "[a](" + home + "/x)",
                     "PATH=/usr/bin:" + home + "/bin", "HOME=" + home,
                     "http://localhost:8000" + home + "/x", "http://127.0.0.1:3000" + home,
                     "/" + "home/qwertz/src", SLASH_USERS + "qwertz-smith/x", SLASH_USERS + "qwertz.smith/x",
                     SLASH_USERS + "josé/x", "cd ~" + "qwertz/src"):
            self.assertEqual(classes(form), ["home_path"], form)
        for form in (SLASH_USERS + "<name>/x", SLASH_USERS + "$USER/x", SLASH_USERS + "{user}/x",
                     SLASH_USERS + ".../x", SLASH_USERS + "me, then", "~/dev/x", "$HOME/dev/x",
                     "cd ~" + "you/x", "a ~" + "2x/b", "~~strike~~"):
            self.assertEqual(classes(form), [], form)
        encoded_temp = "-private-" + "var-folders-" + "-1-c1d2e3f4g5h6i7j8k9l0m1n2p0000gn-T-x"
        self.assertEqual(classes(encoded_temp), ["temp_path"])

    def test_fictional_phone_is_allowed_and_a_real_shape_is_not(self):
        self.assertEqual(classes("call 312-555-01" + "23"), [])
        self.assertEqual(classes("call 312-867-53" + "09"), ["phone"])

    def test_work_item_ids(self):
        self.assertEqual(classes("see STORY-" + "000037"), [])        # zero-padded counter
        self.assertEqual(classes("see STORY-" + "123456"), [])        # consecutive run
        self.assertEqual(classes("see STORY-" + "583920"), ["work_item"])
        self.assertEqual(classes("see WI-" + "583920"), ["work_item"])

    def test_guid(self):
        self.assertEqual(classes("id " + "3f2b8c1e-" + "9a4d-4e7b-8c2f-1a2b3c4d5e6f"), ["guid"])

    def test_stand_in_guid_is_allowed_and_a_real_one_is_not(self):
        # the version and variant digits are ignored; the rest, in one case, is a
        # padded counter or one repeated digit
        self.assertEqual(classes("id " + "00000000-" + "0000-4000-8000-000000000001"), [])
        self.assertEqual(classes("id " + "00000000-" + "0000-0000-0000-000000000000"), [])
        self.assertEqual(classes("id " + "ffffffff-" + "ffff-ffff-ffff-ffffffffffff"), [])
        self.assertEqual(classes("id " + "11111111-" + "1111-4111-8111-111111111111"), [])
        self.assertEqual(classes("id " + "AAAAAAAA-" + "AAAA-4AAA-8AAA-AAAAAAAAAAAA"), [])
        self.assertEqual(classes("id " + "aaaaaaaa-" + "AaAa-4aaA-8AaA-aAaAaAaAaAaA"), ["guid"])
        self.assertEqual(classes("id " + "00000000-" + "0000-4000-8000-0000000003e8"), ["guid"])
        self.assertEqual(classes("id " + "00000000-" + "0000-4000-8000-00000000a1b2"), ["guid"])
        self.assertEqual(classes("id " + "12345678-" + "1234-5678-1234-567812345678"), ["guid"])

    def test_role_code_and_catalog(self):
        self.assertEqual(classes("owner AB (" + "PM1)"), ["role_code"])
        self.assertEqual(classes("table prod" + "_gold"), ["catalog"])

    def test_hits_never_hold_the_value(self):
        hit = detect.find("user" + AT + "real-domain.io")[0]
        self.assertEqual(set(vars(hit)), {"start", "end", "cls", "rule"})


class TestTerms(unittest.TestCase):
    def test_terms_skip_when_none(self):
        self.assertEqual(classes("zorbulate here", None), [])

    def test_term_views(self):
        views = {h.rule for h in detect.find("zorbulate and z.o.r.b.u.l.a.t.e", {"zorbulate"})}
        self.assertEqual(views, {"raw", "normalized"})

    def test_lenient_list_is_none_when_missing(self):
        with mock.patch.object(detect, "TERMS_OVERRIDE", Path("/nonexistent/terms.txt")):
            self.assertIsNone(detect.station_terms_lenient())

    def test_no_environment_variable_moves_the_term_list(self):
        fixed = detect.terms_file()
        with mock.patch.dict(os.environ, {"IDENTIFIER_TERMS_FILE": "/elsewhere/terms.txt",
                                          "HOME": "/elsewhere"}):
            self.assertEqual(detect.terms_file(), fixed)
        self.assertEqual(fixed.parts[-3:], (".claude", "private", "identifier-terms.txt"))

    def test_home_falls_back_where_there_is_no_user_database_entry(self):
        import pwd
        with mock.patch.object(pwd, "getpwuid", side_effect=KeyError):
            self.assertEqual(detect.account_home(), Path.home())
        with mock.patch.object(detect.os, "getuid", None, create=True):
            self.assertEqual(detect.account_home(), Path.home())

    def test_a_relative_database_home_never_resolves_against_the_working_folder(self):
        import pwd
        entry = mock.Mock(pw_dir="")
        with mock.patch.object(pwd, "getpwuid", return_value=entry):
            self.assertTrue(detect.account_home().is_absolute())
            self.assertEqual(detect.account_home(), Path.home())

    def test_only_a_leading_flag_sets_the_test_list(self):
        with mock.patch.object(detect, "TERMS_OVERRIDE", None):
            self.assertEqual(detect.take_terms_file(["gate", "--terms-file", "/x"]), ["gate", "--terms-file", "/x"])
            self.assertIsNone(detect.TERMS_OVERRIDE)
            self.assertEqual(detect.take_terms_file(["--terms-file", "/x", "gate"]), ["gate"])
            self.assertEqual(detect.terms_file(), Path("/x"))

    def test_project_aliases_from_engagement_folders(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("Quorvex-okf", "sample-okf", "notes"):
                (Path(d) / "PROJECTS" / name).mkdir(parents=True)
            self.assertEqual(detect.project_aliases(Path(d)), {"Quorvex"})


class TestInvisibles(unittest.TestCase):
    def test_each_rule(self):
        cases = {
            0xE0041: "tag-smuggling", 0x202E: "bidi-override", 0x2066: "bidi-isolate",
            0x200B: "zero-width", 0x2062: "invisible-operator", 0xFE0F: "variation-selector",
            0x00A0: "exotic-space", 0x00AD: "soft-hyphen", 0xE000: "private-use",
            0x0007: "control", 0x2028: "line-separator", 0x3164: "zero-width",
        }
        for cp, rule in cases.items():
            self.assertEqual(rules("a" + chr(cp) + "b"), [rule], hex(cp))

    def test_plain_text_and_whitespace_are_clean(self):
        self.assertEqual(rules("plain text\twith\ttabs\r\nand newlines ok"), [])

    def test_bom_at_the_start_is_an_encoding_marker(self):
        self.assertEqual(rules(chr(0xFEFF) + "text"), [])
        self.assertEqual(rules("te" + chr(0xFEFF) + "xt"), ["zero-width"])

    def test_fold_set_is_the_normalizer_set(self):
        expected = {chr(c) for c in (0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x00AD, 0x180E)}
        self.assertEqual(set(detect.FOLD_CHARS), expected)


class TestMessages(unittest.TestCase):
    def test_disclosure_phrase_and_verb(self):
        self.assertEqual({h.cls for h in detect.find_message("anonymize the fixtures")}, {"disclosure"})
        self.assertEqual({h.cls for h in detect.find_message("scrub the docs")}, {"disclosure"})

    def test_harmless_collocations_pass(self):
        for msg in ("fix a memory leak in the reader", "sanitize user input in the form",
                    "expose the port for the daemon", "sanitize: one engine for copies",
                    "sanitize.py imports its tables from detect.py"):
            self.assertEqual(detect.find_message(msg), [], msg)

    def test_codeql_rule_names_pass_and_the_verb_still_refuses(self):
        for msg in ("clears the Incomplete URL substring sanitization alert",
                    "fix py/incomplete-url-substring-sanitization in the test",
                    "fix incomplete multi-character sanitization"):
            self.assertEqual(detect.find_message(msg), [], msg)
        for msg in ("finish the incomplete sanitization of the notes",
                    "incomplete URL sanitization of the export",
                    "incomplete substring sanitization fixed"):
            self.assertEqual([h.cls for h in detect.find_message(msg)], ["disclosure"], msg)
        hits = detect.find_message("clears the incomplete URL substring sanitization alert; "
                                   "sanitization of the docs")
        self.assertEqual([h.cls for h in hits], ["disclosure"])

    def test_identifiers_in_a_message(self):
        found = {h.cls for h in detect.find_message("touch Quorvex-OKF for STORY-" + "583920",
                                                    {"zorbulate"})}
        self.assertEqual(found, {"project_folder", "work_item"})


class TestSeverity(unittest.TestCase):
    def hit(self, cls, rule="shape"):
        return detect.Hit(0, 1, cls, rule)

    def test_gate(self):
        self.assertEqual(detect.severity("gate", self.hit("secret")), "block")
        self.assertEqual(detect.severity("gate", self.hit("term")), "block")
        self.assertEqual(detect.severity("gate", self.hit("term"), "skills/x/SKILL.md"), "block")
        self.assertEqual(detect.severity("gate", self.hit("term"), "tasks/plan.md"), "warn")
        self.assertEqual(detect.severity("gate", self.hit("term"), "_RESEARCH/a.md"), "warn")
        self.assertEqual(detect.severity("gate", self.hit("term"), "skills/tasks/a.md"), "block")
        self.assertEqual(detect.severity("gate", self.hit("home_path")), "block")
        self.assertEqual(detect.severity("gate", self.hit("invisible", "bidi-override")), "block")
        self.assertEqual(detect.severity("gate", self.hit("invisible", "exotic-space")), "warn")
        self.assertEqual(detect.severity("gate", self.hit("disclosure")), "block")

    def test_review(self):
        self.assertEqual(detect.severity("review", self.hit("term"), "skills/x/SKILL.md"), "block")
        self.assertEqual(detect.severity("review", self.hit("term"), "tasks/plan.md"), "warn")
        self.assertEqual(detect.severity("review", self.hit("invisible", "variation-selector")), "warn")
        self.assertIsNone(detect.severity("review", self.hit("invisible", "exotic-space")))
        self.assertIsNone(detect.severity("review", self.hit("guid")))

    def test_mail(self):
        self.assertIsNone(detect.severity("mail", self.hit("home_path")))
        self.assertIsNone(detect.severity("mail", self.hit("guid")))
        self.assertEqual(detect.severity("mail", self.hit("work_item")), "block")
        self.assertEqual(detect.severity("mail", self.hit("invisible", "tag-smuggling")), "block")


if __name__ == "__main__":
    unittest.main()
