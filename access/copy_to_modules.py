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
"""Give each module its own copy of the shared files. See the note at the top of each of them."""

import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
COLLECTORS = (
    "report-history",
    "list-activity",
    "code-reviews",
    "roster-changes",
    "release-checks",
    "release-channels",
    "site-links",
)
MODULES = (*COLLECTORS, "packet", "mail-archive")  # packet/serve.py also reads apache.org, and the cache
COPIES = {
    "asf_access.py": MODULES,
    "cache_folder.py": MODULES,
    "due_projects.py": (*COLLECTORS, "packet"),
    "mail_source.py": ("list-activity", "release-checks", "mail-archive"),
}

if __name__ == "__main__":
    for file, modules in COPIES.items():
        for module in modules:
            shutil.copyfile(HERE / file, HERE.parent / module / file)
            print(f"{module}/{file}")
