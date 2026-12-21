# test_appimage_runtime.py --- Tests of appimage-runtime.sh.
# Copyright (C) 2026 Michael A Jones.  GPL-3.0-or-later; see LICENSE.

"""Tests of appimage-runtime.sh, the script that fetches the AppImage runtime,
run by bash with a stand-in for checked_download that fetches nothing."""

import os
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "appimage-runtime.sh")


class TestProcessor(unittest.TestCase):
    """The processor appimage_runtime is asked for."""

    def run_runtime(self, processor, directory):
        """appimage_runtime run for PROCESSOR with the cache DIRECTORY: its completed process."""
        program = ('checked_download() { echo "fetched $3"; }; . "$1"; appimage_runtime "$2" "$3"')
        return subprocess.run(["bash", "-c", program, "bash", SCRIPT, directory, processor],
                              capture_output=True, text=True)

    def test_each_pinned_processor(self):
        with tempfile.TemporaryDirectory() as directory:
            for processor in ("x86_64", "aarch64"):
                done = self.run_runtime(processor, directory)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertTrue(done.stdout.endswith(f"/runtime-{processor}\n"))

    def test_any_other_refused_and_never_run(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = os.path.join(directory, "ran")
            for processor in ("i686", "", f"x[$(touch {marker})]", "x86_64 "):
                done = self.run_runtime(processor, directory)
                self.assertEqual(done.returncode, 1, processor)
                self.assertIn("x86_64 or aarch64", done.stderr)
                self.assertFalse(os.path.exists(marker), processor)


if __name__ == "__main__":
    unittest.main()
