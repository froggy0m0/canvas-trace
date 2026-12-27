"""Update managed canvas-trace files in a Git worktree."""

import sys

sys.dont_write_bytecode = True

import argparse
import os
from pathlib import Path
import stat
import subprocess
import tempfile


def collect_files(source):
    assets = source
    for component in ("skills", "setup-canvas-trace", "assets", "canvas-trace"):
        assets = assets / component
        check_path(assets, directory=True)
    files = []

    def visit(directory, relative):
        mode = directory.lstat().st_mode
        if not stat.S_ISDIR(mode):
            raise ValueError(f"Source is not a regular directory: {directory}")
        for path in sorted(directory.iterdir()):
            name = relative / path.name
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode) or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise ValueError(f"Unsafe source path: {path}")
            if name.as_posix() in {"hook-setup.md", "knowledge"}:
                continue
            if stat.S_ISDIR(mode):
                if path.name != "__pycache__":
                    visit(path, name)
            elif path.suffix not in {".pyc", ".pyo"}:
                files.append((name, path.read_bytes().replace(b"\r\n", b"\n"),
                              bool(mode & stat.S_IXUSR)))

    visit(assets, Path())
    return sorted(files, key=lambda item: item[0].as_posix())


def check_path(path, directory):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return
    valid = stat.S_ISDIR(mode) if directory else stat.S_ISREG(mode)
    if not valid:
        raise ValueError(f"Unsafe target path: {path}")


def find_git_conflicts(target, env, paths):
    if not paths:
        return []
    result = subprocess.run(
        ["git", "-C", str(target), "status", "--porcelain", "-z",
         "--untracked-files=all", "--", *paths],
        capture_output=True, text=True, env=env,
    )
    if result.returncode:
        raise ValueError(f"Failed to check Git status: {result.stderr.strip()}")
    entries = result.stdout.split("\0")
    conflicts = []
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if not entry:
            continue
        conflicts.append(entry[3:])
        if entry[0] in ("R", "C") and index < len(entries):
            index += 1
    return conflicts


def update(target, source, dry_run):
    target = target.resolve()
    env = os.environ.copy()
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"):
        env.pop(name, None)
    result = subprocess.run(
        ["git", "-C", str(target), "rev-parse", "--show-toplevel"],
        capture_output=True, text=True, env=env,
    )
    if result.returncode or Path(result.stdout.rstrip("\r\n")).resolve() != target:
        raise ValueError(f"Target must be a Git worktree root: {target}")

    files = collect_files(source)
    root = target / "canvas-trace"
    check_path(root, directory=True)
    for relative, _, _ in files:
        path = root / relative
        for parent in reversed(path.parents):
            if parent == root or root in parent.parents:
                check_path(parent, directory=True)
        check_path(path, directory=False)

    planned = []
    for relative, content, executable in files:
        path = root / relative
        if not path.exists():
            action = "ADD"
        elif (path.read_bytes() == content
              and bool(path.stat().st_mode & stat.S_IXUSR) == executable):
            action = "UP_TO_DATE"
        else:
            action = "UPDATE"
        planned.append((relative, content, executable, action))

    changing = [f"canvas-trace/{relative.as_posix()}"
                for relative, _, _, action in planned if action != "UP_TO_DATE"]
    conflicts = find_git_conflicts(target, env, changing)
    if conflicts:
        joined = ", ".join(conflicts)
        raise ValueError(f"Refusing to overwrite local Git changes: {joined}")

    for relative, content, executable, action in planned:
        path = root / relative
        print(f"{action} canvas-trace/{relative.as_posix()}")
        if dry_run or action == "UP_TO_DATE":
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
            os.chmod(temporary, 0o755 if executable else 0o644)
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    print("Review: git status --short -- canvas-trace/")
    print("Review: git diff -- canvas-trace/")
    print("Manually check AGENTS.md, core.hooksPath, and GitHub settings.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target_dir", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        update(args.target_dir, args.source, args.dry_run)
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
