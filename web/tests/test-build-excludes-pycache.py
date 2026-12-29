"""The packaged runtime never contains CPython bytecode.

`--preload-file web/browser/runtime` packs whatever is in that directory. CI runs
`python3 -m compileall -q web/browser` BEFORE the build (checks.yml), which leaves
`__pycache__/*.pyc` there: CPython bytecode is useless to MicroPython, yet it was
shipped into the browser artifact and changed `micropython.data` and `micropython.js`
(measured 2026-12-29: 38,578 bytes of .pyc, exactly the growth of the data file), so
the artifact hashes depended on whether a compileall ran before the build.
"""
from pathlib import Path
import unittest

WEB = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = WEB / "browser" / "build-browser.sh"


class BuildExcludesPycacheTests(unittest.TestCase):
    def test_preload_excludes_pycache_and_pyc(self):
        script = BUILD_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("--preload-file", script)
        self.assertIn("--exclude-file '__pycache__/*'", script)
        self.assertIn("--exclude-file '*.pyc'", script)
        # the exclusions belong to the one preload invocation, not to another line
        preload = [line for line in script.splitlines() if "--preload-file" in line]
        self.assertEqual(len(preload), 1)
        self.assertIn("--exclude-file '__pycache__/*'", preload[0])
        self.assertIn("--exclude-file '*.pyc'", preload[0])

    def test_existing_build_carries_no_bytecode(self):
        builds = sorted((WEB / "builds").glob("*/*/*/micropython.data"))
        if not builds:
            self.skipTest("no build under web/builds/ (run ./run-local.sh first)")
        for data in builds:
            with self.subTest(build=str(data.parent)):
                self.assertNotIn(b"__pycache__", data.read_bytes())
                self.assertNotIn(".pyc", (data.parent / "micropython.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
