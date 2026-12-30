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
"""Site links: does each project's homepage have the links ASF policy asks for?

Self-contained: standard library only, and imports nothing from the other
modules. Reads Whimsy's daily public scan of project homepages, and writes

    cache/site-links/<project>.json      one file per project
    cache/site-links/_cache/scan.json    this module's copy of the scan
    cache/site-links/_cache/pages.json   the links on homepages it read itself

Whimsy matches links mostly by their text, so it can miss one that has unusual
text. When the scan lacks a link, or has it pointing somewhere unexpected, this
module reads that one homepage and looks for the address instead. A link counts
as "not_found" only when both came up empty.

Some homepages are built by a script. Give --browser the path of Chrome or
Chromium to read those too. Without it their links are "unknown". The
browser gets each file through this module, with the same waits as everything else.

The links and the policy behind them are in links.toml. See README.md for the
file format.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import tomllib
from collections import namedtuple
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from functools import cache as once
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit

from asf_access import Access, add_robots_option
from cache_folder import add_cache_option, cache_folder
from due_projects import add_due_option, due_projects

SCAN = "https://whimsy.apache.org/public/site-scan.json"
SCAN_PAGE = "https://whimsy.apache.org/site/project/"
COMMITTEES = "https://projects.apache.org/metrics/data/_cache/committees.json"
POLICY = "https://www.apache.org/foundation/marks/pmcs#navigation"
SCHEMA = 1  # format of the files other modules read
STALE_DAYS = 7  # the scan runs daily, so an older one has stopped
PAGE_DAYS = 7  # read a homepage again after this long
BROWSER_SECONDS = 600  # for one page: its scripts arrive one by one, with the wait between them
NO_LINKS_IN = {
    "css",
    "png",
    "jpg",
    "jpeg",
    "gif",
    "svg",
    "webp",
    "avif",
    "ico",
    "woff",
    "woff2",
    "ttf",
    "otf",
    "eot",
    "mp4",
    "webm",
    "map",
}
FEW_LINKS = 10  # a page with fewer links than this is probably built by a script
USER_AGENT = "asf-site-links/0.1"

Page = namedtuple("Page", "url text headers")


# --- The policy ---


@once
def policy() -> list[dict]:
    return tomllib.loads(Path(__file__).with_name("links.toml").read_text(encoding="utf-8"))["link"]


def policy_link(link_id: str) -> dict:
    return next(x for x in policy() if x["id"] == link_id)


def goes_to_expected(link: dict, href: str, home: str) -> bool:
    """Whether an address is one the policy names. ``home`` is the project's homepage."""
    hosts = {
        "{www}": r"(?:www\.)?apache\.org",
        "{asf}": r"(?:[\w-]+\.)*apache\.org",
        "{home}": re.escape(urlsplit(home).netloc),
    }
    for target in link["targets"]:
        for word, pattern in hosts.items():
            target = target.replace(word, pattern)
        if re.fullmatch(rf"https?://{target}(?:[?#].*)?", href, re.I):
            return True
    return False


# --- Reading a homepage ---


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.href, self.words = [], None, []

    def close_link(self):
        if self.href is not None:
            self.links.append((" ".join("".join(self.words).split())[:80], self.href))
        self.href, self.words = None, []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self.close_link()
            self.href = attrs.get("href")
        elif tag == "img" and self.href is not None:
            self.words.append(f" {attrs.get('title') or attrs.get('alt') or ''} ")

    def handle_endtag(self, tag):
        if tag == "a":
            self.close_link()

    def handle_data(self, data):
        self.words.append(data)


def read_links(html: str, url: str) -> list[list[str]]:
    """[text, full address] of every web link on a page."""
    parser = _Links()
    parser.feed(html)
    parser.close()
    parser.close_link()
    out = []
    for text, href in parser.links:
        try:
            full = urljoin(url, href.strip())
        except ValueError:
            continue
        if full.startswith(("http://", "https://")):
            out.append([text, full])
    return out


# --- Deciding ---


def from_scan(link: dict, site: dict) -> dict | None:
    """What Whimsy recorded for a link, or None when it recorded nothing."""
    value = site[link["id"]]
    if value is None:
        return None
    if link["id"] == "foundation":  # holds the text or logo of a link already matched by address
        return {"state": "found", "href": link["expected"], "seen_by": "scan"}
    good = goes_to_expected(link, value, site["uri"])
    return {"state": "found" if good else "other", "href": value, "seen_by": "scan"}


def from_page(link: dict, page: dict) -> dict | None:
    for _, href in page["links"]:
        if goes_to_expected(link, href, page["url"]):
            return {"state": "found", "href": href, "seen_by": "homepage"}
    for text, href in page["links"]:
        if any(re.fullmatch(n, text, re.I) for n in link["names"]):
            return {"state": "other", "href": href, "seen_by": "homepage"}
    return None


