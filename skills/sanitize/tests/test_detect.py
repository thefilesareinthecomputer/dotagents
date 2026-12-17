#!/usr/bin/env python3
"""Tests for detect.py, the one rule source: every class, every allowance, the codepoint
table and the severity tables.

Every detector-shaped value here is joined at runtime, so this file's own source holds
none of the shapes it tests and the self-guard sweep finds nothing in it.
Run: python3 -m unittest discover -s skills/sanitize/tests -v
"""

import datetime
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
        self.assertEqual(found, {"project_folder"})   # a board ID is not sensitive (2026-12-14)


def ip4(*octets):
    return ".".join(str(o) for o in octets)


def colons(*groups):
    return ":".join(groups)


def dot(*labels):
    return ".".join(labels)


class TestNetworkShapes(unittest.TestCase):
    """Addresses, MACs and host names. Every value is joined at runtime (module docstring)."""

    def test_a_public_ipv4_address_is_caught_and_a_port_is_not_part_of_the_finding(self):
        public = ip4(52, 1, 2, 3)
        self.assertEqual(classes(f"the box is at {public}."), ["ip_address"])
        text = f"curl http://{public}:8080/x"
        [hit] = detect.find(text)
        self.assertEqual(text[hit.start:hit.end], public)
        self.assertEqual(classes(f"tailnet node {ip4(100, 101, 7, 9)}"), ["ip_address"])
        # after a percent escape it is still an address
        for text in ("http%3A%2F%2F" + public, "x%2f" + public, "q%3D" + public, "a%20" + public, f"build {public}"):
            self.assertEqual(classes(text), ["ip_address"], text)
        # a host name that spells the address with dashes, any case
        for name in ("-".join(("ec2", "52", "1", "2", "3")) + ".compute-1.amazonaws.com",
                     "-".join(("EC2", "52", "1", "2", "3")) + ".compute-1.amazonaws.com",
                     "-".join(("c", "73", "1", "2", "3")) + ".hsd1.ca.comcast.net",
                     "-".join(("52", "1", "2", "3")) + ".static.example.net"):
            self.assertEqual(classes(name), ["ip_address"], name)
        self.assertEqual(classes("-".join(("ip", "10", "0", "0", "5")) + ".ec2.internal"), ["host", "private_ip"])
        self.assertEqual(classes("-".join(("release", "1", "2", "3", "4")) + ".zip"), [])   # a file name

    def test_addresses_that_say_nothing_about_a_network_pass(self):
        for value in (ip4(127, 0, 0, 1) + ":11434", ip4(0, 0, 0, 0), ip4(192, 0, 2, 10), ip4(198, 51, 100, 7),
                      ip4(203, 0, 113, 99), ip4(8, 8, 8, 8), ip4(1, 1, 1, 1), ip4(169, 254, 169, 254),
                      ip4(255, 255, 255, 0), ip4(10, 0, 0, 0) + "/8", ip4(100, 64, 0, 0) + "/10",
                      ip4(224, 0, 0, 251), ip4(100, 100, 100, 100)):
            self.assertEqual(classes(f"see {value} here"), [], value)

    def test_a_version_string_or_a_longer_dotted_number_is_not_an_address(self):
        for text in ("release v" + ip4(4, 2, 1, 7), "version " + ip4(10, 0, 19041, 1), "version " + ip4(10, 2, 3, 4),
                     "readability-lxml " + ip4(0, 8, 4, 1), "oid " + ip4(1, 3, 6, 1) + ".4.1", "x" + ip4(52, 2, 3, 4),
                     "pkg_" + ip4(52, 2, 3, 4)):
            self.assertEqual(classes(text), [], text)

    def test_a_document_section_or_figure_number_is_not_an_address(self):
        """A model card cites sections four levels deep (2026-12-15: a research brief's citations)."""
        for text in ("Figure " + ip4(6, 5, 4, 2) + ".A", "Fig. " + ip4(6, 5, 4, 3), "section " + ip4(6, 2, 3, 2),
                     "(§" + ip4(6, 5, 4, 2) + ")", "Section " + ip4(6, 5, 4, 2)):
            self.assertEqual(classes(text), [], text)
        # the same number with no citation word before it is still an address
        self.assertEqual(classes("host " + ip4(6, 5, 4, 2) + " here"), ["ip_address"])
        # a citation word does not clear what no section number looks like (security review, 2026-12-15)
        ula = ":".join(("fd12", "3456", "789a", "", "1"))
        for text in ("[section " + ip4(192, 168, 1, 20) + "]", "§" + ip4(172, 16, 5, 9),
                     "network section " + ip4(10, 20, 30, 40) + " is the gateway", "section " + ip4(10, 1, 2, 3) + ":22",
                     "section " + ula,
                     "Fig.\n" + ip4(10, 1, 2, 3), "Fig. " + ip4(34, 82, 11, 5) + " is the bastion", "section " + ip4(6, 5, 4, 2) + "/24"):
            self.assertNotEqual(classes(text), [], text)

    def test_a_pinned_requirement_is_a_version_and_a_bare_dotted_quad_is_still_an_address(self):
        """uv export writes four-part pins into constraints.txt (2026-12-12: cuda and nvidia wheels)."""
        for op in ("==", "===", "~=", ">=", "<=", "!="):
            line = f"cuda-toolkit{op}" + ip4(13, 0, 3, 0) + " ; sys_platform == 'linux'"
            self.assertEqual(classes(line), [], line)
        # uv export writes no space after the operator; a spaced form is not taken as a pin
        self.assertEqual(classes("nvidia-cudnn-cu13 == " + ip4(9, 24, 0, 43)), ["ip_address"])
        self.assertEqual(classes("torch[cuda]>=" + ip4(2, 5, 1, 0) + "  # pinned"), [])
        self.assertEqual(classes("the build host is " + ip4(13, 0, 3, 7)), ["ip_address"])
        self.assertEqual(classes("redirect > " + ip4(13, 0, 3, 7)), ["ip_address"])
        self.assertEqual(classes("nas at " + ip4(10, 0, 0, 5)), ["private_ip"])
        # A comparison that is not a requirements line still names an address (security review,
        # 2026-12-12): shell tests, code comparisons, a trailing word, IPv6.
        for line, want in (("if [[ $IP == " + ip4(192, 168, 1, 10) + " ]]; then", "private_ip"),
                           ("ip != " + ip4(10, 20, 30, 40) + " and more", "private_ip"),
                           ("  allow >= " + ip4(172, 16, 5, 9) + " now", "private_ip"),
                           ("peer==" + colons("2a01", "5", "6", "7", "", "2"), "ip_address")):
            self.assertEqual(classes(line), [want], line)

    def test_ipv4_carrying_ipv6_blocks_named_as_networks_pass(self):
        """A URL guard names these prefixes to unwrap the IPv4 address inside them."""
        for block in ("::/96", "::ffff:0:0:0/96", "64:ff9b::/96"):
            self.assertEqual(classes("blocked: " + block), [], block)

    def test_a_private_address_is_its_own_class(self):
        self.assertEqual(classes("nas at " + ip4(192, 168, 1, 20)), ["private_ip"])
        self.assertEqual(classes("vm at " + ip4(10, 0, 0, 5)), ["private_ip"])
        self.assertEqual(classes("subnet " + ip4(10, 0, 20, 0) + "/24"), ["private_ip"])

    def test_ipv6(self):
        self.assertEqual(classes("peer " + colons("2a01", "5", "6", "7", "", "2")), ["ip_address"])
        self.assertEqual(classes("peer " + colons("2a01", "", "1")), ["ip_address"])   # short, but global unicast
        self.assertEqual(classes("ula " + colons("fd12", "3456", "789a", "", "1")), ["private_ip"])
        # Tailscale's IPv6 range sits inside the private-use block but names one node
        self.assertEqual(classes("node " + colons("fd7a", "115c", "a1e0", "", "1234")), ["ip_address"])
        self.assertEqual(classes("node " + colons("fd7a", "115c", "a1e0", "ab12", "4843", "cd96", "6258", "b240")),
                         ["ip_address"])
        # a full link-local address keeps its interface id, often built from the MAC
        self.assertEqual(classes("ll " + colons("fe80", "", "1c2b", "3dff", "fe4e", "5f60")), ["ip_address"])
        for text in ("doc " + colons("2001", "db8", "", "1"), "lo " + colons("", "", "1"), "at 10:30:00 today",
                     "a[1" + colons("", "") + "2]", "gw " + colons("fe80", "", "1"), "std" + colons("", "") + "vector"):
            self.assertEqual(classes(text), [], text)

    def test_mac_address(self):
        self.assertEqual(classes("en0 " + colons("3c", "22", "fb", "12", "34", "56")), ["mac_address"])
        self.assertEqual(classes("en0 " + "-".join(("3c", "22", "fb", "12", "34", "56"))), ["mac_address"])
        self.assertEqual(classes("port " + dot("3c22", "fb12", "3457")), ["mac_address"])   # Cisco's form
        for value in (colons(*["00"] * 6), colons(*["ff"] * 6), colons("00", "00", "5e", "00", "53", "01"),
                      dot("2024", "0101", "1200"), dot("dead", "beef", "cafe")):
            self.assertEqual(classes("mac " + value), [], value)

    def test_names_in_a_private_namespace(self):
        for value in (dot("joes-mbp", "local"), dot("kitchen-pi", "home", "arpa"), dot("builder", "tail1234", "ts", "net"),
                      dot("office-nas2", "lan"), dot("Ledger-Box", "internal"), dot("jane-laptop", "corp", "internal"),
                      dot("jane-laptop", "git", "lan"), dot("nas", "tail1234", "ts", "net")):
            self.assertEqual(classes(f"reach {value} now"), ["host"], value)
        # inside a URL, with or without a port and a path
        for url in ("https://" + dot("box", "tail1234", "ts", "net") + "/x", "http://" + dot("nas-2", "lan") + ":8080",
                    "ssh://" + dot("joes-mbp", "local") + ":22/repo"):
            self.assertEqual(classes(url), ["host"], url)
        # a git remote is also an email shape; the host still blocks
        self.assertIn("host", classes("git" + AT + dot("box", "tail1234", "ts", "net") + ":r"))

    def test_a_percent_encoded_host_is_found_and_never_crashes_the_detector(self):
        from urllib.parse import quote
        encoded = "u=" + quote("https://" + dot("box", "tail1234", "ts", "net") + "/", safe="").replace(".", "%2E")
        self.assertIn("host", classes(encoded))
        # a generic name after an encoded `//` passes, and no match starts inside the escape
        self.assertEqual(classes("http%3A%2F%2F" + dot("db", "internal") + "%3A5432"), [])
        self.assertEqual(classes("http%3A%2F%2F" + dot("office-nas2", "lan") + "%3A5432"), ["host"])
        self.assertTrue(all(not detect.allowed(h, encoded) for h in detect.find(encoded, allow=False)
                            if h.rule == "encoded"))
        for text in ("reach nas.lan now", "db.internal:5432", "host.docker.internal", "model-runner.docker.internal",
                     "api.default.svc.cluster.local", "threading.local() here", "settings.local.json",
                     "~/.local/state/x", "printer.home.arpa", "the .local suffix"):
            self.assertEqual(classes(text), [], text)

    def test_the_machines_own_names_only_where_a_host_goes(self):
        with mock.patch.object(detect, "MACHINE_NAMES_OVERRIDE", frozenset({"atlas"})):
            for text in ("ssh atlas", "me" + AT + "atlas", "http://atlas:8080/", "atlas:22", "Host atlas",
                         "HostName Atlas", dot("atlas", "local"), "scp f atlas:/tmp/x", "rsync -a atlas:~/x .",
                         "Host: atlas", "host: atlas", "HOST=atlas", "--host atlas", "ssh -p 22 atlas",
                         "ssh -i key -p 22 me" + AT + "atlas", '{"host": "atlas"}', 'host: "atlas"',
                         "hostname: atlas", "HOSTNAME=atlas", "host:  atlas", "ProxyJump atlas",
                         "ssh -oPort=22 atlas", "ssh -p22 atlas", "ssh -- atlas", "remote_host: atlas",
                         "HOST_NAME=atlas"):
                found = {(h.cls, h.rule) for h in detect.find(text)}
                self.assertIn(("host", "machine"), found, text)
            for text in ("the atlas of maps", "atlas-two:22", "atlases", "my.atlas:9", AT + "atlas",
                         "'" + AT + "atlas/ui'", "ssh into the atlas room", "open atlas://settings",
                         "the host is atlas", "hostatlas"):
                self.assertEqual(classes(text), [], text)
        with mock.patch.object(detect, "MACHINE_NAMES_OVERRIDE", frozenset()):
            self.assertEqual(classes("ssh atlas"), [])

    def test_machine_names_are_read_and_a_failed_read_is_said(self):
        import io
        detect._probed_machine_names.cache_clear()
        self.addCleanup(detect._probed_machine_names.cache_clear)
        darwin = (mock.patch.object(detect.sys, "platform", "darwin"),
                  mock.patch.object(detect.os.path, "exists", return_value=True))
        with darwin[0], darwin[1], mock.patch.object(detect.socket, "gethostname", return_value="Atlas-2.example.org"), \
                mock.patch.object(detect.subprocess, "run",
                                  side_effect=[mock.Mock(returncode=0, stdout="atlas-bonjour\n"),
                                               detect.subprocess.TimeoutExpired("scutil", 2)]), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(detect._probed_machine_names(), frozenset({"atlas-2", "atlas-bonjour"}))
        self.assertIn("could not read the machine's ComputerName (TimeoutExpired)", err.getvalue())
        detect._probed_machine_names.cache_clear()
        darwin = (mock.patch.object(detect.sys, "platform", "darwin"),
                  mock.patch.object(detect.os.path, "exists", return_value=True))
        with darwin[0], darwin[1], mock.patch.object(detect.socket, "gethostname", return_value="localhost"), \
                mock.patch.object(detect.subprocess, "run",
                                  side_effect=[mock.Mock(returncode=1, stdout=""),
                                               mock.Mock(returncode=0, stdout="Some Person's Mac\n")]), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            # localhost, an unread name and a name that is not a host label are dropped
            self.assertEqual(detect._probed_machine_names(), frozenset())
        self.assertIn("could not read the machine's LocalHostName (exit 1)", err.getvalue())
        self.assertIn("no usable machine name was found", err.getvalue())
        # the scutil call decodes as UTF-8 whatever the locale, so a curly apostrophe cannot raise
        detect._probed_machine_names.cache_clear()
        with mock.patch.object(detect.sys, "platform", "darwin"), \
                mock.patch.object(detect.os.path, "exists", return_value=True), \
                mock.patch.object(detect.socket, "gethostname", return_value="atlas"), \
                mock.patch.object(detect.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="atlas\n")) as run:
            detect._probed_machine_names()
        self.assertEqual({(c.kwargs["encoding"], c.kwargs["errors"]) for c in run.call_args_list}, {("utf-8", "replace")})

    def test_commit_messages_carry_the_network_classes(self):
        found = {h.cls for h in detect.find_message("deploy to " + ip4(52, 1, 2, 3) + " and " + dot("joes-mbp", "local"))}
        self.assertEqual(found, {"ip_address", "host"})


