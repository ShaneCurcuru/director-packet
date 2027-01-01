# Copyright 2026 Shane Curcuru
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Tests with made-up mail. Nothing here reads the network."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
import unittest.mock
from datetime import date
from pathlib import Path

ACCESS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ACCESS))
import mail_source as M

DEV = "dev@foo.apache.org"


def raw(mid="a@x", when="Mon, 30 Nov 2026 10:00:00 +0000", lid="<dev.foo.apache.org>", body="Hello", **headers):
    lines = {"From": "Kim Lee <kimlee@example.org>", "Subject": "Hi", "Date": when, "Message-ID": f"<{mid}>"}
    lines |= ({"List-Id": lid} if lid else {}) | {k.replace("_", "-"): v for k, v in headers.items()}
    return ("".join(f"{k}: {v}\n" for k, v in lines.items()) + f"\n{body}\n").encode("utf-8", "surrogateescape")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def maildir(self, name, *mails, state=None):
        folder = self.root / name
        (folder / "cur").mkdir(parents=True)
        for n, mail in enumerate(mails):
            (folder / "cur" / (f"{n}.Q{n:032x}.h:2,S" if state else f"{n}.h:2,S")).write_bytes(mail)
        if state:
            (folder / M.STATE_FILE).write_text(json.dumps({"list": state}))
        return folder

    def settings(self, **mail):
        return M.read_settings({"archive": str(self.root), **{k.replace("_", "-"): v for k, v in mail.items()}})


class Rules(Base):
    def test_which_lists_are_private(self):
        none = M.MailSettings()
        for name in ("dev@foo.apache.org", "user@foo.apache.org", "Users@Foo.apache.org", " commits@foo.apache.org"):
            self.assertFalse(M.is_private(name, none), name)
        for name in (
            "private@foo.apache.org",
            "PRIVATE@foo.apache.org",
            "members@apache.org",
            "dev@apache.org",
            "board@apache.org",
            "security@foo.apache.org",
            "issues@foo.apache.org",
            "developers@foo.apache.org",
            "private-dev@foo.apache.org",
            "dev",
            "",
        ):
            self.assertTrue(M.is_private(name, none), name)

    def test_the_users_lists_win_and_private_wins_over_public(self):
        s = self.settings(
            public_folders=[
                "Issues@foo.apache.org",
                "private@foo.apache.org",
                "users@apache.org",
                "dev@both.apache.org",
            ],
            private_folders=["dev@foo.apache.org", "dev@both.apache.org"],
        )
        for name in ("issues@foo.apache.org", "private@foo.apache.org", "users@apache.org"):
            self.assertFalse(M.is_private(name, s), name)
        for name in ("dev@foo.apache.org", "dev@both.apache.org"):
            self.assertTrue(M.is_private(name, s), name)

    def test_a_private_folder_is_not_found(self):
        for name in (DEV, "private@foo.apache.org", "members@apache.org", "issues@foo.apache.org"):
            self.maildir(name)
        self.assertEqual(M.local_folder(DEV, self.settings()), self.root / DEV)
        for name in ("private@foo.apache.org", "members@apache.org", "issues@foo.apache.org", "users@foo.apache.org"):
            self.assertIsNone(M.local_folder(name, self.settings()), name)
        self.assertIsNone(M.local_folder(DEV, self.settings(private_folders=[DEV])))

    def test_a_public_list_cannot_point_at_a_private_folder(self):
        private = self.maildir("private@foo.apache.org")
        self.maildir("private@foo.apache.org/inner")
        other = self.maildir("mine")
        (self.root / DEV).symlink_to(private)
        self.assertIsNone(M.local_folder(DEV, self.settings()))
        inner = self.maildir("members@apache.org/inner")
        step = self.maildir("store")
        (self.root / "step").symlink_to(self.root / "private@bar.apache.org")
        (self.root / "private@bar.apache.org").symlink_to(step)
        (self.root / "half").mkdir()
        (self.root / "half/cur").symlink_to(private / "cur")
        for folder in (private, private / "inner", inner, self.root / "step", self.root / "half"):
            self.assertIsNone(M.local_folder(DEV, self.settings(folders={DEV: str(folder)})))
        self.assertEqual(M.local_folder(DEV, self.settings(folders={DEV: str(other)})), other)
        self.assertIsNone(M.local_folder(DEV, self.settings(folders={DEV: str(other)}, private_folders=["mine"])))

    def test_mistakes_in_the_settings_stop_the_run(self):
        for mail in (
            [],
            {"private_folders": ["dev@foo.apache.org"]},
            {"private-folders": "dev@foo.apache.org"},
            {"public-folders": [1]},
            {"archive": ""},
            {"folders": {"dev": "~/x"}},
            {"folders": {DEV: None}},
            *(
                {"private-folders": [name]}
                for name in ("/mail/" + DEV, DEV + "/", f"<{DEV}>", "mailto:" + DEV, "dev@foo", DEV + ".", "a@b@c.org")
            ),
        ):
            with self.assertRaises(ValueError, msg=mail):
                M.read_settings(mail)
        (self.root / "settings").mkdir()
        self.assertEqual(M.mail_settings(self.root), M.MailSettings())
        for text in ("{", '{"mail": {"privat-folders": []}}', "[]"):
            (self.root / "settings/my-settings.json").write_text(text)
            with self.assertRaises(SystemExit, msg=text):
                M.mail_settings(self.root)
        (self.root / "settings/my-settings.json").write_text('{"mail": {"archive": "../m"}}')
        self.assertEqual(M.mail_settings(self.root).archive, (self.root / "../m").resolve())


