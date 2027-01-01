<!--
Copyright 2026 Shane Curcuru

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
-->

# Mail archive

Keeps a copy of the public mailing lists that you name on your own computer, in Maildir format. Optional:
nothing in the packet needs it. With a copy, collectors send fewer requests, and your mail program can open and
search the lists.

## Run it

1. Choose a folder outside the packet, and put it in `settings/my-settings.json`:

       { "mail": { "archive": "~/mail/asf" } }

2. Name the lists once. This reads the whole life of a list. `--since 2025-01` leaves out what is older.

       python3 mail-archive/mail_archive.py dev@fineract.apache.org

3. Later, bring all lists in the folder up to date:

       python3 mail-archive/mail_archive.py

`--dry-run` says how much there is to read, and writes nothing. Each month of a list is one request. The first
run for dev@fineract.apache.org took 36 minutes, for 134 months with 17,900 mails. You can stop a run at any time: the next one
goes on from there. It runs on macOS and Linux. Windows does not allow the names of Maildir files.

## Public or private

Anything from a private list stays on your computer. This tool reads public lists only, and the collectors
never open a private folder. For a list, or a folder named after one, the first line that fits decides:

1. It is in `private-folders` in your settings: private.
2. It is in `public-folders` in your settings: public, even if it starts with `private@`.
3. It starts with `private@`: private.
4. It ends with `@apache.org`, so it is not on a project's subdomain: private.
5. It starts with `dev@`, `user@`, `users@` or `commits@`: public.
6. Anything else, such as `issues@` or `security@`: private.

So to archive `general@incubator.apache.org`, add it to `public-folders` first. See
[settings/README.md](../settings/README.md#mailing-lists-on-your-computer).

The rules are for folders on your computer. What lists.apache.org shows without a login is public already.

## What it writes

    <archive>/<list>@<domain>/cur/                 one file for each mail, as the archive has it
    <archive>/<list>@<domain>/.quincy-state.json   which months are done, and how many mails they had

- Only you can read what it writes. The mails have full addresses, so it refuses a folder in the packet or its cache.
- This month and the last are always read again. An older month is read again if the archive counts another number
  of mails for it, or with `--refresh`. Each mail is stored once.
- If a mail is removed from the archive, your copy stays. Collectors notice by the count, and then read that
  month from the archive. They cannot notice if as many mails were added to the same month.
- If the archive sends fewer mails than it counts, each run says for which months.

## Where it comes from

The code is adapted from [quincy](https://github.com/ShaneCurcuru/gomi/tree/main/quincy) by the same author, and uses the
same layout, so either can update a folder. What differs: requests go through `asf_access.py`, with its waits. There is no
login, no mbox output and no extra package.

Tests: `python3 -m unittest discover mail-archive/tests`
