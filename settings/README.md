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

# Your settings

Your own limits, where collected data is kept, and your local mail folders go in `my-settings.json`.

## Limits

The checks use limits, such as "the same chair for five years or more". To ask
about the chair only after eight years:

1. Copy `example-settings.json` to `my-settings.json`, in this folder.
2. Change the number, or add others:

       {
         "limits": {
           "yearsSameChair": 8,
           "yearsWithoutPmc": 4
         }
       }

3. Reload the page. Nothing needs to be restarted or collected again.

The "Scanning questions" page lists every limit: its name, what it means, its default, the
values it can take, and the value in use.

## Where collected data is kept

It goes in `cache/` in the packet's top folder, unless you name another folder:

    {
      "cacheDir": "~/asf-cache",
      "limits": { "yearsSameChair": 8 }
    }

- `~` is your home folder. A path such as `../asf-cache` starts from the packet's top folder.
- Collectors and `packet/serve.py` read this when they start. `--cache-dir` on the command line wins.
- Nothing is moved for you. Move the old folder, or the collectors start from nothing.
- If the file cannot be read, they stop and say so, and do not write data somewhere else.

## Mailing lists on your computer

If you keep public lists in Maildir folders, collectors can read finished months and single mails there:

    {
      "mail": {
        "archive": "~/mail/asf",
        "folders": { "dev@httpd.apache.org": "~/mail/httpd-dev" },
        "public-folders": ["general@incubator.apache.org"],
        "private-folders": ["dev@example.apache.org"]
      }
    }

- `archive` is a folder with a Maildir for each list in it, named after the list's address.
  [`mail-archive/`](../mail-archive/README.md) can fill it. Keep it outside the packet and its cache.
- `folders` is for a list that you keep somewhere else.
- `public-folders` and `private-folders` take addresses of lists, or names of folders, but not paths. They overrule the packet's own rules on which lists are
  private. A list in both is private. The packet does not open a private folder. The rules are in
  [mail-archive/README.md](../mail-archive/README.md#public-or-private).
- All four are optional. Collectors stop if something here is not right, rather than guess what is private.

## Good to know

- `my-settings.json` is yours, and is not part of the packet. Copying a new version over this
  folder leaves it alone. If you replace the whole folder instead, copy the file across.
- List only what you want to change. The rest follows the packet's defaults, also when a
  later version changes them.
- If a name or a number cannot be used, the default applies and the pages say so.
- Two numbers cannot be set, because they come from ASF policy: three active PMC members,
  and the date from which an MD5 or SHA-1 checksum alone is not enough.

## For developers

`settings.js` checks the limits; `access/cache_folder.py` reads `cacheDir`, and
`access/mail_source.py` reads `mail`. `settings.js` knows nothing about the questions: it is given the list of
limits. To add a limit, see [questions/README.md](../questions/README.md). A new kind of
setting gets its own key next to `limits`.

Tests: `node --test settings/*.test.js`
