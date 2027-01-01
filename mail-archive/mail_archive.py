#!/usr/bin/env -S uv run --script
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
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Mail archive: keep a copy of public mailing lists on this computer, in Maildir format.

Optional. Nothing in the packet needs it. Name the lists once; a later run without a name
brings every list that is already there up to date:

    python3 mail-archive/mail_archive.py dev@fineract.apache.org
    python3 mail-archive/mail_archive.py

Reads https://lists.apache.org/ and writes, in the folder that "archive" under "mail" in
settings/my-settings.json names,

    <list>@<domain>/cur/                 one file for each mail, as the archive has it
    <list>@<domain>/.quincy-state.json   which months are done, and how many mails they had

Made from quincy (https://github.com/ShaneCurcuru/gomi/tree/main/quincy), and uses the same
layout, so either can update a folder. This one reads public lists only, and has no login.

The mails have full addresses. So the folder must be outside the packet and its cache, and only
its owner can read what is written. Standard library only. See README.md.
"""

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import socket
import sys
from datetime import UTC, datetime
from email.parser import BytesHeaderParser
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlencode

from asf_access import Access, add_robots_option
from cache_folder import TOP, cache_root
from mail_source import ARCHIVE, STATE_FILE, is_private, is_private_folder, mail_settings, plain

try:
    import fcntl
except ImportError:  # Windows, which cannot store the names of Maildir files either
    fcntl = None

USER_AGENT = "asf-mail-archive/0.1"
LOCK_FILE = ".quincy.lock"
STATE_VERSION = 1
DOWNLOADS = 2  # tries for a month that arrives cut off
ADDRESS = re.compile(r"[a-z0-9][\w.+-]*@(?:[a-z0-9-]+\.)*apache\.org")
MONTH = re.compile(r"\d{4}-(?:0[1-9]|1[0-2])")


# --- One month of mail, as PonyMail sends it (pure functions) ---


def split_mbox(data: bytes) -> list[bytes]:
    """The mails in an mbox file of the "mboxrd" kind. Each starts with a line "From ...", ends with
    an extra blank line, and has one more ">" before any line of its own that looks like the first.
    Raises ValueError if the file is cut off."""
    if not data.strip():
        return []
    mails, lines = [], None
    for line in io.BytesIO(data):
        if line.startswith(b"From "):
            if lines is not None:
                mails.append(join(lines))
            lines = []
        elif lines is not None:
            lines.append(line[1:] if re.match(rb">+From ", line) else line)
        elif line.strip():
            raise ValueError("the answer is not a file of mails")
    if lines is None or not lines or lines[-1].strip(b"\r\n"):
        raise ValueError("the answer was cut off")
    return [*mails, join(lines)]


def join(lines: list[bytes]) -> bytes:
    """One mail, without the blank line that only separates it from the next."""
    if lines and not lines[-1].strip(b"\r\n"):
        lines = lines[:-1]
    return b"".join(lines).replace(b"\r\n", b"\n")


def mark(raw: bytes) -> str:
    """The same for the same mail, so that it is stored once."""
    return hashlib.sha256(raw).hexdigest()[:32]


def sent(raw: bytes) -> float | None:
    """The time in the Date header, if it has a usable one."""
    try:
        when = parsedate_to_datetime(str(BytesHeaderParser().parsebytes(raw)["Date"])).timestamp()
    except TypeError, ValueError, IndexError, OverflowError:
        return None
    return when if 0 < when < 32503680000 else None  # 1970 to 3000


def months_to_read(counts: dict[str, int], done: dict[str, dict], since: str, until: str) -> list[str]:
    """Months that are new, or that had another number of mails last time."""
    return [m for m, n in sorted(counts.items()) if n and since <= m <= until and done.get(m, {}).get("expected") != n]


# --- The folder of one list ---


class Maildir:
    """Use it in a "with" block: it stops a second run from writing to the same folder."""

    def __init__(self, root: Path, address: str):
        self.address, self.path = address, root / address
        self.host = re.sub(r"[^A-Za-z0-9-]", "_", socket.gethostname().split(".")[0]) or "localhost"
        self.months: dict[str, dict] = {}

    def __enter__(self):
        for folder in (self.path, *(self.path / sub for sub in ("cur", "new", "tmp"))):
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock = (self.path / LOCK_FILE).open("ab")
        try:
            if fcntl:
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.months = read_state(self.path, self.address)
        except BlockingIOError as e:
            self.lock.close()
            raise ValueError("another run is writing to this folder") from e
        except ValueError:
            self.lock.close()
            raise
        names = [f.name for sub in ("cur", "new") for f in (self.path / sub).iterdir()]
        self.known = {m[1] for name in names if (m := re.search(r"\.Q([0-9a-f]{32})\.", name))}
        return self

    def __exit__(self, *_):
        self.lock.close()  # also unlocks it

    def add(self, raw: bytes) -> bool:
        """Store one mail, marked as read. False if it was there already."""
        digest = mark(raw)
        if digest in self.known:
            return False
        when = sent(raw)
        name = f"{int(when or 0)}.Q{digest}.{self.host}"
        write(self.path / "tmp" / name, self.path / "cur" / f"{name}:2,S", raw, when)
        self.known.add(digest)
        return True

    def finish(self, month: str, expected: int, stored: int) -> None:
        """Note that a month was read, so that a stopped run goes on from there."""
        self.months[month] = {"expected": expected, "stored": stored, "complete": stored >= expected}
        doc = {
            "version": STATE_VERSION,
            "list": self.address,
            "format": "maildir",
            "months": dict(sorted(self.months.items())),
        }
        write(self.path / "tmp" / STATE_FILE, self.path / STATE_FILE, (json.dumps(doc, indent=2) + "\n").encode())


def read_state(folder: Path, address: str) -> dict[str, dict]:
    file = folder / STATE_FILE
    try:
        doc = json.loads(file.read_text(encoding="utf-8"))
        if (doc["version"], doc["list"], doc["format"]) != (STATE_VERSION, address, "maildir"):
            raise ValueError("it is for another list or format")
        return {m: {k: v[k] for k in ("expected", "stored", "complete")} for m, v in doc["months"].items()}
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"{file} cannot be used ({e}). Move it away to read all months again") from e


def write(draft: Path, target: Path, data: bytes, when: float | None = None) -> None:
    """Write a file that only its owner can read. It appears under its name once it is whole."""
    try:
        with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        if when is not None:
            os.utime(draft, (when, when))
        os.replace(draft, target)
    except BaseException:
        with contextlib.suppress(OSError):
            draft.unlink()
        raise


# --- Network ---


def month_counts(access: Access, address: str, today: str) -> dict[str, int]:
    """{month: how many mails}, for the whole life of a list."""
    name, _, domain = address.partition("@")
    query = {"list": name, "domain": domain, "d": today[:7], "quick": "1"}
    doc = access.json(f"{ARCHIVE}api/stats.lua?{urlencode(query)}")
    counts = doc.get("active_months")
    if doc.get("private"):
        raise ValueError("the archive says that this list is private")
    if not counts:  # an empty Lua table, or no list
        raise ValueError("the archive has no public mail for it")
    return {m: int(n) for m, n in counts.items() if MONTH.fullmatch(m)}


def read_month(access: Access, address: str, month: str) -> list[bytes]:
    for left in range(DOWNLOADS - 1, -1, -1):
        try:
            answer = access.open(f"{ARCHIVE}api/mbox.lua?{urlencode({'list': address, 'date': month})}")
            if mails := split_mbox(answer.body):
                return mails
            raise ValueError("the answer has no mail")
        except ValueError:
            if not left:
                raise
    raise AssertionError("the last try returns or raises")


# --- A run ---


def update(access: Access, root: Path, address: str, since: str, until: str, today: str, dry_run=False) -> bool:
    """Bring one list up to date. Prints counts only, never text or a sender. False if it is not finished."""
    try:
        counts = month_counts(access, address, today)
        if dry_run:
            todo = months_to_read(counts, read_state(root / address, address), since, until)
            print(f"{address}: {len(todo)} months to read, with {sum(counts[m] for m in todo)} mails")
            return True
        with Maildir(root, address) as folder:
            todo, new, short = months_to_read(counts, folder.months, since, until), 0, []
            for n, month in enumerate(todo, 1):
                mails = read_month(access, address, month)
                added = sum(map(folder.add, mails))
                stored = len(set(map(mark, mails)))
                folder.finish(month, counts[month], stored)
                new += added
                if stored < counts[month]:
                    short.append(month)
                print(f"{n}/{len(todo)} {address} {month}: {stored} of {counts[month]} mails, {added} new", flush=True)
    except (OSError, ValueError) as e:
        print(f"{address}: {e}. Run this again later to go on.", file=sys.stderr)
        return False
    print(f"{address}: {len(todo)} months read, {new} new mails")
    if short:
        print(f"{address}: the archive sent fewer mails than it counts for {', '.join(short)}")
    return True


def archive_root(chosen: Path | None, configured: Path | None, closed: tuple[Path, ...]) -> Path:
    """Where the lists go. Stops if that is not set, or is in a folder that gets shared or served."""
    root = chosen.expanduser().resolve() if chosen else configured
    if not root:
        raise SystemExit(
            'Say where the mail goes: set "archive" under "mail" in settings/my-settings.json, '
            "or add --archive FOLDER. See settings/README.md."
        )
    if any(root.is_relative_to(c) for c in closed):
        raise SystemExit("The mail archive must be outside the packet and its cache: mail has people's addresses.")
    return root


def archived(root: Path) -> list[str]:
    """The lists that are already in the archive."""
    return sorted(f.parent.name for f in root.glob(f"*/{STATE_FILE}")) if root.is_dir() else []


def month(value: str) -> str:
    if not MONTH.fullmatch(value):
        raise argparse.ArgumentTypeError(f"{value!r} is not a month such as 2026-01")
    return value


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    ap.add_argument("list", nargs="*", help="address of a public list. Without one: all lists already in the archive")
    ap.add_argument("--since", type=month, default="0000-01", metavar="YYYY-MM", help="leave out earlier months")
    ap.add_argument("--until", type=month, default="9999-12", metavar="YYYY-MM", help="leave out later months")
    ap.add_argument("--dry-run", action="store_true", help="say how much there is to read, and write nothing")
    ap.add_argument("--archive", type=Path, metavar="FOLDER", help='instead of "archive" in the settings')
    add_robots_option(ap)
    args = ap.parse_args(argv)
    settings = mail_settings()
    root = archive_root(args.archive, settings.archive, (TOP, cache_root()))
    named = list(dict.fromkeys(map(plain, args.list)))
    if wrong := [a for a in named if not ADDRESS.fullmatch(a)]:
        raise SystemExit(f"Not the address of an ASF list: {', '.join(wrong)}")
    lists = named or archived(root)
    allowed = [a for a in lists if not is_private(a, settings) and not is_private_folder(root / a, settings)]
    if left := len(lists) - len(allowed):
        # Names of private lists are not printed, because an agent may have started this.
        print(f"{left} left out as private. See the rules in mail-archive/README.md.", file=sys.stderr)
    if not lists:
        raise SystemExit("The archive has no list yet. Name one, such as dev@fineract.apache.org.")
    access = Access(USER_AGENT, timeout=180, respect_disallow=args.respect_disallow)
    today = datetime.now(UTC).date().isoformat()
    done = [update(access, root, a, args.since, args.until, today, args.dry_run) for a in allowed]
    return 0 if all(done) and not (named and left) else 1


if __name__ == "__main__":
    raise SystemExit(main())
