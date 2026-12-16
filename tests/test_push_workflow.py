"""Regression tests for handing a pushed branch off to PR lookup and creation."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from .test_hooks_workflow import HOOKS_DIR, SOURCE_DIR, init_repo_with_bare
else:
    from test_hooks_workflow import HOOKS_DIR, SOURCE_DIR, init_repo_with_bare

sys.path.insert(0, str(SOURCE_DIR))
try:
    import open_pr
    import push_work
finally:
    sys.path.pop(0)


REPOSITORY = "owner/repo"
BRANCH = "feat/work"
PR_URL = "https://github.com/owner/repo/pull/42"
REVIEW_NEXT_STEP = "[PR] 다음 단계: canvas-trace/WORKFLOW.md의 PR 교차검토와 병합 절차를 수행하세요."


class PushWorkflowTests(unittest.TestCase):
    def run_push(self, push_status, target_after, pr_status=0):
        commit = "a" * 40
        config = ["git", "config", "--local", "--get", f"branch.{BRANCH}.canvasTracePrBase"]
        ref = f"refs/heads/{BRANCH}"
        push_command = ["git", "push", "--", "origin", f"{ref}:{ref}"]
        config_values = iter(("main", target_after))

        def run(command, **kwargs):
            if command == config:
                return subprocess.CompletedProcess(command, 0, next(config_values) + "\n")
            if command == push_command:
                return subprocess.CompletedProcess(command, push_status)
            self.assertIn(command, (["git", "check-ref-format", ref],
                                    ["git", "check-ref-format", "refs/heads/main"]))
            return subprocess.CompletedProcess(command, 0)

        def check_output(command, **kwargs):
            if command == ["git", "remote", "get-url", "--push", "--all", "--", "origin"]:
                return f"https://github.com/{REPOSITORY}.git\n"
            self.assertEqual(command, ["git", "rev-parse", "--verify", ref])
            return commit + "\n"

        stderr = io.StringIO()
        with (
            patch.object(push_work.subprocess, "run", side_effect=run),
            patch.object(push_work.subprocess, "check_output", side_effect=check_output),
            patch.object(push_work, "check_pr", return_value=pr_status) as check_pr,
            contextlib.redirect_stderr(stderr),
        ):
            status = push_work.push_and_check("origin", BRANCH)
        return status, stderr.getvalue(), check_pr, commit

    def test_push_failure_returns_git_status_without_checking_pr(self):
        status, _, check_pr, _ = self.run_push(push_status=2, target_after="main")
        self.assertEqual(status, 2)
        check_pr.assert_not_called()

    def test_checks_target_after_push_before_pr_lookup(self):
        for target_after in ("main", "release"):
            with self.subTest(target_after=target_after):
                status, stderr, check_pr, commit = self.run_push(push_status=0, target_after=target_after)
                if target_after == "main":
                    self.assertEqual(status, 0)
                    check_pr.assert_called_once_with(REPOSITORY, BRANCH, "main", commit=commit)
                else:
                    self.assertEqual(status, 1)
                    self.assertIn("PR 대상 설정이 바뀌어", stderr)
                    check_pr.assert_not_called()

    def test_push_propagates_draft_required(self):
        status, _, check_pr, commit = self.run_push(0, "main", pr_status=2)
        self.assertEqual(status, 2)
        check_pr.assert_called_once_with(REPOSITORY, BRANCH, "main", commit=commit)

    def test_missing_draft_requests_handoff_only_with_commit(self):
        for commit in (None, "a" * 40):
            with self.subTest(commit=commit):
                stdout = io.StringIO()
                with patch.object(open_pr, "gh_api", return_value=[]) as api, contextlib.redirect_stdout(stdout):
                    status = open_pr.check_pr(REPOSITORY, BRANCH, "main", commit=commit)
                api.assert_called_once_with(
                    f"repos/{REPOSITORY}/pulls", "-f", "state=open",
                    "-f", f"head=owner:{BRANCH}", "-F", "per_page=2",
                )
                if commit is None:
                    self.assertEqual(status, 0)
                    self.assertIn("열린 PR이 없습니다", stdout.getvalue())
                else:
                    self.assertEqual(status, 2)
                    self.assertIn(
                        f"DRAFT_REQUIRED repo={REPOSITORY} branch={BRANCH} target=main commit={commit}",
                        stdout.getvalue(),
                    )
                    for option in ("open_pr.py", f"--repo={REPOSITORY}", f"--branch={BRANCH}",
                                   "--target=main", f"--commit={commit}", "--title=", "--body-file="):
                        self.assertIn(option, stdout.getvalue())

    def test_partial_or_blank_draft_is_rejected_before_lookup(self):
        cases = (("Work", None), (None, "Summary"), ("  ", "Summary"), ("Work", " \n"))
        for title, body in cases:
            with self.subTest(title=title, body=body):
                stderr = io.StringIO()
                with patch.object(open_pr, "gh_api") as api, contextlib.redirect_stderr(stderr):
                    status = open_pr.check_pr(REPOSITORY, BRANCH, "main", commit="a" * 40,
                                              title=title, body=body)
                self.assertEqual(status, 1)
                self.assertIn("비어 있지 않은 제목·본문", stderr.getvalue())
                api.assert_not_called()

    def test_rejects_local_file_links_before_lookup_and_allows_code_examples(self):
        rejected_cases = (
            ("Work [내부](file:///tmp/a.md)", "Summary"),
            ("Work", "참고: [문서](file:///tmp/internal.md)"),
            ("Work", "참고: FILE://localhost/C:/temp/log.txt"),
            ("Work", "참고: <file:///home/user/notes.md>"),
            ("Work", "참고: [문서]( /srv/a.md )"),
            ("Work", "참고: [문서](\n/tmp/a.md)"),
            ("Work", "참고: [![img](https://example.com/a.png)](/tmp/a.md)"),
            ("Work", '참고: <a href="/tmp/a.md">문서</a>'),
            ("Work", "참고: [문서](&#47;srv/a.md)"),
            ("Work", "참고: [문서](</Users/alice/my doc.md>)"),
            ("Work", "[문서][local]\n\n[local]: /home/user/a.md"),
            ("Work", "[문서][local]\n\n[local]:/srv/a.md"),
            ("Work", "[문서][local]\n\n[local]:\n  /srv/a.md"),
            ("Work", "- 참고\n\n    [문서][local]\n\n    [local]: /srv/a.md"),
            ("Work", "[문서][local]\n\n[local]: file:///tmp/a.md"),
            ("Work", r"참고: [문서](C:\Users\alice\doc.md)"),
            ("Work", "코드 예시는 괜찮지만 `ok` 밖에 file:///tmp/leak.md 가 있음"),
            ("Work", "`unclosed tick [문서](file:///tmp/leak.md)"),
            ("Work", "`example\n\n[문서](/home/user/a.md)\n\nend`"),
            ("Work", "`example\n# [문서](/srv/a.md)\nend`"),
            ("Work", "`start\n---\n[문서](/srv/a.md)\nend`"),
            ("Work", "- `example\n- [문서](/srv/a.md)\n- end`"),
            ("Work", "    - [문서](file:///tmp/list-item.md)"),
        )
        for title, body in rejected_cases:
            with self.subTest(title=title, body=body):
                stderr = io.StringIO()
                with patch.object(open_pr, "gh_api") as api, contextlib.redirect_stderr(stderr):
                    status = open_pr.check_pr(
                        REPOSITORY, BRANCH, "main", commit="a" * 40, title=title, body=body,
                    )
                self.assertEqual(status, 1)
                self.assertIn("로컬 파일 경로", stderr.getvalue())
                api.assert_not_called()
                with self.assertRaises(ValueError):
                    open_pr.create_pr(
                        REPOSITORY, BRANCH, "main", "a" * 40, title=title, body=body,
                    )

        allowed_bodies = (
            "## 변경 내용\n\n- `file:///` 링크를 차단합니다.\n",
            "```markdown\n[예시](file:///tmp/example.md)\n```\n",
            "- 예시:\n    ```markdown\n    [예시](/tmp/example.md)\n    ```\n",
            "> ```markdown\n> [예시](file:///tmp/example.md)\n> ```\n",
            "<details><summary>세부 결과</summary>\n\n- 통과\n\n</details>\n",
            "[코드](https://github.com/owner/repo/blob/main/app.py#L1) 및 [문서](docs/guide.md)\n",
        )
        for body in allowed_bodies:
            with self.subTest(allowed_body=body):
                open_pr.validate_pr_text("Work", body)

    def test_existing_pr_is_reused_only_when_base_matches(self):
        for base in ("main", "release"):
            for draft in ({}, {"title": "Work", "body": "Summary"}):
                with self.subTest(base=base, draft=draft):
                    existing = {
                        "head": {"repo": {"full_name": REPOSITORY}, "ref": BRANCH},
                        "base": {"ref": base},
                        "html_url": PR_URL,
                    }
                    stdout, stderr = io.StringIO(), io.StringIO()
                    with (
                        patch.object(open_pr, "gh_api", return_value=[existing]) as gh_api,
                        contextlib.redirect_stdout(stdout),
                        contextlib.redirect_stderr(stderr),
                    ):
                        status = open_pr.check_pr(REPOSITORY, BRANCH, "main", commit="a" * 40, **draft)
                    gh_api.assert_called_once_with(
                        f"repos/{REPOSITORY}/pulls", "-f", "state=open",
                        "-f", f"head=owner:{BRANCH}", "-F", "per_page=2",
                    )
                    if base == "main":
                        self.assertEqual(status, 0)
                        self.assertEqual(stdout.getvalue().splitlines(), [
                            f"[PR] 기존 PR: {PR_URL}", REVIEW_NEXT_STEP,
                        ])
                    else:
                        self.assertEqual(status, 1)
                        self.assertIn("대상 불일치", stderr.getvalue())
                        self.assertEqual(stdout.getvalue(), "")

    def make_pushed_branch(self, directory):
        work, bare = init_repo_with_bare(directory)
        base = subprocess.check_output(["git", "rev-parse", "main"], cwd=work, text=True).strip()
        subprocess.run(["git", "checkout", "-b", BRANCH], cwd=work, check=True, capture_output=True)
        subprocess.run(["git", "commit", "--allow-empty", "-m", "work"], cwd=work, check=True, capture_output=True)
        subprocess.run(["git", "push", "origin", BRANCH], cwd=work, check=True, capture_output=True)
        commit = subprocess.check_output(["git", "rev-parse", BRANCH], cwd=bare, text=True).strip()
        return work, base, commit

    def test_creates_pr_from_subdirectory_preserving_submitted_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            work, base, commit = self.make_pushed_branch(directory)
            records = work / ".git/canvas-trace/canonical-update"
            records.mkdir(parents=True)
            reason = "정본 갱신이 필요하지 않습니다. [로컬 문서](file:///tmp/internal.md)"
            (records / f"{commit}.json").write_text(
                json.dumps({"status": "no_update", "reason": reason}), encoding="utf-8",
            )

            workflow = work / "canvas-trace"
            shutil.copytree(HOOKS_DIR, workflow / "hooks", ignore=shutil.ignore_patterns("__pycache__"))
            script = shutil.copy2(SOURCE_DIR / "open_pr.py", workflow)
            child = work / "src"
            child.mkdir()
            bin_dir = directory / "bin"
            bin_dir.mkdir()
            payload_file = directory / "payload.json"
            gh = bin_dir / "gh"
            gh.write_text(
                f"""#!/usr/bin/env python3
