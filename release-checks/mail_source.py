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
"""The mail service: how collectors read list mail, from PonyMail or from a folder on this computer.

PonyMail, at https://lists.apache.org/, is the default. A Director who keeps a list in a local
Maildir can have finished months, and single mails, read from there. See "mail" in
settings/README.md.

PRIVATE MAIL STAYS ON THIS COMPUTER. For a local folder, the first line that fits decides:

  1. in "private-folders" of the settings: private
  2. in "public-folders" of the settings: public
  3. it starts with private@: private
  4. it ends with @apache.org, so it is not on a project's subdomain: private
  5. it starts with dev@, user@, users@ or commits@: public
  6. anything else: private

A private folder is never opened here, so nothing from it can reach the cache, a page, or an AI
agent that reads them. PonyMail is asked without a login, and then shows public mail only.

PonyMail also says how many mails a month has. A month comes from a folder only if the folder has
exactly as many, because a gap would look like a quiet project. Nothing in a folder is changed.
Standard library only.

THIS FILE HAS COPIES, for the same reason as asf_access.py. Change access/mail_source.py, then run

    python3 access/copy_to_modules.py
"""

import email.errors
import email.header
import email.parser
import email.utils
import json
import re
import sys
from collections import namedtuple
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import quote, urlencode

ARCHIVE = "https://lists.apache.org/"
TOP = Path(__file__).resolve().parents[1]
PUBLIC_NAMES = ("dev@", "user@", "users@", "commits@")
STATE_FILE = ".quincy-state.json"  # written by mail-archive/, and by the quincy tool that it comes from
ARCHIVED = re.compile(r"\.Q[0-9a-f]{32}\.")  # in the name of each mail that they wrote
ADDRESS = re.compile(r"[a-z0-9][\w.+-]*@[a-z0-9-]+(?:\.[a-z0-9-]+)+")
FOLDER_NAME = re.compile(r"[^/\\<>:@]*[^/\\<>:@.\s]")
HEADER_BYTES = 65536  # read at first. Few mails have longer headers


# --- Settings, and which lists are private ---

NONE = frozenset()
MailSettings = namedtuple("MailSettings", "archive folders public private", defaults=(None, {}, NONE, NONE))


def mail_settings(top: Path = TOP) -> MailSettings:
    """ "mail" in settings/my-settings.json. Stops on any mistake there: going on could open a folder
    that the Director meant to be private."""
    file = top / "settings" / "my-settings.json"
    try:
        doc = json.loads(file.read_text(encoding="utf-8"))
        mail = doc.get("mail", {})
    except FileNotFoundError:
        return MailSettings()
    except (OSError, ValueError, AttributeError) as e:
        raise SystemExit(f"{file} cannot be read ({e}). Correct it first.") from e
    try:
        return read_settings(mail, top)
    except ValueError as e:
        raise SystemExit(f'"mail" in {file}: {e}') from e


def read_settings(mail, top: Path = TOP) -> MailSettings:
    """Check the value of "mail". Raises ValueError. A relative path starts from the packet's top folder."""
    if not isinstance(mail, dict):
        raise ValueError("must be a group in braces.")
    if unknown := mail.keys() - {"archive", "folders", "public-folders", "private-folders"}:
        raise ValueError(f"{', '.join(sorted(unknown))} is not a known setting.")
    archive, folders = mail.get("archive"), mail.get("folders", {})
    if archive is not None and not is_text(archive):
        raise ValueError("archive must be the path of a folder, in quotation marks.")
    if not isinstance(folders, dict) or not all(ADDRESS.fullmatch(plain(a)) and is_text(f) for a, f in folders.items()):
        raise ValueError("folders must give the path of a folder for each list address.")
    names = {}
    for key in ("public-folders", "private-folders"):
        value = mail.get(key, [])
        if not isinstance(value, list) or not all(map(is_text, value)):
            raise ValueError(f"{key} must be a list of names in square brackets.")
        names[key] = frozenset(map(plain, value))
        # One that could never fit would leave a folder open that is meant to be private.
        if wrong := [n for n in names[key] if not (ADDRESS.fullmatch(n) or FOLDER_NAME.fullmatch(n))]:
            raise ValueError(
                f"{wrong[0]!r} in {key} must be the address of a list, or the name of a folder, not a path."
            )
    return MailSettings(
        (top / Path(archive).expanduser()).resolve() if archive else None,
        {plain(a): top / Path(f).expanduser() for a, f in folders.items()},
        names["public-folders"],
        names["private-folders"],
    )


