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
"""Give each module its own copy of the shared files. See the note at the top of each of them."""

import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ("asf_access.py", "cache_folder.py")
COLLECTORS = ("report-history", "list-activity", "code-reviews", "roster-changes", "release-checks", "site-links")
MODULES = (*COLLECTORS, "packet")     # packet/serve.py also reads apache.org, and the cache

if __name__ == "__main__":
    for module in MODULES:
        for file in FILES:
            shutil.copyfile(HERE / file, HERE.parent / module / file)
            print(f"{module}/{file}")