import json
import sys
from pathlib import Path

endpoint = sys.argv[sys.argv.index("--method") + 2]
method = sys.argv[sys.argv.index("--method") + 1]
if method == "POST" and endpoint == "repos/{REPOSITORY}/pulls":
    Path({str(payload_file)!r}).write_text(sys.stdin.read(), encoding="utf-8")
    response = {{"html_url": {PR_URL!r}}}
else:
    assert method == "GET"
    response = {{
        "repos/{REPOSITORY}/pulls": [],
        "repos/{REPOSITORY}/git/ref/heads/{BRANCH}": {{"object": {{"sha": {commit!r}}}}},
        "repos/{REPOSITORY}/git/ref/heads/main": {{"object": {{"sha": {base!r}}}}},
    }}[endpoint]
print(json.dumps(response))
""",
                encoding="utf-8",
            )
            gh.chmod(0o755)
            body = "## 변경 내용\n\n- 표시 동작을 변경했습니다.\n"
            (child / "body.md").write_text(body, encoding="utf-8")
            env = os.environ.copy()
            env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
            env.pop("PYTHONDONTWRITEBYTECODE", None)
            env.pop("PYTHONPYCACHEPREFIX", None)
            for body_file in ("body.md", "-"):
                with self.subTest(body_file=body_file):
                    result = subprocess.run(
                        [sys.executable, script, "--repo", REPOSITORY, "--branch", BRANCH,
                         "--target", "main", "--commit", commit, "--title", "Work",
                         "--body-file", body_file],
                        cwd=child, env=env, input=body if body_file == "-" else None,
                        text=True, capture_output=True,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.splitlines(), [
                        f"[PR] 신규 PR: {PR_URL}", REVIEW_NEXT_STEP,
                    ])
                    self.assertEqual(json.loads(payload_file.read_text(encoding="utf-8")), {
                        "head": BRANCH,
                        "base": "main",
                        "title": "Work",
                        "body": body,
                        "draft": False,
                    })
                    payload_file.unlink()
                    self.assertEqual(list(work.rglob("__pycache__")), [])

    def test_stale_pushed_commit_prevents_pr_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            work, base, commit = self.make_pushed_branch(Path(tmp))
            endpoint = f"repos/{REPOSITORY}"
            work_ref = f"{endpoint}/git/ref/heads/{BRANCH}"

            def gh_api(path, *args, payload=None):
                self.assertIsNone(payload, "PR creation must not be attempted after the tip changes")
                return {
                    f"{endpoint}/pulls": [],
                    work_ref: {"object": {"sha": base}},
                    f"{endpoint}/git/ref/heads/main": {"object": {"sha": base}},
                }[path]

            stderr = io.StringIO()
            with (
                contextlib.chdir(work),
                patch.object(open_pr, "gh_api", side_effect=gh_api) as api,
                contextlib.redirect_stderr(stderr),
            ):
                status = open_pr.check_pr(REPOSITORY, BRANCH, "main", commit=commit,
                                          title="Work", body="Summary")
            self.assertEqual(status, 1)
            self.assertIn("원격 작업 브랜치가 지정한 커밋을 가리키지 않습니다", stderr.getvalue())
            self.assertEqual([call.args[0] for call in api.call_args_list], [
                f"{endpoint}/pulls", f"{endpoint}/git/ref/heads/main", work_ref,
            ])