def is_text(x) -> bool:
    return isinstance(x, str) and bool(x.strip())


def plain(name: str) -> str:
    return name.strip().lower()


def is_private(address: str, settings: MailSettings) -> bool:
    """Whether a list, or a folder named after one, is private. See the rules at the top."""
    name = plain(address)
    if name in settings.private:
        return True
    if name in settings.public:
        return False
    return name.startswith("private@") or name.endswith("@apache.org") or not name.startswith(PUBLIC_NAMES)


def is_private_folder(folder: Path, settings: MailSettings) -> bool:
    """Whether the name of a folder, of one around it, or of one that it links to says that it is private.
    A name that is not an address says so only if it is in the settings."""
    for path in (p for part in (folder, folder / "cur", folder / "new") for p in followed(part)):
        for name in map(plain, path.parts):
            if name in settings.private or (name.startswith("private@") and name not in settings.public):
                return True
            # Folders around it can have an address that is not a list's, such as that of a cloud drive.
            if "@" in name and (name.endswith("apache.org") or name == plain(path.name)) and is_private(name, settings):
                return True
    return False


def followed(path: Path) -> list[Path]:
    """A path, each that it links to, and where it ends."""
    out = [path]
    while out[-1].is_symlink() and len(out) < 20:
        out.append(out[-1].parent / out[-1].readlink())
    return [*out, path.resolve()]


def local_folder(address: str, settings: MailSettings) -> Path | None:
    """The Maildir of a list, or None if there is none or it is private."""
    address = plain(address)
    folder = settings.folders.get(address) or (settings.archive and settings.archive / address)
    if not folder or is_private(address, settings) or is_private_folder(folder, settings):
        return None
    return folder if (folder / "cur").is_dir() else None


# --- Reading one mail (pure functions) ---


def readable(value: str) -> str:
    """Bytes that are not ASCII are most often UTF-8 that the sender did not declare."""
    return value.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def decode(value: str) -> str:
    """The text of a header, with its encoded words read and its lines joined."""
    # Lines first: Python drops the space at a line break next to an encoded word, and PonyMail does not.
    value = re.sub(r"[\r\n]+", "", readable(value))
    out = []
    try:
        parts = email.header.decode_header(value)
    except email.errors.HeaderParseError:
        parts = [(value, None)]
    for part, charset in parts:
        if isinstance(part, str):
            out.append(part)
            continue
        try:
            out.append(part.decode(charset or "raw-unicode-escape", "replace"))
        except LookupError, ValueError:
            out.append(part.decode("utf-8", "replace"))
    return " ".join("".join(out).split())


def shorten(sender: str) -> str:
    """A sender as PonyMail shows it: "Kim Lee <ki...@example.org>"."""
    out = []
    for name, address in email.utils.getaddresses([readable(sender)], strict=False)[:1]:
        name = decode(name)
        local, at, domain = address.rpartition("@")
        address = f"{local[:2]}...@{domain}" if at else address
        if re.search(r'[][\\()<>@,:;".]', name):
            name = '"' + re.sub(r'([\\"])', r"\\\1", name) + '"'
        out.append(f"{name} <{address}>" if name else address)
    return "".join(out)


def time_of(headers: dict[str, list[str]]) -> int | None:
    """When a mail was sent, in seconds, or None. PonyMail looks in the same places."""
    received = [m[1] for r in headers.get("received", []) if (m := re.match(r"from[^;]+;\s+(.+)", r))]
    for value in (*headers.get("date", [])[:1], *received):
        try:
            if parsed := email.utils.parsedate_tz(value):
                return int(email.utils.mktime_tz(parsed))
        except ValueError, OverflowError:
            continue
    return None


def list_id(name: str, domain: str) -> str:
    return f"{name}.{domain}".lower()