class TestSeverity(unittest.TestCase):
    deadline = detect.PRIVATE_ROOT_BLOCK_FROM
    before = detect.PRIVATE_ROOT_BLOCK_FROM - datetime.timedelta(days=1)

    def hit(self, cls, rule="shape"):
        return detect.Hit(0, 1, cls, rule)

    def test_network_classes(self):
        for cls in ("ip_address", "mac_address", "host"):
            self.assertEqual(detect.severity("gate", self.hit(cls)), "block", cls)
            self.assertEqual(detect.severity("gate", self.hit(cls), "skills/x/SKILL.md"), "block", cls)
            for path in ("tasks/plan.md",):
                self.assertEqual(detect.severity("gate", self.hit(cls), path, today=self.before), "warn", cls)
                self.assertEqual(detect.severity("gate", self.hit(cls), path, today=self.deadline), "block", cls)
            self.assertEqual(detect.severity("publish", self.hit(cls)), "block", cls)
            self.assertEqual(detect.severity("review", self.hit(cls)), "block", cls)
        self.assertEqual(detect.severity("gate", self.hit("private_ip")), "warn")
        self.assertIsNone(detect.severity("publish", self.hit("private_ip")))

    def test_gate(self):
        self.assertEqual(detect.severity("gate", self.hit("secret")), "block")
        self.assertEqual(detect.severity("gate", self.hit("term")), "block")
        self.assertEqual(detect.severity("gate", self.hit("term"), "skills/x/SKILL.md"), "block")
        # working folders: a loud warning until the deadline, then a block like anywhere else
        for path in ("tasks/plan.md",):
            self.assertEqual(detect.severity("gate", self.hit("term"), path, today=self.before), "warn")
            self.assertEqual(detect.severity("gate", self.hit("term"), path, today=self.deadline), "block")
        # the retired research folder is no working folder: a term there blocks on any date
        self.assertEqual(detect.severity("gate", self.hit("term"), "_RESEARCH/a.md", today=self.before), "block")
        self.assertEqual(detect.severity("gate", self.hit("term"), "skills/x/SKILL.md", today=self.before), "block")
        self.assertEqual(detect.severity("gate", self.hit("email"), "tasks/plan.md", today=self.deadline), "warn")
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
        for consumer in ("gate", "review", "mail", "publish"):   # a board ID is not sensitive (2026-12-14)
            self.assertIsNone(detect.severity(consumer, self.hit("work_item")), consumer)
        self.assertEqual(detect.severity("mail", self.hit("invisible", "tag-smuggling")), "block")


if __name__ == "__main__":
    unittest.main()
