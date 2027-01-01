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
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mail_archive as A
from asf_access import Answer, NotAllowedError
from mail_source import MailSettings, MailSource

DEV = "dev@foo.apache.org"


def raw(n, body="Hello"):
    return (
        f"From: Kim Lee <kim@example.org>\nSubject: Hi\nDate: Mon, 30 Nov 2026 10:00:0{n} +0000\n"
        f"Message-ID: <{n}@x>\nList-Id: <dev.foo.apache.org>\n\n{body}\n"
    ).encode()


def mbox(*mails):
    return b"".join(b"From x Mon Nov 30 10:00:00 2026\n" + m.replace(b"\nFrom ", b"\n>From ") + b"\n" for m in mails)


class Web:
    """Stands in for the list archive. ``months`` has the mbox file of each month."""

    def __init__(self, months, counts=None, **more):
        self.months, self.more, self.asked = months, more, []
        self.counts = counts or {m: data.count(b"From x ") for m, data in months.items()}

    def json(self, url):
        self.asked.append(url)
        return {"active_months": self.counts, **self.more}

    def open(self, url):
        self.asked.append(url)
        return Answer(url, 200, {}, self.months[url.partition("date=")[2]])


class Split(unittest.TestCase):
    def test_mails_come_back_as_they_were(self):
        mails = [raw(1), raw(2, "a\n\nFrom here on\n"), raw(3, "no blank\r\x0cline")]
        self.assertEqual(A.split_mbox(mbox(*mails)), mails)
        self.assertEqual(A.split_mbox(mbox(raw(1)).replace(b"\n", b"\r\n")), [raw(1)])
        self.assertEqual(A.split_mbox(b"From x\nA: b\n\n>>From me\n\n"), [b"A: b\n\n>From me\n"])

    def test_a_cut_off_file_is_an_error(self):
        whole = mbox(raw(1), raw(2))
        for data in (whole[:-1], whole[:-9], b"<html>busy</html>\n", b"From x\n"):
            with self.assertRaises(ValueError, msg=data):
                A.split_mbox(data)
        self.assertEqual(A.split_mbox(b""), [])


class Sent(unittest.TestCase):
    def test_times_do_not_depend_on_this_computer(self):
        with mock.patch.dict(os.environ, {"TZ": "America/New_York"}):
            time.tzset()
            try:
                for zone, want in (("-0000", 1796032800), ("", 1796032800), ("+0100", 1796029200)):
                    self.assertEqual(A.sent(f"Date: Mon, 30 Nov 2026 10:00:00 {zone}\n\n".encode()), want, zone)
            finally:
                os.environ.pop("TZ")
                time.tzset()
        for date in ("", "Date: nonsense\n"):
            self.assertIsNone(A.sent(f"{date}\n".encode()))