class Reading(Base):
    def folder(self, *mails, **options):
        return M.Folder(self.maildir(DEV, *mails, **options), DEV)

    def test_a_mail_looks_as_it_does_in_ponymail(self):
        [m] = self.folder(raw(Subject="Viele\n =?utf-8?q?Gr=C3=BC=C3=9F?=\n =?utf-8?q?e?=\n and\n more")).month(
            "2026-11"
        )
        self.assertEqual(
            m,
            {
                "from": "Kim Lee <ki...@example.org>",
                "subject": "Viele Grüße and more",
                "epoch": 1796032800,
                "mid": "<a@x>?<dev.foo.apache.org>",
            },
        )

    def test_senders(self):
        for sender, want in (
            ("k@x.org", "k...@x.org"),
            ('"Ann (Jira)" <jira@apache.org>', '"Ann (Jira)" <ji...@apache.org>'),
            ("=?utf-8?q?Lee=2C_Kim?= <kim@x.org>", '"Lee, Kim" <ki...@x.org>'),
            ("Jos\udcc3\udca9 <jo@x.org>", "José <jo...@x.org>"),
            ("=?no-such-set?q?Kim?= <kim@x.org>", "Kim <ki...@x.org>"),
            ("kim@[1.2.3.4]", "ki...@[1.2.3.4]"),
            ('"kim lee"@x.org', '"k...@x.org'),
            ("j\udce9r@x.org", "j\ufffd...@x.org"),
            ("=?a\0b?q?Kim?= <kim@x.org>", "Kim <ki...@x.org>"),
            ("", ""),
        ):
            self.assertEqual(M.shorten(sender), want)

    def test_months_are_in_utc_and_a_broken_date_has_a_fallback(self):
        folder = self.folder(
            raw("a@x", "Mon, 30 Nov 2026 23:30:00 -0100"),
            raw("b@x", "nonsense", Received="from a by b;\n Sun, 29 Nov 2026 10:00:00 +0000"),
            raw("c@x", "nonsense"),
        )
        self.assertEqual([m["mid"][:5] for m in folder.month("2026-12")], ["<a@x>"])
        self.assertEqual([m["mid"][:5] for m in folder.month("2026-11")], ["<b@x>"])

    def test_mail_of_another_list_is_skipped(self):
        others = [
            raw("b@x", lid="<private.foo.apache.org>"),
            raw("c@x", lid=""),
            raw("d@x", lid="<dev.foo.apache.org>\nList-Id: <private.foo.apache.org>"),
            raw("a@x"),  # a second copy
        ]
        folder = self.folder(raw("a@x", lid='"Foo dev" <DEV.foo.apache.org>'), *others)
        self.assertEqual(list(folder.mails), ["<a@x>"])
        self.assertIsNone(folder.full("<b@x>"))

    def test_a_repeated_id_counts_twice_only_in_an_archive(self):
        """The archive tool stores a mail twice only if PonyMail has it twice. Elsewhere it is a second copy."""
        mails = (raw("a@x", X_Copy="1"), raw("a@x", X_Copy="2"))
        self.assertEqual(len(self.folder(*mails, state=DEV).month("2026-11")), 2)
        self.assertEqual(len(M.Folder(self.maildir("other", *mails), DEV).month("2026-11")), 1)

    def test_an_archived_list_may_have_had_another_name(self):
        old = raw("a@x", lid="<dev.foo.incubator.apache.org>")
        self.assertEqual(len(self.folder(old, state=DEV).mails), 1)
        self.assertEqual(len(M.Folder(self.root / DEV, "users@foo.apache.org").mails), 0)

    def test_text(self):
        parts = (
            'MIME-Version: 1.0\nContent-Type: multipart/alternative; boundary="b"\n\n--b\nContent-Type: text/html\n\n'
            "<p>no</p>\n--b\nContent-Type: text/plain; charset=iso-8859-1\n"
            "Content-Transfer-Encoding: quoted-printable\n\n+1 caf=E9\n--b--\n"
        )
        self.assertEqual(M.text_of(parts.encode()).strip(), "+1 café")
        self.assertEqual(M.text_of(b"Content-Type: text/html\n\n<p>x</p>"), "")
        self.assertEqual(M.text_of("Content-Type: text/plain; charset=odd\n\né".encode()), "é")

    def test_an_attachment_is_not_the_text(self):
        text = b"Content-Type: text/plain\nContent-Disposition: attachment; filename=log.txt\n\n+1\n"
        self.assertEqual(M.text_of(text), "")

    def test_a_mail_that_cannot_be_stored_is_left_out(self):
        self.assertEqual(list(self.folder(raw("\udce9@x"), raw("b@x")).mails), ["<b@x>"])

    def test_long_headers(self):
        self.assertEqual(len(self.folder(raw(X_Long="a" * 2 * M.HEADER_BYTES, Subject="Hi")).mails), 1)