def belongs(headers: dict[str, list[str]], wanted: str) -> bool:
    """Whether every List-Id of a mail is ``wanted``. A mail without one did not come from a list."""
    ids = [re.sub(r"^.*<|>.*$", "", " ".join(i.split())).strip().lower() for i in headers.get("list-id", [])]
    return bool(ids) and all(i == wanted for i in ids)


def text_of(raw: bytes) -> str:
    """The first plain text part, as PonyMail has it. Empty if there is none, or only as an attachment."""
    for part in email.parser.BytesParser().parsebytes(raw).walk():
        if part.get_content_type() != "text/plain" or part.get_content_disposition() == "attachment":
            continue
        data = part.get_payload(decode=True)
        if not isinstance(data, bytes):
            continue
        for charset in (part.get_content_charset(), "utf-8"):
            try:
                return data.decode(charset or "utf-8")
            except LookupError, ValueError:
                continue
        return data.decode("utf-8", "replace")
    return ""


def read_headers(path: Path) -> dict[str, list[str]]:
    with path.open("rb") as file:
        data = file.read(HEADER_BYTES)
        if not (end := re.search(rb"\r?\n\r?\n", data)) and len(data) == HEADER_BYTES:
            data += file.read()
            end = re.search(rb"\r?\n\r?\n", data)
    out: dict[str, list[str]] = {}
    for key, value in email.parser.BytesHeaderParser().parsebytes(data[: end.end()] if end else data).raw_items():
        out.setdefault(key.lower(), []).append(str(value))
    return out


# --- A folder ---


class Folder:
    """The mail of one public list in a Maildir. Only reads."""

    def __init__(self, path: Path, address: str):
        name, _, domain = plain(address).partition("@")
        self.path, self.wanted = path, list_id(name, domain)
        self.mails = {}  # Message-ID -> its file, and what PonyMail's list of a month would say
        self.again = []  # the same for archived mails with an id that is there already. PonyMail counts them too
        ours = self._is_archive(address)
        for sub in ("cur", "new"):
            folder = path / sub
            for file in sorted(folder.iterdir()) if folder.is_dir() else []:
                if not file.name.startswith("."):
                    self._add(file, ours and bool(ARCHIVED.search(file.name)))

    def _is_archive(self, address: str) -> bool:
        """Whether mail-archive/ filled the folder from this list. Older mail there can have the list's former id."""
        try:
            return json.loads((self.path / STATE_FILE).read_text(encoding="utf-8"))["list"].lower() == plain(address)
        except OSError, ValueError, KeyError, TypeError, AttributeError:
            return False

    def _add(self, file: Path, archived: bool) -> None:
        """Note one mail. One without a usable id or time is left out, so its month will come from PonyMail."""
        try:
            self._note(file, read_headers(file), archived)
        except OSError, ValueError:  # a mail program has just renamed it, or a header makes no sense
            return

    def _note(self, file: Path, headers: dict[str, list[str]], archived: bool) -> None:
        found = re.search(r"<[^<>\s]+>", headers.get("message-id", [""])[0])
        when = time_of(headers)
        if not found or when is None or not (archived or belongs(headers, self.wanted)):
            return
        sender = headers.get("from", [""])[0]
        mail = {
            "from": shorten(sender),
            "subject": decode(headers.get("subject", [""])[0]),
            "epoch": when,
            "mid": f"{found[0]}?<{self.wanted}>",
        }
        json.dumps(mail, ensure_ascii=False).encode()  # ValueError for what the cache could not store
        entry = {"file": file, "from_raw": decode(sender), "mail": mail}
        if self.mails.setdefault(found[0], entry) is not entry and archived:
            self.again.append(entry)

    def month(self, ym: str) -> list[dict]:
        def of(epoch: int) -> str:
            try:
                return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m")
            except OSError, ValueError, OverflowError:
                return ""

        return [m["mail"] for m in (*self.mails.values(), *self.again) if of(m["mail"]["epoch"]) == ym]

    def full(self, message_id: str) -> dict | None:
        """The sender and text of one mail, or None if it is not here or has no plain text."""
        if not (m := self.mails.get(message_id)):
            return None
        text = text_of(m["file"].read_bytes())
        return {"from_raw": m["from_raw"], "body": text} if text.strip() else None


# --- The service ---


