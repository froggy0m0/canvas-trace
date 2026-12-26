"""Test Check Run publication against a mock GitHub API."""

import base64
import contextlib
import importlib.util
import hashlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

SOURCE_DIR = Path(__file__).resolve().parents[1] / "skills/setup-canvas-trace/assets/canvas-trace"
SCRIPT = SOURCE_DIR / "record_review.py"
spec = importlib.util.spec_from_file_location("record_review", SCRIPT)
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)

HEAD = "a" * 40
BASE = "b" * 40
APP_ID = 7
TEXT_HASH = hashlib.sha256(b'["Title","Body"]').hexdigest()


class MockGitHub:
    def __init__(self):
        self.pr = {"state": "open", "title": "Title", "body": "Body",
                   "base": {"ref": "main", "sha": BASE}, "head": {"sha": HEAD}}
        self.runs = []
        self.calls = []
        self.timeout_after_create = False

    def request(self, method, path, token, payload=None):
        assert token == "test-installation-token"
        self.calls.append((method, path))
        if method == "GET" and "/commits/" in path:
            return {"check_runs": [dict(run) for run in self.runs]}
        if method == "GET" and path.endswith("/pulls/42"):
            return self.pr
        if method == "POST" and path.endswith("/check-runs"):
            run = payload | {"id": 1, "app": {"id": APP_ID}, "html_url": "https://example.invalid/check/1"}
            self.runs.append(run)
            if self.timeout_after_create:
                self.timeout_after_create = False
                raise TimeoutError("accepted but response lost")
            return run
        if method == "PATCH" and path.endswith("/check-runs/1"):
            self.runs[0].update(payload)
            return self.runs[0]
        raise AssertionError((method, path))

    def writes(self):
        return [method for method, _ in self.calls if method != "GET"]