def needs_look(site: dict) -> bool:
    return any((from_scan(x, site) or {}).get("state") != "found" for x in policy())


def judge(site: dict, page: dict | None) -> list[dict]:
    """One row per link: found, other, not_found or unknown."""
    rows = []
    for link in policy():
        hit = from_scan(link, site)
        if page and (not hit or hit["state"] == "other"):
            better = from_page(link, page)
            hit = better if better and (not hit or better["state"] == "found") else hit
        if not hit:
            readable = page and (page.get("rendered") or len(page["links"]) >= FEW_LINKS)
            hit = {"state": "not_found" if readable else "unknown", "href": None, "seen_by": None}
        rows.append(
            {
                "id": link["id"],
                "label": link["label"],
                "required": link["required"],
                **hit,
                "expected": link["expected"],
                "policy": link.get("policy", POLICY),
            }
        )
    return rows


# --- Files ---


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None


# --- Network ---


def fetcher(access: Access):
    """fetch(url, etag) -> the page, or None when it has not changed since ``etag``."""

    def fetch(url: str, etag: str | None = None) -> Page | None:
        try:
            r = access.open(url, {"If-None-Match": etag} if etag else {})
        except HTTPError as e:
            if e.code == 304:
                return None
            raise
        return Page(r.url, r.body.decode("utf-8", "replace"), r.headers)

    return fetch


