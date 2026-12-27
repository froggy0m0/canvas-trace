"""Exercise safe, additive updates through the public CLI."""

import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts/update_canvas_trace.py"
ASSETS = Path("skills/setup-canvas-trace/assets/canvas-trace")


class UpdateCanvasTraceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.target = self.base / "target"
        self.git("init", str(self.target))
        self.source = self.base / "source"
        shutil.copytree(REPO / ASSETS, self.source / ASSETS)
        self.root = self.target / "canvas-trace"

    def git(self, *args):
        return subprocess.run(["git", *args], check=True, capture_output=True, text=True)

    def commit_target(self, message="snapshot"):
        self.git("-C", str(self.target), "add", "-A")
        self.git("-C", str(self.target), "-c", "user.name=Test", "-c",
                 "user.email=test@example.invalid", "commit", "-m", message)

    def run_update(self, *args, target=None, success=True, source=True):
        command = [sys.executable, "-B", str(SCRIPT), str(target or self.target)]
        if source:
            command += ["--source", str(self.source)]
        result = subprocess.run(command + list(args), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0 if success else 1, result.stderr)
        return result.stdout

    def snapshot(self):
        return {p.relative_to(self.target).as_posix():
                (p.read_bytes(), stat.S_IMODE(p.stat().st_mode), p.stat().st_mtime_ns)
                for p in self.target.rglob("*") if p.is_file() and ".git" not in p.parts}

    def test_new_copy_and_unchanged_rerun(self):
        output = self.run_update(source=False)
        expected = {
            path.relative_to(REPO / ASSETS).as_posix():
            (path.read_bytes().replace(b"\r\n", b"\n"),
             bool(path.stat().st_mode & stat.S_IXUSR))
            for path in (REPO / ASSETS).rglob("*")
            if path.is_file()
            and path.relative_to(REPO / ASSETS).parts[0] not in {"hook-setup.md", "knowledge"}
            and "__pycache__" not in path.relative_to(REPO / ASSETS).parts
            and path.suffix not in {".pyc", ".pyo"}
        }
        actual = {
            path.relative_to(self.root).as_posix():
            (path.read_bytes(), bool(path.stat().st_mode & stat.S_IXUSR))
            for path in self.root.rglob("*") if path.is_file()
        }
        self.assertEqual(actual, expected)
        self.assertEqual(sum(line.startswith("ADD ") for line in output.splitlines()), len(expected))
        before = self.snapshot()
        output = self.run_update()
        self.assertEqual(sum(line.startswith("UP_TO_DATE ") for line in output.splitlines()), len(expected))
        self.assertEqual(self.snapshot(), before)
        self.assertIn("git status --short -- canvas-trace/", output)
        self.assertIn("git diff -- canvas-trace/", output)
        for item in ("AGENTS.md", "core.hooksPath", "GitHub"):
            self.assertIn(item, output)

    def test_old_files_and_dry_run(self):
        before = self.snapshot()
        self.assertIn("ADD canvas-trace/WORKFLOW.md", self.run_update("--dry-run"))
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.root.exists())
        self.run_update()
        workflow = self.root / "WORKFLOW.md"
        workflow.write_bytes(b"old version")
        self.commit_target("old workflow")
        before = self.snapshot()
        self.assertIn("UPDATE canvas-trace/WORKFLOW.md", self.run_update("--dry-run"))
        self.assertEqual(self.snapshot(), before)
        self.assertIn("UPDATE canvas-trace/WORKFLOW.md", self.run_update())
        self.assertEqual(workflow.read_bytes(), (self.source / ASSETS / "WORKFLOW.md").read_bytes())

    def test_hook_permissions_and_crlf_repaired(self):
        self.run_update()
        for damage in ("permissions", "crlf"):
            with self.subTest(damage=damage):
                hook = self.root / "hooks/pre-commit"
                if damage == "permissions":
                    hook.chmod(0o644)
                else:
                    hook.write_bytes(hook.read_bytes().replace(b"\n", b"\r\n"))
                    self.assertTrue(hook.read_bytes().startswith(b"#!/bin/sh\r\n"))
                self.commit_target(f"damage {damage}")
                self.assertIn("UPDATE canvas-trace/hooks/pre-commit", self.run_update())
                self.assertNotIn(b"\r\n", hook.read_bytes())
                self.assertEqual(stat.S_IMODE(hook.stat().st_mode), 0o755)

    def test_refuses_to_overwrite_local_git_changes(self):
        workflow = self.root / "WORKFLOW.md"
        workflow.parent.mkdir(parents=True, exist_ok=True)
        workflow.write_bytes(b"local untracked")
        before = self.snapshot()
        for options in ((), ("--dry-run",)):
            command = [sys.executable, "-B", str(SCRIPT), str(self.target),
                       "--source", str(self.source), *options]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("canvas-trace/WORKFLOW.md", result.stderr)
            self.assertEqual(self.snapshot(), before)
        self.commit_target("initial")
        for staged in (False, True):
            with self.subTest(staged=staged):
                workflow.write_bytes(b"local edit")
                if staged:
                    self.git("-C", str(self.target), "add", "canvas-trace/WORKFLOW.md")
                before = self.snapshot()
                command = [sys.executable, "-B", str(SCRIPT), str(self.target),
                           "--source", str(self.source)]
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(result.returncode, 1)
                self.assertIn("canvas-trace/WORKFLOW.md", result.stderr)
                self.assertEqual(self.snapshot(), before)

    def test_source_normalization_and_exclusions(self):
        assets = self.source / ASSETS
        (assets / "WORKFLOW.md").write_bytes(b"first\r\nsecond\r\n")
        (assets / "__pycache__").mkdir()
        (assets / "__pycache__/cached.pyc").write_bytes(b"cache")
        (assets / "__pycache__/note.txt").write_bytes(b"excluded directory")
        (assets / "cached.pyo").write_bytes(b"cache")
        (assets / "cached.pyc").write_bytes(b"cache")
        (assets / "knowledge").mkdir()
        (assets / "knowledge/private.md").write_text("private")
        output = self.run_update()
        self.assertEqual(sum(line.startswith("ADD ") for line in output.splitlines()), 18)
        self.assertEqual((self.root / "WORKFLOW.md").read_bytes(), b"first\nsecond\n")
        self.assertFalse((self.root / "__pycache__").exists())
        self.assertFalse((self.root / "knowledge").exists())

    def test_unmanaged_files_preserved(self):
        self.root.mkdir()
        (self.root / "knowledge").mkdir()
        for name in ("canvas-trace/knowledge/note.md", "AGENTS.md", "canvas-trace/custom.txt"):
            (self.target / name).write_bytes(b"preserve\r\n")
        before = self.snapshot()
        self.run_update()
        after = self.snapshot()
        for name, value in before.items():
            self.assertEqual(after[name], value)
        shutil.rmtree(self.root / "knowledge")
        (self.root / "knowledge").symlink_to(self.base / "missing", target_is_directory=True)
        self.run_update()
        self.assertTrue((self.root / "knowledge").is_symlink())

    def test_invalid_git_targets(self):
        plain = self.base / "plain"
        plain.mkdir()
        child = self.target / "child"
        child.mkdir()
        bare = self.base / "bare"
        self.git("init", "--bare", str(bare))
        for target in (plain, child, bare):
            with self.subTest(target=target):
                self.run_update(target=target, success=False)
                self.assertFalse((target / "canvas-trace").exists())

    def test_git_environment_cannot_spoof_non_git_target(self):
        plain = self.base / "plain"
        plain.mkdir()
        for git_dir in (plain, self.target / ".git"):
            with self.subTest(git_dir=git_dir), patch.dict(os.environ, {
                "GIT_DIR": str(git_dir), "GIT_WORK_TREE": str(plain),
            }):
                self.run_update(target=plain, success=False)
                self.assertFalse((plain / "canvas-trace").exists())

    def test_removed_source_file_is_not_deleted_or_modified(self):
        self.run_update()
        relative = "hooks/pre-commit"
        path = self.root / relative
        path.chmod(0o751)
        os.utime(path, ns=(1_000_000_000, 1_000_000_000))
        before = self.snapshot()[f"canvas-trace/{relative}"]
        (self.source / ASSETS / relative).unlink()
        self.run_update()
        self.assertEqual(self.snapshot()[f"canvas-trace/{relative}"], before)

    def test_git_target_with_trailing_space(self):
        target = self.base / "valid-repo "
        self.git("init", str(target))
        self.run_update(target=target)
        self.assertTrue((target / "canvas-trace/WORKFLOW.md").is_file())

    def test_target_symlinks_and_type_conflicts_preflight(self):
        outside = self.base / "outside"
        outside.mkdir()
        cases = (("canvas-trace", "symlink"), ("canvas-trace", "file"),
                 ("canvas-trace/hooks", "symlink"), ("canvas-trace/hooks", "file"),
                 ("canvas-trace/hooks/pre-push", "symlink"),
                 ("canvas-trace/hooks/pre-push", "directory"),
                 ("canvas-trace/hooks/pre-push", "fifo"))
        for relative, kind in cases:
            for dangling in ((False, True) if kind == "symlink" else (False,)):
                with self.subTest(path=relative, kind=kind, dangling=dangling):
                    if self.root.is_symlink():
                        self.root.unlink()
                    elif self.root.is_dir():
                        shutil.rmtree(self.root)
                    elif self.root.exists():
                        self.root.unlink()
                    path = self.target / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if kind == "symlink":
                        path.symlink_to(self.base / "missing" if dangling else outside)
                    elif kind == "file":
                        path.write_bytes(b"keep")
                    elif kind == "directory":
                        path.mkdir()
                    else:
                        os.mkfifo(path)
                    for options in ((), ("--dry-run",)):
                        self.run_update(*options, success=False)
                        self.assertFalse((self.root / "WORKFLOW.md").exists())
                    self.assertEqual(list(outside.iterdir()), [])

    def test_external_parent_symlink_and_linked_worktree(self):
        alias = self.base / "alias"
        alias.symlink_to(self.base, target_is_directory=True)
        self.run_update(target=alias / "target")
        self.git("-C", str(self.target), "-c", "user.name=Test", "-c",
                 "user.email=test@example.invalid", "commit", "--allow-empty", "-m", "initial")
        linked = self.base / "linked"
        self.git("-C", str(self.target), "worktree", "add", "--detach", str(linked))
        self.run_update(target=linked)
        self.assertTrue((linked / "canvas-trace/WORKFLOW.md").is_file())

    def test_unsafe_source_rejected_before_writing(self):
        assets = self.source / ASSETS
        for kind in ("symlink", "dangling", "fifo"):
            with self.subTest(kind=kind):
                path = assets / "unsafe"
                if kind == "fifo":
                    os.mkfifo(path)
                else:
                    path.symlink_to(assets / ("WORKFLOW.md" if kind == "symlink" else "missing"))
                self.run_update(success=False)
                self.assertFalse(self.root.exists())
                path.unlink()

    def test_source_path_component_symlinks_rejected_before_writing(self):
        for depth in range(1, len(ASSETS.parts) + 1):
            relative = Path(*ASSETS.parts[:depth])
            with self.subTest(path=relative):
                path = self.source / relative
                outside = self.base / f"outside-{depth}"
                path.rename(outside)
                path.symlink_to(outside, target_is_directory=True)
                try:
                    for options in ((), ("--dry-run",)):
                        self.run_update(*options, success=False)
                        self.assertFalse(self.root.exists())
                finally:
                    path.unlink()
                    outside.rename(path)
                    if self.root.exists():
                        shutil.rmtree(self.root)


if __name__ == "__main__":
    unittest.main()