class RecordReviewTests(unittest.TestCase):
    def setUp(self):
        self.github = MockGitHub()
        self.result = {
            "repository": "owner/repo", "pr_number": 42, "base_ref": "main",
            "head_sha": HEAD, "base_sha": BASE, "pr_text_sha256": TEXT_HASH, "verdict": "pass",
            "evidence": dict.fromkeys(review.REVIEW_ITEMS, "fixture evidence"),
        }

    def record(self, *, stdout=None, stderr=None, **changes):
        with patch.object(review, "api", self.github.request):
            with contextlib.redirect_stdout(stdout if stdout is not None else io.StringIO()), contextlib.redirect_stderr(stderr or io.StringIO()):
                return review.record_review(self.result | changes, APP_ID, "test-installation-token")

    def test_publish_pass_and_reuse_existing_success(self):
        for reuse in (False, True):
            with self.subTest(reuse=reuse):
                stdout = io.StringIO()
                self.assertEqual(self.record(stdout=stdout), 0)
                self.assertEqual(stdout.getvalue().splitlines(), [
                    "[PR 검토] #42 canvas-trace/cross-review-main success: https://example.invalid/check/1",
                    "[PR 검토] 다음 단계: 검토 결과를 채팅(사전 승인 시 새 PR 댓글 1건)으로 공유하고 "
                    "사람에게 최종 squash 병합 판단을 인계하세요. "
                    "사람이 웹 squash 병합 화면의 커밋 본문에 붙여 넣을 인덱스 요약을 text 코드 블록으로 최종 보고에 포함하세요"
                    "(1~4줄 불릿, 관련 이슈·선행 PR이 있을 때만 빈 줄 뒤 Ref: 추가, 현재 PR 번호는 제목에 자동 부착되므로 생략). "
                    "(pre-push 참고 조언이나 교차검토 중 비차단 제안이 있으면 최종 보고 하단에 '참고 조언'으로 포함하세요.)",
                ])
        self.assertEqual(self.github.writes(), ["POST"])
        self.assertEqual(self.github.calls[1], ("GET", "repos/owner/repo/pulls/42"))
        check = self.github.runs[0]
        self.assertEqual((check["name"], check["status"], check["conclusion"]),
                         ("canvas-trace/cross-review-main", "completed", "success"))
        self.assertIn(BASE, check["output"]["summary"])
        self.assertIn(f"pr_text_sha256: `{TEXT_HASH}`", check["output"]["summary"])

    def test_changed_text_blocks_publish_and_invalidates_previous_success(self):
        for field in ("title", "body"):
            with self.subTest(field=field):
                self.github = MockGitHub()
                original = self.github.pr[field]
                self.github.pr[field] += " "
                self.assertEqual(self.record(), 1)
                self.assertEqual(self.github.writes(), [])
                self.github.pr[field] = original
                self.assertEqual(self.record(), 0)
                self.github.pr[field] += " "
                self.assertEqual(self.record(), 1)
                self.assertEqual(self.github.runs[0]["conclusion"], "action_required")

    def test_old_retry_preserves_new_success_for_text_or_base(self):
        for field in ("body", "base"):
            with self.subTest(field=field):
                self.github = MockGitHub()
                self.assertEqual(self.record(), 0)
                if field == "body":
                    self.github.pr["body"] = "New"
                    changes = {"pr_text_sha256": hashlib.sha256(b'["Title","New"]').hexdigest()}
                else:
                    self.github.pr["base"]["sha"] = "c" * 40
                    changes = {"base_sha": "c" * 40}
                self.assertEqual(self.record(**changes), 0)
                stderr = io.StringIO()
                self.assertEqual(self.record(stderr=stderr), 1)
                self.assertIn("기존 success를 유지", stderr.getvalue())
                self.assertEqual(self.github.writes(), ["POST", "PATCH"])
                self.assertEqual(self.github.runs[0]["conclusion"], "success")

    def test_legacy_summary_does_not_protect_success(self):
        self.assertEqual(self.record(), 0)
        run = self.github.runs[0]
        run["output"]["summary"] = run["output"]["summary"].split("pr_text_sha256:")[0] + (
            f"evidence\n\nBase: `{BASE}`\n\npr_text_sha256: `{TEXT_HASH}`")
        self.assertEqual(self.record(pr_text_sha256="0" * 64), 1)
        self.assertEqual(run["conclusion"], "action_required")

    def test_fetch_pr_normalizes_null_and_preserves_raw_text(self):
        for body in (None, "", " 한글 😃\r\n", " 한글 😃\n", " 한글 😃"):
            with self.subTest(body=body):
                self.github.pr.update(title='제목 "A"', body=body)
                stdout = io.StringIO()
                with patch("sys.argv", [str(SCRIPT), "--fetch-pr", "owner/repo", "42"]), \
                     patch.object(review, "installation_auth", return_value=(APP_ID, "test-installation-token")) as auth, \
                     patch.object(review, "api", self.github.request), contextlib.redirect_stdout(stdout):
                    self.assertEqual(review.main(), 0)
                auth.assert_called_once_with("owner/repo", read_only=True)
                encoded = json.dumps(['제목 "A"', body or ""], ensure_ascii=False, separators=(",", ":")).encode()
                self.assertEqual(json.loads(stdout.getvalue()), {
                    "repository": "owner/repo", "pr_number": 42, "base_ref": "main",
                    "head_sha": HEAD, "base_sha": BASE, "title": '제목 "A"', "body": body or "",
                    "pr_text_sha256": hashlib.sha256(encoded).hexdigest(),
                })
        self.assertEqual(self.github.calls, [("GET", "repos/owner/repo/pulls/42")] * 5)

    def test_rejects_closed_pr_and_invalid_text(self):
        for change in ({"state": "closed"}, {"title": None}, {"body": False}, {"body": []}):
            with self.subTest(change=change):
                self.github = MockGitHub()
                self.github.pr.update(change)
                with self.assertRaises(ValueError):
                    self.record()
                self.assertEqual(self.github.writes(), [])

    def test_rejects_missing_or_invalid_hash_before_authentication(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "result.json"
            for digest in (None, "A" * 64, "0" * 63, "0" * 65, "z" * 64, 123):
                data = dict(self.result)
                if digest is None:
                    del data["pr_text_sha256"]
                else:
                    data["pr_text_sha256"] = digest
                path.write_text(json.dumps(data))
                with self.subTest(digest=digest), patch("sys.argv", [str(SCRIPT), str(path)]), \
                     patch.object(review, "installation_auth") as auth, contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(review.main(), 1)
                    auth.assert_not_called()

    def test_non_main_base_uses_separate_check_name(self):
        self.github.pr["base"]["ref"] = "feat/A"
        self.assertEqual(self.record(base_ref="feat/A"), 0)
        check = self.github.runs[0]
        self.assertEqual((check["name"], check["status"], check["conclusion"]),
                         ("canvas-trace/cross-review", "completed", "success"))
        self.assertNotEqual(check["name"], review.MAIN_CHECK_NAME)

    def test_timeout_after_server_creates_check_does_not_duplicate_on_retry(self):
        self.github.timeout_after_create = True
        with self.assertRaises(TimeoutError):
            self.record()
        self.assertEqual(self.record(), 0)
        self.assertEqual(self.github.writes(), ["POST"])
        self.assertEqual(len(self.github.runs), 1)

    def test_changed_head_blocks_new_check(self):
        self.github.pr["head"]["sha"] = "c" * 40
        self.assertEqual(self.record(), 1)
        self.assertEqual(self.github.writes(), [])

    def test_changed_base_sha_invalidates_success(self):
        self.assertEqual(self.record(), 0)
        self.github.pr["base"]["sha"] = "c" * 40
        self.assertEqual(self.record(), 1)
        self.assertEqual(self.github.writes(), ["POST", "PATCH"])
        self.assertEqual(self.github.runs[0]["conclusion"], "action_required")

    def test_retarget_same_base_and_text_rejects_request_but_preserves_success(self):
        self.assertEqual(self.record(), 0)
        self.github.pr["base"]["ref"] = "release"
        self.assertEqual(self.record(), 1)
        self.assertEqual(self.github.writes(), ["POST"])
        self.assertEqual(self.github.runs[0]["conclusion"], "success")

    def test_nonpassing_verdict_replaces_earlier_success(self):
        for verdict, conclusion in (("fail", "failure"), ("inconclusive", "action_required")):
            with self.subTest(verdict=verdict):
                self.github = MockGitHub()
                self.assertEqual(self.record(), 0)
                stdout = io.StringIO()
                self.assertEqual(self.record(stdout=stdout, verdict=verdict), 1)
                self.assertEqual(stdout.getvalue().splitlines(), [
                    f"[PR 검토] #42 canvas-trace/cross-review-main {conclusion}: https://example.invalid/check/1",
                    "[PR 검토] 다음 단계: 검토·기록 결과와 다음 조치를 공유하고 병합 단계로 넘기지 마세요. "
                    "(pre-push 참고 조언이나 교차검토 중 비차단 제안이 있으면 최종 보고 하단에 '참고 조언'으로 포함하세요.)",
                ])
                self.assertEqual(self.github.writes(), ["POST", "PATCH"])
                self.assertEqual(self.github.runs[0]["conclusion"], conclusion)

    def test_local_app_config_signs_jwt_and_requests_limited_token(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder)
            (config / "config.json").write_text(json.dumps({"app_id": APP_ID}))
            (config / "review-app.pem").write_bytes(key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ))

            def authenticate(method, endpoint, token, payload=None):
                signed, signature = token.rsplit(".", 1)
                decoded = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
                key.public_key().verify(decoded, signed.encode(), padding.PKCS1v15(), hashes.SHA256())
                if method == "GET":
                    self.assertEqual(endpoint, "repos/owner/repo/installation")
                    return {"id": 21}
                self.assertEqual((method, endpoint), ("POST", "app/installations/21/access_tokens"))
                self.assertEqual(payload, {
                    "repositories": ["repo"], "permissions": expected_permissions,
                })
                return {"token": "test-installation-token"}

            with patch.dict(os.environ, {"CANVAS_TRACE_CONFIG_DIR": folder}):
                with patch.object(review, "api", side_effect=authenticate):
                    expected_permissions = {"checks": "write", "pull_requests": "read"}
                    self.assertEqual(review.installation_auth("owner/repo"), (APP_ID, "test-installation-token"))
                    expected_permissions = {"pull_requests": "read"}
                    self.assertEqual(review.installation_auth("owner/repo", read_only=True),
                                     (APP_ID, "test-installation-token"))

    def test_cli_reads_bare_filename_from_git_review_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            results = repo / ".git" / "canvas-trace" / "reviews"
            results.mkdir(parents=True)
            (results / "review.json").write_text(json.dumps(self.result))
            previous = Path.cwd()
            try:
                os.chdir(repo)
                with patch("sys.argv", [str(SCRIPT), "--result-file", "review.json"]):
                    with patch.object(review, "installation_auth", return_value=(APP_ID, "test-installation-token")):
                        with patch.object(review, "api", self.github.request):
                            with contextlib.redirect_stdout(io.StringIO()):
                                self.assertEqual(review.main(), 0)
            finally:
                os.chdir(previous)

    def test_cli_distinguishes_explicit_relative_path_from_bare_filename(self):
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            caller = repo / "sub"
            caller.mkdir()
            results = repo / ".git" / "canvas-trace" / "reviews"
            results.mkdir(parents=True)
            (results / "foo.json").write_text(json.dumps(self.result))
            local_result = self.result | {"pr_number": self.result["pr_number"] + 1}
            (caller / "foo.json").write_text(json.dumps(local_result))
            previous = Path.cwd()
            try:
                os.chdir(caller)
                for argument, expected in ((["--result-file", "./foo.json"], local_result),
                                           (["--result-file", "foo.json"], self.result),
                                           (["foo.json"], local_result)):
                    with self.subTest(argument=argument):
                        with patch("sys.argv", [str(SCRIPT), *argument]), \
                             patch.object(review, "installation_auth", return_value=(APP_ID, "token")), \
                             patch.object(review, "record_review", return_value=0) as record:
                            self.assertEqual(review.main(), 0)
                        record.assert_called_once_with(expected, APP_ID, "token")
            finally:
                os.chdir(previous)

    def test_rejects_invalid_result_before_authentication(self):
        with tempfile.TemporaryDirectory() as folder:
            result = Path(folder) / "result.json"
            result.write_text(json.dumps(self.result | {"evidence": {}}))
            with patch.object(review, "installation_auth") as authenticate:
                with patch("sys.argv", [str(SCRIPT), "--result-file", str(result)]):
                    with contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(review.main(), 1)
            authenticate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