def relay(site: str, access: Access):
    """A web server on this computer that passes requests on to one website, through ``access``.
    So a browser that uses it reads robots.txt first and waits between requests, as we do.
    Style sheets, pictures and fonts have no links in them, so the site is not asked for them."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            kind = urlsplit(self.path).path.rsplit(".", 1)[-1].lower()
            if kind in NO_LINKS_IN:
                return self.reply(200 if kind == "css" else 404, "text/css", b"")
            try:
                if not self.path.startswith("/"):
                    raise OSError("not a path")
                with turn:  # Access takes one request at a time
                    r = access.open(site + self.path)
                self.reply(
                    200, r.headers.get("content-type", "text/html"), r.body.replace(site.encode(), here.encode())
                )
            except HTTPError as e:
                self.reply(e.code, "text/plain", b"")
            except OSError as e:  # NotAllowedError too
                self.reply(502, "text/plain", str(e).encode())

        def reply(self, code, kind, body):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    turn = threading.Lock()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    here = f"http://127.0.0.1:{server.server_port}"
    return server, here


def browser(path: str, access: Access):
    """A function that opens a page in Chrome, runs its scripts and returns the result.
    Each page gets an empty profile, which is deleted afterwards.

    Chrome reads no robots.txt and does not wait, so it cannot reach the site, or any other
    apache.org host, by itself. It gets everything through relay()."""

    def render(url: str) -> Page:
        parts = urlsplit(url)
        site = f"{parts.scheme}://{parts.netloc}"
        server, here = relay(site, access)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        rules = ", ".join(f"MAP {h} ~NOTFOUND" for h in ("*.apache.org", "apache.org", parts.hostname))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            try:
                done = subprocess.run(
                    [
                        path,
                        "--headless",
                        "--disable-gpu",
                        f"--user-data-dir={profile}",
                        f"--host-resolver-rules={rules}",
                        f"--user-agent=Mozilla/5.0 (compatible; {USER_AGENT})",
                        "--virtual-time-budget=10000",
                        "--dump-dom",
                        here + url[len(site) :],
                    ],
                    capture_output=True,
                    timeout=BROWSER_SECONDS,
                    check=True,
                )
            except subprocess.SubprocessError as e:
                raise OSError(f"the browser failed: {type(e).__name__}") from e
            finally:
                server.shutdown()
                server.server_close()
        html = done.stdout.decode("utf-8", "replace").replace(here, site)
        if "<a" not in html.lower():
            raise OSError("the browser showed no links")
        return Page(url, html, {})

    return render


def load_scan(data_dir: Path, fetch) -> tuple[dict, str | None]:
    """(cached scan, why it could not be refreshed). Raises when there is none at all."""
    path = data_dir / "_cache" / "scan.json"
    old = read_json(path)
    try:
        got = fetch(SCAN, old and old["etag"])
        if got is None:  # only possible when there is an old copy to compare with
            return old or {}, None
        fields = ["uri", "errors", *(x["id"] for x in policy())]
        sites = json.loads(got.text)
        for name, entry in sites.items():
            if absent := [f for f in fields if f not in entry]:
                raise ValueError(f"the scan of {name} has no field {', '.join(absent)}")
        new = {
            "etag": got.headers.get("etag"),
            "date": parsedate_to_datetime(got.headers["last-modified"]).date().isoformat(),
            "sites": {k: {f: v[f] for f in fields} for k, v in sites.items()},
        }
    except (OSError, ValueError, KeyError) as e:
        if not old:
            raise
        return old, f"The newest scan could not be downloaded ({e})."
    write_json(path, new)
    return new, None


def look(site: dict, pages: dict, pid: str, fetch, render, today: date) -> tuple[dict | None, str | None]:
    """(links on the homepage, why they are missing or old)."""
    old = pages.get(pid)
    if (
        old
        and old["asked"] == site["uri"]
        and (old["rendered"] or not render)
        and (today - date.fromisoformat(old["read"])).days < PAGE_DAYS
    ):
        return old, None
    try:
        got = fetch(site["uri"])  # fails on an error page, which a browser would just show
        if render:
            got = render(got.url)
    except (OSError, ValueError) as e:
        return None, f"The homepage could not be read ({e})."
    pages[pid] = {
        "asked": site["uri"],
        "url": got.url,
        "read": today.isoformat(),
        "rendered": bool(render),
        "links": read_links(got.text, got.url),
    }
    return pages[pid], None


# --- Output ---


def build(pid: str, name: str, scan: dict, problem: str | None, pages: dict, fetch, render, today: date) -> dict:
    doc = {
        "schema": SCHEMA,
        "module": "site-links",
        "project": pid,
        "name": name,
        "status": "ok",
        "detail": None,
        "checked": scan["date"],
        "covers": {"from": scan["date"], "to": scan["date"]},
        "source": SCAN_PAGE + pid,
        "policy": POLICY,
    }
    site = scan["sites"].get(pid)
    if not site:
        return {**doc, "status": "missing", "detail": "this project is not in the scan"}
    doc["site"] = site["uri"]
    if site["errors"]:
        why = f"Whimsy could not read the site: {'; '.join(site['errors'])}"
        return {**doc, "status": "missing", "detail": why, "failed": True}
    page, trouble = look(site, pages, pid, fetch, render, today) if needs_look(site) else (None, None)
    links = judge(site, page)
    notes = [n for n in (problem, trouble) if n]
    if (today - date.fromisoformat(scan["date"])).days > STALE_DAYS:
        notes.append(f"The scan has not been updated since {scan['date']}.")
    if page and any(x["state"] == "unknown" and x["required"] for x in links):
        notes.append("This homepage has very few links until a browser runs its scripts, so some could not be checked.")
    return {
        **doc,
        "status": "degraded" if notes else "ok",
        "detail": " ".join(notes) or None,
        "homepage_read": page and page["read"],
        "links": links,
    }


def update(names: dict, data_dir: Path, fetch, today: date, render=None) -> dict:
    """Refresh the scan and write a file for each project in ``names``, {id: name}."""
    scan, problem = load_scan(data_dir, fetch)
    pages_path = data_dir / "_cache" / "pages.json"
    pages = read_json(pages_path) or {}
    docs = {}
    try:
        for pid, name in names.items():
            docs[pid] = build(pid, name, scan, problem, pages, fetch, render, today)
            write_json(data_dir / f"{pid}.json", docs[pid])
    finally:  # also when the run is stopped
        write_json(pages_path, pages)
    return docs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    choice = ap.add_mutually_exclusive_group()
    choice.add_argument("--project", action="append", help="only this committee id (repeatable)")
    add_due_option(choice)
    ap.add_argument("--browser", metavar="PATH", help="Chrome or Chromium, to read homepages that a script builds")
    add_cache_option(ap)
    add_robots_option(ap)
    args = ap.parse_args(argv)
    data_dir = cache_folder("site-links", args.cache_dir)
    access = Access(
        USER_AGENT, respect_disallow=args.respect_disallow
    )  # reads robots.txt first, and waits between requests
    fetch = fetcher(access)
    names = {
        c["id"]: c.get("name", c["id"]) for c in json.loads(access.open(COMMITTEES).body.decode("utf-8", "replace"))
    }
    chosen = due_projects(access.json, names) if args.due else args.project or list(names)
    unknown = [p for p in chosen if p not in names]
    if unknown:
        print(f"not in the committee list: {', '.join(unknown)}", file=sys.stderr)
    wanted = {i: n for i, n in sorted(names.items()) if i in chosen}
    docs = update(
        wanted, data_dir, fetch, datetime.now(UTC).date(), browser(args.browser, access) if args.browser else None
    )
    for status in ("ok", "degraded", "missing"):
        print(f"{status}: {sum(d['status'] == status for d in docs.values())}")
    for link in policy():
        rows = [x for d in docs.values() for x in d.get("links", []) if x["id"] == link["id"]]
        print(
            f"{link['id']}: "
            + ", ".join(f"{s} {sum(x['state'] == s for x in rows)}" for s in ("found", "other", "not_found", "unknown"))
        )
    return 1 if unknown else 0


if __name__ == "__main__":
    raise SystemExit(main())
