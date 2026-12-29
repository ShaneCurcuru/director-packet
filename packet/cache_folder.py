# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.
"""Where collected data is kept: one cache folder, with a folder in it for each module.

The first of these that is set counts:

  1. --cache-dir on the command line. A relative path starts from the current folder
  2. "cacheDir" in settings/my-settings.json. A relative path starts from the packet's top folder
  3. cache/ in the packet's top folder

Nothing in the cache belongs in a repository: it holds names of people who wrote to
lists or reviewed code. So each module's folder gets a .gitignore that leaves out
everything in it, wherever the cache is. Standard library only.

THIS FILE HAS COPIES, for the same reason as asf_access.py. Change
access/cache_folder.py, then run

    python3 access/copy_to_modules.py
"""

import json
import sys
from pathlib import Path

TOP = Path(__file__).resolve().parents[1]


def add_cache_option(parser) -> None:
    parser.add_argument(
        "--cache-dir",
        type=Path,
        metavar="FOLDER",
        help="where all modules keep collected data (default: cacheDir in settings/my-settings.json, or cache/)",
    )


def cache_root(chosen: Path | None = None, top: Path = TOP) -> Path:
    """The cache folder. ``chosen`` is what --cache-dir gave. Stops if the settings cannot be read:
    going on would put the data somewhere the Director did not ask for."""
    if chosen:
        return Path(chosen).expanduser().resolve()
    file = top / "settings" / "my-settings.json"
    try:
        doc = json.loads(file.read_text(encoding="utf-8"))
        folder = doc.get("cacheDir", "cache")
    except FileNotFoundError:
        folder = "cache"
    except (OSError, ValueError, AttributeError) as e:
        raise SystemExit(f"{file} cannot be read ({e}). Correct it, or use --cache-dir.") from e
    if not isinstance(folder, str) or not folder.strip():
        raise SystemExit(f'"cacheDir" in {file} must be the path of a folder, in quotation marks.')
    return (top / Path(folder).expanduser()).resolve()


def cache_folder(module: str, chosen: Path | None = None, top: Path = TOP) -> Path:
    """The folder of one module in the cache. Made when it is not there yet."""
    folder = cache_root(chosen, top) / module
    if not folder.exists():
        print(f"starting a new cache in {folder}", file=sys.stderr)
        folder.mkdir(parents=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    return folder