class Service(Base):
    def setUp(self):
        super().setUp()
        self.asked = []
        self.maildir(DEV, raw("a@x"), raw("b@x"), raw("c@x", Content_Type="text/html"))

    def source(self, answer=None, **mail):
        def fetch(url):
            self.asked.append(url)
            return answer or {"emails": [{"mid": "web"}], "hits": 1, "active_months": {"2026-11": 3}}

        return M.MailSource(fetch, self.settings(**mail))

    def test_a_whole_month_comes_from_the_folder(self):
        source = self.source()
        self.assertEqual(len(source.past_month("dev", "foo.apache.org", "2026-11", 3)), 3)
        self.assertEqual((self.asked, source.months), ([], 1))

    def test_otherwise_ponymail_is_asked(self):
        for name, count, options in (
            ("dev", 4, {}),  # one is missing here
            ("dev", 2, {}),  # one was removed there
            ("users", 3, {}),
            ("dev", 3, {"private_folders": [DEV]}),
        ):
            self.asked.clear()
            source = self.source(**options)
            self.assertEqual(source.past_month(name, "foo.apache.org", "2026-11", count), [{"mid": "web"}])
            self.assertEqual((len(self.asked), source.used()), (1, None))

    def test_a_folder_that_cannot_be_read_is_no_reason_to_stop(self):
        source = self.source()
        source.past_month("dev", "foo.apache.org", "2026-11", 3)
        for file in (self.root / DEV / "cur").iterdir():
            file.rename(file.with_name(f"{file.name}T"))  # a mail program marks it
        self.assertEqual(source.full("web", "<a@x>", "dev", "foo.apache.org")["emails"], [{"mid": "web"}])

    def test_folders_of_one_project_stay_open(self):
        self.maildir("users@foo.apache.org")
        source = self.source()
        with unittest.mock.patch.object(M, "Folder", wraps=M.Folder) as opened:
            for name, domain in (("dev", "foo"), ("users", "foo"), ("dev", "foo"), ("dev", "bar"), ("dev", "foo")):
                source.full("web", "<a@x>", name, f"{domain}.apache.org")
        self.assertEqual(opened.call_count, 3)

    def test_it_says_when_a_folder_is_not_used(self):
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            self.source(folders={"private@foo.apache.org": "/x", "dev@bar.apache.org": str(self.root / DEV)})
        self.assertIn("1 of your mail folders", out.getvalue())
        self.assertNotIn("private@", out.getvalue())

    def test_single_mails(self):
        source = self.source({"body": "web"})
        local = source.full("web", " <a@x>", "dev", "foo.apache.org")
        self.assertEqual(local, {"from_raw": "Kim Lee <kimlee@example.org>", "body": "Hello\n"})
        self.assertEqual(self.asked, [])
        for message, name in (("<c@x>", "dev"), ("<z@x>", "dev"), ("<a@x>", "users"), ("", "dev")):
            self.assertEqual(source.full("a b", message, name, "foo.apache.org"), {"body": "web"})
        self.assertEqual(self.asked[0], "https://lists.apache.org/api/email.lua?id=a%20b")

    def test_what_ponymail_is_asked(self):
        source = self.source()
        source.month("dev", "foo.apache.org", "2026-12")
        source.search("foo.apache.org", date(2026, 1, 1), date(2026, 2, 1), "vote")
        start = "https://lists.apache.org/api/stats.lua?list="
        self.assertEqual(
            self.asked,
            [
                f"{start}dev&domain=foo.apache.org&d=2026-12",
                f"{start}%2A&domain=foo.apache.org&d=dfr%3D2026-01-01%7Cdto%3D2026-02-01&header_subject=vote",
            ],
        )

    def test_answers_that_are_not_whole_are_errors(self):
        for answer in (
            {"emails": [], "hits": 2, "active_months": {}},
            {"emails": [], "hits": 0},
            {"error": "x"},
        ):
            with self.assertRaises(ValueError, msg=answer):
                self.source(answer).month("dev", "foo.apache.org", "2026-11")
        empty = {"emails": {}, "active_months": {}}
        self.assertEqual(self.source(empty).month("dev", "foo.apache.org", "2026-11"), ([], {}))

    def test_links(self):
        self.assertEqual(M.thread_url("abc"), "https://lists.apache.org/thread/abc")
        self.assertEqual(
            M.thread_url("<a?<b/c@x>?<dev.foo.apache.org>"),
            "https://lists.apache.org/thread/%3Ca%3F%3Cb%2Fc%40x%3E?%3Cdev.foo.apache.org%3E",
        )


if __name__ == "__main__":
    unittest.main()
