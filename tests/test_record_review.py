"""Test Check Run publication against a mock GitHub API."""

import base64
import contextlib
import importlib.util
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


class MockGitHub:
    def __init__(self):
        self.pr = {"state": "open", "base": {"ref": "main", "sha": BASE}, "head": {"sha": HEAD}}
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
            "head_sha": HEAD, "base_sha": BASE, "verdict": "pass",
            "evidence": dict.fromkeys(review.REVIEW_ITEMS, "fixture evidence"),
        }

    def record(self, *, stdout=None, **changes):
        with patch.object(review, "api", self.github.request):
            with contextlib.redirect_stdout(stdout if stdout is not None else io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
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

    def test_changed_target_or_base_invalidates_success(self):
        for key, value in (("ref", "release"), ("sha", "c" * 40)):
            with self.subTest(key=key):
                self.github = MockGitHub()
                self.assertEqual(self.record(), 0)
                self.github.pr["base"][key] = value
                self.assertEqual(self.record(), 1)
                self.assertEqual(self.github.writes(), ["POST", "PATCH"])
                self.assertEqual(self.github.runs[0]["conclusion"], "action_required")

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
                    "repositories": ["repo"], "permissions": {"checks": "write", "pull_requests": "read"},
                })
                return {"token": "test-installation-token"}

            with patch.dict(os.environ, {"CANVAS_TRACE_CONFIG_DIR": folder}):
                with patch.object(review, "api", side_effect=authenticate):
                    self.assertEqual(review.installation_auth("owner/repo"), (APP_ID, "test-installation-token"))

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
                for argument, expected in (("./foo.json", local_result), ("foo.json", self.result)):
                    with self.subTest(argument=argument):
                        with patch("sys.argv", [str(SCRIPT), "--result-file", argument]), \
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
