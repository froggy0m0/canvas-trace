"""Verify the single-source workflow layout and executable hooks."""

import stat
import unittest
from pathlib import Path


SOURCE_DIR = Path(__file__).resolve().parents[1] / "skills/setup-canvas-trace/assets/canvas-trace"
HOOK_ENTRY_POINTS = {"hooks/pre-commit", "hooks/post-commit", "hooks/post-merge", "hooks/pre-push"}
EXPECTED_FILES = HOOK_ENTRY_POINTS | {
    "WORKFLOW.md",
    "hook-setup.md",
    "open_pr.py",
    "push_work.py",
    "record_review.py",
    "hooks/canonical_commit.py",
    "hooks/canonical_review.py",
    "hooks/cli_chatgpt.py",
    "hooks/cli_gemini.py",
    "hooks/post_commit.py",
    "hooks/post_merge.py",
    "hooks/pre_commit.py",
    "hooks/pre_push.py",
    "hooks/push_range.py",
    "hooks/review_lock.py",
}


class DistributionAssetsTests(unittest.TestCase):
    def test_workflow_source_contains_expected_files_and_executable_hooks(self):
        actual = {path.relative_to(SOURCE_DIR).as_posix() for path in SOURCE_DIR.rglob("*")}
        self.assertEqual(actual, EXPECTED_FILES | {"hooks"})
        self.assertTrue((SOURCE_DIR / "hooks").is_dir())
        self.assertFalse((SOURCE_DIR / "hooks").is_symlink())
        for name in sorted(EXPECTED_FILES):
            with self.subTest(path=name):
                path = SOURCE_DIR / name
                self.assertTrue(path.is_file() and not path.is_symlink(), f"Expected a regular file: {name}")
                if name in HOOK_ENTRY_POINTS:
                    self.assertTrue(path.stat().st_mode & stat.S_IXUSR, f"Hook is not executable: {name}")