def thread_url(mid: str) -> str:
    """The page of a mail's thread. ``mid`` is PonyMail's own id, or "<Message-ID>?<id of the list>"."""
    message, mark, wanted = mid.rpartition("?<")
    return f"{ARCHIVE}thread/" + (f"{quote(message, safe='')}?{quote(mark[1:] + wanted)}" if mark else quote(mid))


class MailSource:
    """Mail of public lists. ``fetch`` gets a web address and returns the JSON there: Access(...).json."""

    def __init__(self, fetch, settings: MailSettings | None = None):
        self.fetch, self.settings = fetch, settings or MailSettings()
        self.open = {}  # folders of the last project, by list address
        self.months = self.singles = 0  # how many came from folders
        if closed := sum(not local_folder(a, self.settings) for a in self.settings.folders):
            # Without names, because an agent may have started this.
            print(f"{closed} of your mail folders not used: private, or no Maildir there", file=sys.stderr)

    def _emails(self, what: str, **query) -> tuple[list[dict], dict]:
        doc = self.fetch(f"{ARCHIVE}api/stats.lua?{urlencode(query)}")
        emails = doc.get("emails")
        if emails == {}:  # an empty Lua table
            emails = []
        if not isinstance(emails, list):
            raise ValueError(f"unexpected answer for {what}")
        if len(emails) < (doc.get("hits") or 0):
            raise ValueError(f"{what}: {len(emails)} of {doc['hits']} messages sent")
        return emails, doc

    def _folder(self, address: str) -> Folder | None:
        if address not in self.open:
            domain = address.partition("@")[2]  # a run for all projects must not hold them all
            self.open = {a: f for a, f in self.open.items() if a.partition("@")[2] == domain}
            path = local_folder(address, self.settings)
            self.open[address] = Folder(path, address) if path else None
        return self.open[address]

    def _local(self, address: str, read):
        """What ``read`` finds in the folder of a list. None if there is no folder, or it cannot be read."""
        try:
            folder = self._folder(address)
            return folder and read(folder)
        except OSError as e:
            print(f"  {address}: the local folder cannot be read ({e.strerror}), so PonyMail is asked", file=sys.stderr)
            self.open[address] = None
            return None

    def lists(self) -> dict:
        """{domain: {list: number of mails lately}}, for all public lists."""
        return self.fetch(f"{ARCHIVE}api/preferences.lua")["lists"]

    def month(self, name: str, domain: str, ym: str) -> tuple[list[dict], dict]:
        """(mails, {month: how many mails} for the whole life of the list), always from PonyMail."""
        emails, doc = self._emails(f"{name}@{domain} {ym}", list=name, domain=domain, d=ym)
        if "active_months" not in doc:
            raise ValueError(f"unexpected answer for {name}@{domain} {ym}")
        return emails, doc["active_months"] or {}

    def past_month(self, name: str, domain: str, ym: str, count: int) -> list[dict]:
        """The mails of a month that has ``count`` of them, from the local folder if all are there."""
        emails = self._local(f"{name}@{domain}", lambda folder: folder.month(ym))
        if emails and len(emails) == count:
            self.months += 1
            return emails
        return self.month(name, domain, ym)[0]

    def search(self, domain: str, first: date, last: date, word: str) -> list[dict]:
        """Mail on any list of a project with ``word`` in the subject, from PonyMail. Texts are cut short."""
        # The bar between the dates matters: with a space the server ignores them.
        query = {"list": "*", "domain": domain, "d": f"dfr={first}|dto={last}", "header_subject": word}
        return self._emails(f"{word} mail at {domain}", **query)[0]

    def full(self, mid: str, message_id: str, name: str, domain: str) -> dict:
        """A mail that search() found: "body" is its whole text, and "from_raw" the sender in full."""
        if doc := self._local(f"{name}@{domain}", lambda folder: folder.full(message_id.strip())):
            self.singles += 1
            return doc
        return self.fetch(f"{ARCHIVE}api/email.lua?id={quote(mid)}")

    def used(self) -> str | None:
        """How much came from local folders, for the end of a run."""
        if not (self.months or self.singles):
            return None
        return f"from local folders: {self.months} months of lists, and {self.singles} single mails"
