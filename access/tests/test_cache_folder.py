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
"""Tests for cache_folder.py."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cache_folder as C


class Folder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name).resolve() / "packet"
        (self.top / "settings").mkdir(parents=True)

    def settings(self, text):
        (self.top / "settings/my-settings.json").write_text(text, encoding="utf-8")

    def test_the_default_is_in_the_packet(self):
        self.assertEqual(C.cache_root(top=self.top), self.top / "cache")
        self.settings('{"limits": {}}')
        self.assertEqual(C.cache_root(top=self.top), self.top / "cache")

    def test_settings_then_command_line(self):
        self.settings(json.dumps({"cacheDir": "../elsewhere"}))
        self.assertEqual(C.cache_root(top=self.top), self.top.parent / "elsewhere")
        self.assertEqual(C.cache_root(self.top / "given", top=self.top), self.top / "given")
        self.settings(json.dumps({"cacheDir": "~/x"}))
        self.assertEqual(C.cache_root(top=self.top), (Path.home() / "x").resolve())

    def test_settings_that_cannot_be_read_stop_the_run(self):
        for text in ("{", "[]", '{"cacheDir": 5}', '{"cacheDir": " "}'):
            self.settings(text)
            with self.assertRaises(SystemExit):
                C.cache_root(top=self.top)
            self.assertEqual(C.cache_root(self.top / "given", top=self.top), self.top / "given")

    def test_each_module_has_a_folder_that_git_ignores(self):
        with contextlib.redirect_stderr(io.StringIO()):
            folder = C.cache_folder("list-activity", top=self.top)
            self.assertEqual(C.cache_folder("list-activity", top=self.top), folder)
        self.assertEqual(folder, self.top / "cache/list-activity")
        self.assertEqual((folder / ".gitignore").read_text(), "*\n")


if __name__ == "__main__":
    unittest.main()