class Run(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "mail"

    def update(self, web, since="0000-00", until="9999-99", **options):
        self.out = io.StringIO()
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.out):
            return A.update(web, self.root, DEV, since, until, "2027-01-27", **options)

    def files(self):
        return sorted((self.root / DEV / "cur").iterdir())

    def test_a_new_archive_and_an_update(self):
        web = Web({"2026-10": mbox(raw(1)), "2026-11": mbox(raw(2), raw(3))})
        self.assertTrue(self.update(web))
        self.assertEqual([f.read_bytes() for f in self.files()], [raw(1), raw(2), raw(3)])
        self.assertEqual({oct(f.stat().st_mode & 0o777) for f in self.files()}, {"0o600"})
        self.assertEqual(oct((self.root / DEV).stat().st_mode & 0o777), "0o700")
        self.assertEqual(self.files()[0].stat().st_mtime, 1796032801)
        self.assertNotRegex(self.out.getvalue(), "Kim|example|Hello")
        self.assertEqual(list((self.root / DEV / "tmp").iterdir()), [])
        # Nothing changed, so only the counts are read.
        again = Web(web.months)
        self.assertTrue(self.update(again))
        self.assertEqual(len(again.asked), 1)
        # One more mail: that month again, and only the new mail is stored.
        more = Web({**web.months, "2026-11": mbox(raw(2), raw(3), raw(4))})
        self.assertTrue(self.update(more))
        self.assertEqual((len(more.asked), len(self.files())), (2, 4))

    def test_the_collectors_can_read_it(self):
        self.update(Web({"2026-11": mbox(raw(2), raw(3))}))
        source = MailSource(None, MailSettings(archive=self.root))
        self.assertEqual(len(source.past_month("dev", "foo.apache.org", "2026-11", 2)), 2)
        self.assertEqual(source.full("", "<2@x>", "dev", "foo.apache.org")["body"], "Hello\n")

    def test_an_archive_made_by_quincy_goes_on(self):
        """The file name and the state file must stay as quincy makes them, or it would store each mail twice."""
        self.update(Web({"2026-10": mbox(raw(1))}))
        self.assertRegex(self.files()[0].name, r"^1796032801\.Q0d286b77ff44a552500d8cb7887b3e60\.[\w-]+:2,S$")
        state = json.loads((self.root / DEV / A.STATE_FILE).read_text())
        month = {"expected": 1, "stored": 1, "complete": True}
        self.assertEqual(state, {"version": 1, "list": DEV, "format": "maildir", "months": {"2026-10": month}})

    def test_a_stopped_run_goes_on(self):
        whole = {f"2026-{m:02d}": mbox(raw(m)) for m in range(1, 8)}
        web = Web({**whole, "2026-02": mbox(raw(2))[:-4]})
        self.assertFalse(self.update(web))  # one month is cut off, and the others are read
        self.assertEqual((len(web.asked), len(self.files())), (1 + 6 + A.DOWNLOADS, 6))
        web = Web(whole)
        self.assertTrue(self.update(web))
        self.assertEqual((len(web.asked), len(self.files())), (2, 7))

    def test_a_site_in_trouble_is_left_alone(self):
        months = [f"2026-{m:02d}" for m in range(1, 8)]
        web = Web(dict.fromkeys(months, b"<html>"), dict.fromkeys(months, 1))
        self.assertFalse(self.update(web))
        self.assertEqual(len(web.asked), 1 + A.FAILURES * A.DOWNLOADS)
        web.open = mock.Mock(side_effect=NotAllowedError("busy"))
        self.assertFalse(self.update(web))
        self.assertEqual(web.open.call_count, 1)

    def test_recent_months_are_always_read_again_and_others_with_refresh(self):
        web = Web({"2026-10": mbox(raw(1)), "2026-12": mbox(raw(2)), "2027-01": mbox(raw(3))})
        self.update(web)
        for refresh, want in ((False, 1 + 2), (True, 1 + 3)):
            web.asked.clear()
            self.update(web, refresh=refresh)
            self.assertEqual(len(web.asked), want)
        self.assertEqual(A.month_before("2026-12-31"), "2026-11")

    def test_fewer_mails_than_counted(self):
        self.assertTrue(self.update(Web({"2026-11": mbox(raw(1))}, {"2026-11": 3})))
        self.assertIn("fewer mails than it counts for 2026-11", self.out.getvalue())
        self.assertTrue(self.update(Web({"2026-11": b""}, {"2026-11": 3})))  # nothing is read, but still said
        self.assertIn("fewer mails than it counts for 2026-11", self.out.getvalue())
        self.assertFalse(self.update(Web({"2026-10": b""}, {"2026-10": 3})))  # read again next time
        self.assertEqual(list(json.loads((self.root / DEV / A.STATE_FILE).read_text())["months"]), ["2026-11"])

    def test_choice_of_months_and_dry_run(self):
        web = Web({"2026-09": mbox(raw(1)), "2026-10": mbox(raw(2)), "2026-11": mbox(raw(3))})
        self.assertTrue(self.update(web, "2026-10", "2026-10", dry_run=True))
        self.assertIn("1 months to read, with 1 mails", self.out.getvalue())
        self.assertFalse(self.root.exists())
        self.update(web, "2026-10", "2026-10")
        self.assertEqual(len(self.files()), 1)

    def test_a_list_the_archive_calls_private_is_left_alone(self):
        for web in (Web({"2026-11": mbox(raw(1))}, private=True), Web({}, {})):
            self.assertFalse(self.update(web))
            self.assertFalse(self.root.exists())

    def test_two_runs_at_once(self):
        with A.Maildir(self.root, DEV):
            self.assertFalse(self.update(Web({"2026-11": mbox(raw(1))})))
        self.assertIn("another run", self.out.getvalue())

    def test_a_state_file_of_another_list_is_not_used(self):
        self.update(Web({"2026-10": mbox(raw(1))}))
        file = self.root / DEV / A.STATE_FILE
        for text in (file.read_text().replace(DEV, "dev@bar.apache.org"), "{", "[]"):
            file.write_text(text)
            self.assertFalse(self.update(Web({"2026-10": mbox(raw(1))})), text)
            self.assertEqual(file.read_text(), text)

    def run_main(self, *args, **settings):
        self.out = io.StringIO()
        with (
            mock.patch.object(A, "mail_settings", return_value=MailSettings(archive=self.root, **settings)),
            mock.patch.object(A, "cache_root", return_value=self.root.parent / "cache"),
            mock.patch.object(A, "Access") as self.access,
            mock.patch.object(A, "update", return_value=True) as update,
            contextlib.redirect_stderr(self.out),
        ):
            code = A.main(list(args))
        self.options = update.call_args and update.call_args.kwargs
        return code, [c.args[2] for c in update.call_args_list]

    def test_private_lists_are_never_asked_for(self):
        private = ("private@foo.apache.org", "members@apache.org", "security@foo.apache.org")
        self.assertEqual(self.run_main("Dev@foo.apache.org", *private), (1, [DEV]))
        self.assertNotRegex(self.out.getvalue(), "private@|members@|security@")
        self.assertEqual(self.run_main(DEV, private=frozenset([DEV])), (1, []))
        self.assertEqual(self.run_main(private[2], public=frozenset([private[2]])), (0, [private[2]]))

    def test_links_into_private_folders_or_the_cache(self):
        self.root.mkdir()
        (self.root / DEV).symlink_to(self.root / "private@foo.apache.org")
        self.assertEqual(self.run_main(DEV), (1, []))
        (self.root / "dev@bar.apache.org").symlink_to(self.root.parent / "cache/x")
        with self.assertRaises(SystemExit):
            self.run_main("dev@bar.apache.org")
        for closed in (A.TOP / "mail", self.root.parent / "cache/mail"):
            with self.assertRaises(SystemExit):
                self.run_main(DEV, "--archive", str(closed))

    def test_options_arrive(self):
        self.run_main(DEV)
        self.assertEqual(self.options, {"dry_run": False, "refresh": False})
        self.assertFalse(self.access.call_args.kwargs["respect_disallow"])
        self.run_main(DEV, "--dry-run", "--refresh", "--respect-disallow")
        self.assertEqual(self.options, {"dry_run": True, "refresh": True})
        self.assertTrue(self.access.call_args.kwargs["respect_disallow"])

    def test_without_a_name_all_archived_public_lists_are_updated(self):
        for name in (DEV, "private@foo.apache.org", "users@foo.apache.org"):
            (self.root / name).mkdir(parents=True)
            if not name.startswith("users"):
                (self.root / name / A.STATE_FILE).write_text("{}")
        self.assertEqual(self.run_main(), (0, [DEV]))
        self.assertNotIn("private@", self.out.getvalue())

    def test_what_stops_a_run(self):
        for args in ([], ["dev"], ["dev@example.org"], ["../dev@foo.apache.org"], [DEV, "--since", "2026"]):
            with self.assertRaises(SystemExit, msg=args):
                self.run_main(*args)

    def test_where_the_archive_may_be(self):
        closed = (Path("/packet"), Path("/cache"))
        self.assertEqual(A.archive_root(Path("/mail"), Path("/other"), closed), Path("/mail"))
        for chosen, configured in ((None, None), (Path("/packet/x/../mail"), None), (None, Path("/cache"))):
            with self.assertRaises(SystemExit):
                A.archive_root(chosen, configured, closed)


if __name__ == "__main__":
    unittest.main()
