"""Regression tests for workflow start template, post-commit timeout, and post-merge hook."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

SOURCE_DIR = Path(__file__).resolve().parents[1] / "skills/setup-canvas-trace/assets/canvas-trace"
HOOKS_DIR = SOURCE_DIR / "hooks"
WORKFLOW_DOC = SOURCE_DIR / "WORKFLOW.md"

sys.path.insert(0, str(HOOKS_DIR))
import canonical_commit  # noqa: E402
import canonical_review  # noqa: E402
import cli_chatgpt  # noqa: E402
import cli_gemini  # noqa: E402
import post_commit  # noqa: E402
import post_merge  # noqa: E402
import pre_commit  # noqa: E402
import pre_push  # noqa: E402


def extract_canvas_template() -> str:
    text = WORKFLOW_DOC.read_text(encoding="utf-8")
    match = re.search(r"```markdown\n(---\ntype: Work Canvas.*?)```", text, re.DOTALL)
    assert match is not None, "WORKFLOW.md must include a Work Canvas markdown template"
    return match.group(1)


def init_repo_with_bare(base: Path) -> tuple[Path, Path]:
    bare = base / "remote.git"
    work = base / "work"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "init", "-b", "main", str(work)], check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=work, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=work, check=True)
    subprocess.run(["git", "remote", "add", "origin", str(bare)], cwd=work, check=True)
    (work / "README.md").write_text("# Demo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=work, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=work, check=True, capture_output=True)
    subprocess.run(["git", "push", "-u", "origin", "main"], cwd=work, check=True, capture_output=True)
    return work, bare


def install_bundled_hooks(work: Path) -> Path:
    dest = work / "canvas-trace" / "hooks"
    shutil.copytree(HOOKS_DIR, dest)
    for name in ("pre-commit", "post-commit", "post-merge", "pre-push"):
        (dest / name).chmod(0o755)
    subprocess.run(["git", "config", "--local", "core.hooksPath", "canvas-trace/hooks"], cwd=work, check=True)
    return dest


def create_mock_review_clis(bin_dir: Path, log_file: Path, *, review_mode: str = "no_update") -> dict[str, str]:
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = f"""#!/usr/bin/env python3
import pathlib, sys
cli = pathlib.Path(sys.argv[0]).name
prompt = sys.argv[1].removeprefix("--print=") if cli == "agy" else sys.stdin.read()
if cli == "agy":
    assert sys.argv[1].startswith("--print=")
with pathlib.Path({str(log_file)!r}).open("a", encoding="utf-8") as log:
    log.write(prompt.splitlines()[0] + "\\n")
if "코드·캔버스·정본의 일치 여부를 읽기 전용으로 검증해." in prompt:
    assert cli == "codex"
    print("PASS")
    print("검증 통과")
    sys.exit(0)
assert cli == "agy"
mode = {review_mode!r}
if mode == "no_update":
    print("NO_UPDATE")
    print("정본 갱신이 필요하지 않습니다.")
    sys.exit(0)
if mode == "fail":
    print("INVALID")
    print("검토 형식이 잘못됐습니다.")
    sys.exit(0)
if mode == "inconclusive":
    print("INCONCLUSIVE")
    print("캔버스 내 기준이 서로 충돌합니다.")
    sys.exit(0)
sys.exit(1)
"""
    for name in ("agy", "codex"):
        executable = bin_dir / name
        executable.write_text(script, encoding="utf-8")
        executable.chmod(0o755)
    env = os.environ.copy()
    env.pop("CANVAS_TRACE_PRE_PUSH_REVIEWER", None)
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    return env


class WorkflowHooksRegressionTests(unittest.TestCase):
    def test_sanitize_commit_reason_neutralizes_multicharacter_comment_scissors_line(self) -> None:
        self.assertEqual(canonical_commit._sanitize_commit_reason("// ------------------------ >8 ------------------------"), "// ------------------------ ›8 ------------------------")

    def test_cli_gemini_builds_print_command_with_git_read_permissions(self) -> None:
        prompt = "Compare A and C.\nReturn PASS."
        command = cli_gemini.build_command(prompt, timeout=60.5)
        self.assertEqual(command[:7], [
            "agy", f"--print={prompt}", "--disable-slash-commands",
            "--output-format", "text", "--sandbox", "--settings",
        ])
        self.assertEqual(json.loads(command[7]), {"permissions": {"allow": [
            "command(git show *)", "command(git diff *)", "command(git log *)",
            "command(git ls-tree *)", "command(git rev-parse *)", "command(git cat-file *)",
            "command(git status *)",
        ]}})
        self.assertEqual(command[8:], ["--print-timeout", "60s"])
        self.assertEqual(cli_gemini.build_command(prompt), command[:8])

    def test_cli_gemini_rejects_empty_output_after_successful_exit(self) -> None:
        command = cli_gemini.build_command("Check this", timeout=60)
        for stderr in ("", "permission denied"):
            with self.subTest(stderr=stderr):
                result = subprocess.CompletedProcess(command, 0, stdout=" \n", stderr=stderr)
                with patch.object(cli_gemini.subprocess, "run", return_value=result) as run:
                    with self.assertRaises(subprocess.CalledProcessError) as caught:
                        cli_gemini.run_prompt("Check this", timeout=60, cwd=SOURCE_DIR)
                run.assert_called_once_with(
                    command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                    timeout=60, cwd=SOURCE_DIR, check=True,
                )
                self.assertEqual(caught.exception.returncode, 1)
                self.assertEqual(caught.exception.cmd, command)
                self.assertEqual(caught.exception.output, result.stdout)
                self.assertEqual(caught.exception.stderr, stderr or "empty output from agy print mode")

    def test_pre_push_selects_reviewer_and_blocks_unknown_values(self) -> None:
        env_key = "CANVAS_TRACE_PRE_PUSH_REVIEWER"
        config_key = "canvasTrace.prePushReviewer"
        cases = (
            (None, None, "codex"),
            ("gemini", None, "gemini"),
            ("gemini", "codex", "codex"),
            ("codex", "gemini", "gemini"),
            ("unknown", None, None),
            ("codex", "", None),
        )
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp):
            subprocess.run(["git", "init", "-q"], check=True)
            for config, override, expected in cases:
                with self.subTest(config=config, override=override):
                    if config is not None:
                        subprocess.run(["git", "config", "--local", config_key, config], check=True)
                    env = os.environ.copy()
                    env.pop(env_key, None)
                    if override is not None:
                        env[env_key] = override
                    stderr = io.StringIO()
                    with (
                        patch.dict(os.environ, env, clear=True),
                        patch.object(cli_chatgpt, "run_prompt", return_value="PASS") as codex,
                        patch.object(cli_gemini, "run_prompt", return_value="PASS") as gemini,
                        contextlib.redirect_stderr(stderr),
                    ):
                        status = pre_push.check_validation(pre_push.validate_change, "base", "head")
                    self.assertEqual(status, 0 if expected else 1)
                    self.assertEqual(codex.call_count, int(expected == "codex"))
                    self.assertEqual(gemini.call_count, int(expected == "gemini"))
                    if expected is None:
                        self.assertIn("알 수 없는 pre-push 검증자", stderr.getvalue())

    def test_pre_push_prompt_limits_review_to_three_static_checks(self) -> None:
        with (
            patch.dict(os.environ, {"CANVAS_TRACE_PRE_PUSH_REVIEWER": "codex"}),
            patch.object(cli_chatgpt, "run_prompt", return_value="PASS") as run_prompt,
        ):
            self.assertEqual(pre_push.validate_change("base", "head"), "PASS")

        prompt = run_prompt.call_args.args[0]
        self.assertEqual(re.findall(r"^\d+\. .+$", prompt, re.MULTILINE), [
            "1. 캔버스 요구사항과 명세",
            "2. 정책적 예외·종료 조건·적용 범위",
            "3. 현행 정본의 누락·충돌과 근거",
        ])
        self.assertIn("커밋 스냅샷(`git diff`/`git show`)의 정적 읽기 대조만 수행", prompt)
        self.assertIn("코드 실행이나 임의 퍼징·반복 실험은 하지 마", prompt)
        self.assertIn("첫 위반에서 멈추지 말고 세 항목을 모두 확인해 모든 위반과 보류를 한 번에 보고", prompt)
        self.assertIn("위반 위치(코드 또는 문서)·대조 결과", prompt)
        self.assertNotIn("보안·데이터 무결성 피해", prompt)

    def test_pre_push_prompt_distinguishes_contract_violations_from_advice(self) -> None:
        with (
            patch.dict(os.environ, {"CANVAS_TRACE_PRE_PUSH_REVIEWER": "codex"}),
            patch.object(cli_chatgpt, "run_prompt", return_value="PASS") as run_prompt,
        ):
            pre_push.validate_change("base", "head")

        prompt = run_prompt.call_args.args[0]
        self.assertIn("심각도 순위(MISMATCH > INCONCLUSIVE > PASS)", prompt)
        self.assertIn("A의 기존 유효 정본·선행 캔버스(이번 변경으로 대체되지 않은 항목)와 A에서 C까지의 캔버스 결정", prompt)
        self.assertIn("추가·변경·삭제", prompt)
        self.assertIn("구현 세부 사항이 정본에서 생략된 것은 누락·불일치로 보지 않아", prompt)
        self.assertIn("기존 유효 기준에 어긋나지 않고 새로운 외부 정책에도 해당하지 않는 구현 세부 사항과 플랫폼·런타임·프레임워크의 기본 동작은 차단 사유(MISMATCH·INCONCLUSIVE)로 삼지 마", prompt)
        self.assertIn("등가성을 완전히 증명할 수 없다는 이유만으로 INCONCLUSIVE 사유로 삼지 마", prompt)
        self.assertIn("비충돌 구현 세부 사항 과잉 수록", prompt)
        mismatch = next(line for line in prompt.splitlines() if line.startswith("MISMATCH는"))
        self.assertIn("코드 위반, 캔버스 명세 누락·불일치, 근거 없는 정본 정책 추가·변경·삭제", mismatch)
        self.assertIn("A→C에서 추가·의미 변경한 정본 명세의 캔버스 REASONS 근거 링크 누락·오연결", mismatch)
        self.assertIn("유지되는 정본 명세의 기존 유효 근거 링크 무단 삭제", mismatch)
        self.assertIn("단순 표현 교정·기존 정본에만 근거한 유지 항목에는 신규 근거 링크를 요구하지 않아", prompt)
        self.assertIn("기존 유효 근거 링크 무단 삭제는 이 예외와 관계없이 MISMATCH", prompt)
        self.assertIn("유지되는 정본 명세에서 기존 유효 근거 링크를 근거 없이 삭제한 경우", prompt)
        self.assertIn("블록 아래 하나의 근거 줄을 공유할 수 있어", prompt)
        advice = next(line for line in prompt.splitlines() if line.startswith("확정된 위반과 보류가 모두 없으면 PASS"))
        self.assertIn("문서에 명시적 요구가 없는 비표준 실행 환경이나 극단적 경계 가정은 차단 근거로 삼지 마", advice)
        self.assertIn("근거 링크의 사소한 표기 차이", advice)
        self.assertIn("PASS 설명의 '참고 조언:'", advice)
        self.assertIn("차단 사유와 구분된 간결한 참고 조언", prompt)
        self.assertIn("필수 적용 기준의 확정·검증 근거 부족은 참고 조언으로 완화하지 마", prompt)

        workflow_text = WORKFLOW_DOC.read_text(encoding="utf-8")
        sections = dict(re.findall(r"^\* \*\*([^\n]+?):\*\*\n((?:^  [^\n]+\n)+)", workflow_text, re.MULTILINE))
        self.assertIn(
            "`A→C`에서 추가·의미 변경한 정본 명세에 캔버스 `REASONS` 근거 링크가 누락·오연결",
            sections["명세·근거"],
        )
        self.assertIn("유지 명세의 기존 유효 링크를 근거 없이 삭제", sections["명세·근거"])
        nonblocking = sections["명세·근거"].partition("**제외·비차단:**")[2]
        self.assertIn("유지 항목의 신규 링크 추가", nonblocking)
        self.assertIn("구현 세부 사항", nonblocking)
        self.assertIn("유효 기준이 별도로 재정의하지 않은 플랫폼·런타임·프레임워크의 기본 동작", nonblocking)
        self.assertIn("승인된 대체 없이 등록된 지양 표현", sections["용어집"])
        self.assertIn("변경되지 않은 과거 캔버스(역사적 기록)", sections["용어집"])
        self.assertIn("유효 기준과 충돌하지 않는 단독 용어집 추가·정리", sections["용어집"])
        self.assertIn("유효 기준 위반 정황이 없는 내부 최적화의 등가성 미증명", sections["유효 기준 확정 (`INCONCLUSIVE` / `⚠️`)"])
        self.assertIn(
            "PR 제목·본문과 실제 커밋의 명백한 불일치 및 `file://` 등 로컬 경로 링크 잔존",
            sections["PR 교차검토 전용 차단"],
        )

    def test_post_commit_prompt_and_workflow_doc_align_on_canonical_authoring_boundary(self) -> None:
        captured: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            with contextlib.chdir(work):
                subprocess.run(["git", "checkout", "-b", "feat/prompt-check"], check=True, capture_output=True)
                (work / "app.py").write_text("x = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: app"], check=True, capture_output=True)
                rc = post_commit.main(
                    [],
                    run_cli=lambda prompt, timeout=128: (captured.append(prompt), "NO_UPDATE\n테스트 확인")[1],
                )
        self.assertEqual(rc, 0)
        self.assertEqual(len(captured), 1)
        prompt = captured[0]
        self.assertIn("명세와 구현 세부 사항을 구분", prompt)
        self.assertIn("외부 동작·불변식을 유지한 채 내부 구현을 교체할 때 바뀔 수 있는 구현 세부 사항은 모두 생략", prompt)
        self.assertIn("기존 승인 정책에 따라 정본 기록 대상으로 확정된 명세에만 적용", prompt)
        self.assertIn("생략 대상은 예시 항목에 한정되지 않으며", prompt)
        self.assertIn("임시 저장소·중간 상태 관리, 이벤트·리스너·콜백 처리 방식 등", prompt)
        self.assertIn("사용자·모듈 소비자가 의존하며 다른 구현으로 대체해도 유지되는 명세", prompt)
        self.assertIn("복구해야 할 대상 상태와 보장 조건은 승인된 명세 범위 안에서", prompt)
        self.assertIn("수치는 승인된 명세에 속해 사용자·소비자가 의존하는 기준", prompt)
        self.assertIn("공개 설정값·기본값·제한값·임계치·표시 정밀도 등", prompt)
        self.assertIn("승인되지 않은 공개 수치·복구 대상·예외 동작 등은 구체적 설명이나 수치 유지를 이유로 추가하지 말고", prompt)
        self.assertIn("기계적 꼬리표를 달지 마", prompt)
        self.assertIn("핵심 결론·규칙을 먼저 쓰고", prompt)
        self.assertIn("'**라벨:** 설명' 하위 목록", prompt)
        self.assertIn("2개 이상이고 적용 조건·동작·결과가 서로 대응하면 Markdown 표", prompt)
        self.assertIn("단일 경로이거나 대응 구조가 없는 규칙에는 불릿 목록을 사용", prompt)
        self.assertIn("코드에만 있는 새 정책을 정본에 승격하지 마", prompt)
        self.assertIn("코드↔캔버스 불일치가 있어도 정본 초안에는 캔버스에 승인된 명세를 반영", prompt)
        self.assertIn("근거 · [캔버스 파일명](../canvases/상대경로) (REASONS 번호·주제)", prompt)
        self.assertIn("기준 문단·목록·표 아래에는 독립된 줄로", prompt)
        self.assertIn("표와 근거 줄 사이에는 빈 줄을 두고", prompt)
        self.assertIn("서로 다른 결정에 근거하는 명세가 한 표에 함께 있으면 표 셀에 넣지 말고 표 아래 근거 줄에 해당 링크를 모두 유지", prompt)
        self.assertNotIn("코드에서 관찰한 동작과 명시된 기준을 구분", prompt)

        workflow_text = WORKFLOW_DOC.read_text(encoding="utf-8")
        for heading in ("## 공통 가독성·문체 가이드", "#### 정본 작성 기준", "### 검증 및 교차검토 판정 기준"):
            self.assertIn(heading, workflow_text)
        for criterion in (
            "독립적으로 확인·적용하는 규칙을 접속사나 긴 괄호로 이어 붙이지",
            "각각 단일 규칙이나 짧은 설명으로 끝나는 항목이 여럿이면",
            "독립 규칙이 하나인 항목은 추가로 나누지",
            "한 라벨 아래 독립 규칙이 둘 이상이면",
            "목록은 기본 2단을 권장하며",
            "3단 이상으로 깊어지면 여러 라벨을 묶는 상위 주제 불릿을 현재 상위 제목보다 한 단계 낮은 소제목으로 승격하는 방안을 우선 검토",
            "필수 템플릿·번호 절차와 앞뒤 항목의 논리적 소속을 우선 보존",
            "조건–결과 대응이나 다중 조건·속성 비교에는",
        ):
            with self.subTest(authoring_criterion=criterion):
                self.assertIn(criterion, workflow_text)
                self.assertIn(criterion, prompt)
        self.assertIn("`**라벨:** 설명` 형태로 나눈다", workflow_text)
        self.assertIn("'**라벨:** 설명' 하위 목록으로 쓰고", prompt)
        self.assertIn("`**라벨**` 아래 하위 불릿으로 분리", workflow_text)
        self.assertIn("'**라벨**' 아래 하위 불릿으로 분리", prompt)
        self.assertIn("가독성 권고 위반 자체는 검증 차단 사유로 추가하지 않는다", workflow_text)
        self.assertNotIn("조건·예외가 여럿이면 한 줄 도입 아래", prompt)
        self.assertNotIn("가이드 절 자체", prompt)
        self.assertIn("한 블록 한 주제 · 라벨형 하위 목록", workflow_text)
        self.assertIn("기존 승인 정책에 따라 정본 기록 대상으로 확정된 명세", workflow_text)
        self.assertIn("##### 기록 대상과 생략 대상 판별", workflow_text)
        self.assertIn("아래 표의 기록·생략 항목은 대표 유형이며, 나열되지 않았더라도 위 판별 기준에 해당하면 동일하게 적용", workflow_text)
        self.assertIn("승인된 명세에서 사용자·소비자가 의존하는 수치 기준", workflow_text)
        self.assertIn("복구할 대상 상태와 보장 조건은 승인된 명세 범위 안에서", workflow_text)
        self.assertIn("승인되지 않은 공개 수치·복구 대상·신규 예외 동작 등", workflow_text)
        self.assertIn("각 경로의 적용 조건·동작·결과가 서로 대응하면 Markdown 표를 우선", workflow_text)
        self.assertIn("기준 문단·목록·표 아래 독립된 줄로", workflow_text)
        self.assertIn("표와 근거 줄 사이에는 빈 줄을 두고", workflow_text)
        self.assertIn("서로 다른 결정에 근거하는 명세가 한 표에 함께 있으면 표 셀에 넣지 말고 표 아래 근거 줄에 해당 링크를 모두 유지", workflow_text)
        self.assertIn("하위 목록을 포함한 최상위 항목 묶음", workflow_text)
        self.assertIn("`MISMATCH` > `INCONCLUSIVE` > `PASS`", workflow_text)
        self.assertIn("추가·변경·삭제", workflow_text)
        self.assertIn("`pre-push` 출력은 이 단계 서브에이전트에 미리 넘기지 않고", workflow_text)
        self.assertNotIn("캔버스·코드에 없는", workflow_text)

        with (
            patch.dict(os.environ, {"CANVAS_TRACE_PRE_PUSH_REVIEWER": "codex"}),
            patch.object(cli_chatgpt, "run_prompt", return_value="PASS") as run_prompt,
        ):
            pre_push.validate_change("base", "head")
        self.assertIn("NO_UPDATE로 기록해 pre-push에 맡겨", prompt)
        self.assertIn("A의 기존 정본·선행 캔버스(`git show A:...`)와 A→C의 캔버스 결정", run_prompt.call_args.args[0])

    def test_post_commit_prompt_and_workflow_agree_on_read_only_glossary(self) -> None:
        run_cli = Mock(return_value="NO_UPDATE\n갱신 없음")
        with (
            patch.object(post_commit, "repository_root", return_value=SOURCE_DIR),
            patch.object(post_commit, "save_result"),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(post_commit.review_commit("source", run_cli=run_cli), 0)

        prompt = run_cli.call_args.args[0]
        self.assertIn("canvas-trace/knowledge/glossary.md가 있으면 읽기 전용으로 참조해 표준 용어를 유지", prompt)
        self.assertIn("등록된 지양 표현을 피해", prompt)
        self.assertIn("용어집 자체는 자동 수정안(files)에 넣지 마", prompt)
        self.assertIn("files에는 canvas-trace/knowledge/canonical/ 아래", prompt)

        workflow_text = WORKFLOW_DOC.read_text(encoding="utf-8")
        self.assertIn("`canvas-trace/knowledge/glossary.md`", workflow_text)
        self.assertIn("`post-commit`은 `glossary.md`를 자동 수정하지 않고 읽기 전용으로만 참조", workflow_text)

    def test_pre_push_prompt_scopes_glossary_validation(self) -> None:
        with (
            patch.dict(os.environ, {"CANVAS_TRACE_PRE_PUSH_REVIEWER": "codex"}),
            patch.object(cli_chatgpt, "run_prompt", return_value="PASS") as run_prompt,
        ):
            self.assertEqual(pre_push.validate_change("base", "head"), "PASS")

        prompt = run_prompt.call_args.args[0]
        for criterion in (
            "A 시점의 기존 용어집(canvas-trace/knowledge/glossary.md, 존재 시)과 A→C의 용어집 변경",
            "서로 다른 개념을 혼동해 정책·명세·코드 정합성이 어긋났거나",
            "A→C에서 새로 작성·수정한 기준 문구(정본의 제목·정의·규범 문장, 캔버스의 요구사항·결정)에 "
            "승인된 대체 없이 용어집에 등록된 지양 표현을 사용했으면 MISMATCH",
            "REASONS에 명시적으로 승인된 용어 등록·이름 변경·정의 변경·폐기가 용어집에 누락",
            "용어집과 캔버스·정본의 정의가 충돌해 유효 기준을 확정할 수 없으면 INCONCLUSIVE",
            "용어집의 지양 표현 설명 칸, 인용, 변경되지 않은 과거 캔버스(역사적 기록), 기존 코드·API 식별자",
            "용어집 관련 MISMATCH는 위 용어집 검증 기준과 예외를 적용해 판단해",
            "주변 일반 설명 문구, 용어집에 미등록된 사소한 표현 흔들림은 지양 표현 차단 대상에서 제외",
            "기존 유효 정본·캔버스와 충돌하지 않는 단독 용어집 추가·정리를 허용",
            "다른 위반이나 보류가 없다면 PASS",
        ):
            with self.subTest(criterion=criterion):
                self.assertIn(criterion, prompt)

    def test_pre_push_pass_prints_advice_to_stderr(self) -> None:
        cases = (
            ("PASS\n1. 충족\n2. 충족\n3. 충족", False),
            ("PASS\n1. 충족\n2. 충족\n3. 충족\n참고 조언: 없음", False),
            ("PASS\n1. 충족\n2. 충족\n3. 충족\n참고 조언: - 없음", False),
            ("PASS\n1. 충족\n2. 충족\n3. 충족\n**참고 조언:**\n- 해당 없음.", False),
            ("PASS\n1. 충족\n2. 충족\n3. 충족\n**참고 조언:**\n- **없음**", False),
            ("PASS\n참고 조언:\n- 해당 없음.\n\n### 다음 섹션\n- 다른 내용", False),
            ("PASS\n참고 조언: 정본 문구를 보강할 수 있습니다.", True),
            ("PASS\n참고 조언:\n1. 정본을 간결하게 정리하세요.", True),
            ("PASS\n1. 충족\n### 참고 조언\n**표현 보강**: 계산 세목은 정본에서 줄일 수 있습니다.", True),
            ("PASS\n- 참고 조언: 없음\n\n**참고 조언:**\n- 계산 세목은 정본에서 줄일 수 있습니다.", True),
        )
        for response, expect_header in cases:
            with self.subTest(response=response):
                output = io.StringIO()
                with contextlib.redirect_stderr(output):
                    status = pre_push.check_validation(lambda *_: response, "base", "head")
                self.assertEqual(status, 0)
                text = output.getvalue()
                if expect_header:
                    self.assertTrue(
                        text.startswith("[pre-push] PASS (참고 조언 포함 — 최종 보고 하단에 첨부 필요)\n")
                    )
                else:
                    self.assertNotIn("참고 조언 포함", text)
                self.assertIn(response.partition("\n")[2], text)

    def test_pre_push_blocks_mismatch_inconclusive_and_timeout(self) -> None:
        cases = (
            ("MISMATCH", Mock(return_value="MISMATCH\n계약 위반 근거"), ("내용 불일치", "계약 위반 근거")),
            ("INCONCLUSIVE", Mock(return_value="INCONCLUSIVE\n근거 부족"), ("판단 불가", "근거 부족")),
            ("timeout", Mock(side_effect=subprocess.TimeoutExpired(["codex"], 128)), ("검증 시간 초과",)),
        )
        for verdict, validate, messages in cases:
            with self.subTest(verdict=verdict):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    self.assertEqual(pre_push.check_validation(validate, "base", "head"), 1)
                validate.assert_called_once_with("base", "head")
                for message in messages:
                    self.assertIn(message, stderr.getvalue())

    def test_pre_push_validates_glossary_only_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            with contextlib.chdir(work):
                base = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                subprocess.run(["git", "checkout", "-b", "feat/glossary"], check=True, capture_output=True)
                path = canonical_review.GLOSSARY_PATH
                glossary = work / path
                glossary.parent.mkdir(parents=True)
                glossary.write_text("# 용어집\n\n- 명세\n", encoding="utf-8")
                subprocess.run(["git", "add", path], check=True)
                subprocess.run(["git", "commit", "-m", "용어집 추가"], check=True, capture_output=True)
                tip = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

                ref = "refs/heads/feat/glossary"
                update = f"{ref} {tip} {ref} {'0' * len(tip)}\n"
                for verdict, expected in (("PASS", 0), ("MISMATCH", 1)):
                    with self.subTest(verdict=verdict):
                        validate = Mock(return_value=f"{verdict}\n용어집 검증 결과")
                        stderr = io.StringIO()
                        with (
                            patch.object(sys, "argv", ["pre-push", "origin", "origin"]),
                            patch.object(sys, "stdin", io.StringIO(update)),
                            contextlib.redirect_stderr(stderr),
                        ):
                            self.assertEqual(pre_push.main(run_validation=validate), expected, stderr.getvalue())
                        validate.assert_called_once_with(base, tip)

    def test_pre_push_blocks_earlier_failed_review_before_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            with contextlib.chdir(work):
                subprocess.run(["git", "checkout", "-b", "feat/work"], check=True, capture_output=True)
                commits = []
                for value in (1, 2):
                    (work / "app.py").write_text(f"value = {value}\n", encoding="utf-8")
                    subprocess.run(["git", "add", "app.py"], check=True)
                    subprocess.run(["git", "commit", "-m", f"work {value}"], check=True, capture_output=True)
                    commits.append(subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip())
                earlier, tip = commits
                canonical_review.save_result(earlier, "failed", "정본 검토 실패 근거")
                canonical_review.save_result(tip, "no_update", "갱신 불필요")

                ref = "refs/heads/feat/work"
                update = f"{ref} {tip} {ref} {'0' * 40}\n"
                validate = Mock(return_value="PASS")
                stderr = io.StringIO()
                with (
                    patch.object(sys, "argv", ["pre-push", "origin", "origin"]),
                    patch.object(sys, "stdin", io.StringIO(update)),
                    contextlib.redirect_stderr(stderr),
                ):
                    self.assertEqual(pre_push.main(run_validation=validate), 1)
                validate.assert_not_called()
                self.assertIn(f"{earlier}: 정본 검토에 실패했습니다.", stderr.getvalue())
                self.assertIn("후속 커밋이 쌓여 바로 재시도할 수 없습니다.", stderr.getvalue())
                self.assertIn("복구 후 HEAD를 기준으로(정본 커밋이 생성됐다면 그 위에)", stderr.getvalue())
                self.assertIn(f"--retry {earlier}", stderr.getvalue())

    def test_retry_rejects_non_head_ancestor_without_calling_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            with contextlib.chdir(work):
                subprocess.run(["git", "checkout", "-b", "feat/work"], check=True, capture_output=True)
                commits = []
                for value in (1, 2):
                    (work / "app.py").write_text(f"value = {value}\n", encoding="utf-8")
                    subprocess.run(["git", "add", "app.py"], check=True)
                    subprocess.run(["git", "commit", "-m", f"work {value}"], check=True, capture_output=True)
                    commits.append(subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip())
                earlier, tip = commits
                canonical_review.save_result(earlier, "failed", "원래 실패 사유")

                run_cli = Mock(return_value="NO_UPDATE\n갱신 불필요")
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    rc = post_commit.main(["--retry", earlier], run_cli=run_cli)
                self.assertEqual(rc, 1)
                run_cli.assert_not_called()
                self.assertIn(f"현재 HEAD({tip})가 {earlier}가 아니므로 바로 재시도할 수 없습니다.", stderr.getvalue())
                self.assertIn(f"--retry {earlier}", stderr.getvalue())
                self.assertIn("복구 후 HEAD를 기준으로(정본 커밋이 생성됐다면 그 위에)", stderr.getvalue())
                saved = json.loads(canonical_review.result_path(earlier).read_text(encoding="utf-8"))
                self.assertEqual(saved, {"status": "failed", "reason": "원래 실패 사유"})

                subprocess.run(["git", "checkout", "-b", "feat/other", "main"], check=True, capture_output=True)
                (work / "other.py").write_text("x = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "other.py"], check=True)
                subprocess.run(["git", "commit", "-m", "other"], check=True, capture_output=True)
                other_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                subprocess.run(["git", "checkout", "feat/work"], check=True, capture_output=True)

                stderr_unrelated = io.StringIO()
                with contextlib.redirect_stderr(stderr_unrelated):
                    rc_unrelated = post_commit.main(["--retry", other_sha], run_cli=run_cli)
                self.assertEqual(rc_unrelated, 1)
                run_cli.assert_not_called()
                self.assertIn("현재 브랜치 이력에 없는 커밋입니다.", stderr_unrelated.getvalue())

    def test_pre_push_guidance_distinguishes_head_and_push_tip_for_failed_and_inconclusive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            with contextlib.chdir(work):
                base_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                subprocess.run(["git", "checkout", "-b", "feat/work"], check=True, capture_output=True)
                commits = []
                for value in (1, 2):
                    (work / "app.py").write_text(f"value = {value}\n", encoding="utf-8")
                    subprocess.run(["git", "add", "app.py"], check=True)
                    subprocess.run(["git", "commit", "-m", f"work {value}"], check=True, capture_output=True)
                    commits.append(subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip())
                earlier, tip = commits
                canonical_review.save_result(earlier, "inconclusive", "근거 충돌")
                canonical_review.save_result(tip, "no_update", "갱신 불필요")

                # (a) HEAD == tip, earlier is inconclusive
                problem_inc = canonical_review.review_problem(base_sha, tip, "0" * 40)
                self.assertIsNotNone(problem_inc)
                self.assertIn("문서 모순이면", problem_inc)
                self.assertIn("일시적 읽기 불가나 오판이면 후속 작업과 커밋을 보존한 뒤", problem_inc)
                self.assertIn(f"--retry {earlier}", problem_inc)

                # (b) HEAD == earlier != tip (checked out earlier while pushing tip)
                subprocess.run(["git", "checkout", earlier], check=True, capture_output=True)
                canonical_review.save_result(earlier, "failed", "일시 실패")
                problem_at_earlier = canonical_review.review_problem(base_sha, tip, "0" * 40)
                self.assertIsNotNone(problem_at_earlier)
                self.assertIn(f"현재 HEAD에서 python3 canvas-trace/hooks/post_commit.py --retry {earlier}를 실행해 복구한 뒤", problem_at_earlier)

                # (c) HEAD == other_tip != tip (pushing tip while on another branch)
                subprocess.run(["git", "checkout", "-b", "feat/other", "main"], check=True, capture_output=True)
                (work / "other.py").write_text("y = 2\n", encoding="utf-8")
                subprocess.run(["git", "add", "other.py"], check=True)
                subprocess.run(["git", "commit", "-m", "other"], check=True, capture_output=True)
                other_tip = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                canonical_review.save_result(earlier, "no_update", "갱신 불필요")
                canonical_review.save_result(tip, "failed", "끝 커밋 실패")
                problem_other_branch = canonical_review.review_problem(base_sha, tip, "0" * 40)
                self.assertIsNotNone(problem_other_branch)
                self.assertIn(f"현재 HEAD({other_tip})가 {tip}가 아니므로 작업 브랜치를 체크아웃해", problem_other_branch)

    def test_retry_recovers_corrupted_completed_result_missing_reason_or_canonical_sha(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            with contextlib.chdir(work):
                base_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                subprocess.run(["git", "checkout", "-b", "feat/corrupt"], check=True, capture_output=True)
                (work / "app.py").write_text("value = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "work 1"], check=True, capture_output=True)
                head_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

                # 1. no_update with empty reason
                canonical_review.save_result(head_sha, "no_update", "")
                problem = canonical_review.review_problem(base_sha, head_sha, "0" * 40)
                self.assertIsNotNone(problem)
                self.assertIn("정본 검토 이유가 기록되지 않았습니다.", problem)
                self.assertIn(f"--retry {head_sha}", problem)

                rc = post_commit.main(["--retry", head_sha], run_cli=lambda *_, **__: "NO_UPDATE\n정상 사유")
                self.assertEqual(rc, 0)
                self.assertIsNone(canonical_review.review_problem(base_sha, head_sha, "0" * 40))

                # 2. updated with invalid canonical_sha
                canonical_review.save_result(head_sha, "updated", "갱신됨", canonical_sha="invalid")
                problem_sha = canonical_review.review_problem(base_sha, head_sha, "0" * 40)
                self.assertIsNotNone(problem_sha)
                self.assertIn("정본 커밋 SHA가 기록되지 않았습니다.", problem_sha)
                self.assertIn(f"--retry {head_sha}", problem_sha)

                rc2 = post_commit.main(["--retry", head_sha], run_cli=lambda *_, **__: "NO_UPDATE\n재검토 완료")
                self.assertEqual(rc2, 0)
                self.assertIsNone(canonical_review.review_problem(base_sha, head_sha, "0" * 40))

    def test_retry_from_subdirectory_updates_canonical_without_bytecode_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            work, _ = init_repo_with_bare(base)
            child = work / "src"
            child.mkdir()
            (child / "app.py").write_text("value = 1\n")
            subprocess.run(["git", "add", "src/app.py"], cwd=work, check=True)
            subprocess.run(["git", "commit", "-m", "add app"], cwd=work, check=True, capture_output=True)
            source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip()
            hooks = install_bundled_hooks(work)
            workflow = hooks.parent
            for name in ("push_work.py", "open_pr.py", "record_review.py"):
                shutil.copy2(SOURCE_DIR / name, workflow / name)
            for cache in workflow.rglob("__pycache__"):
                shutil.rmtree(cache)

            bin_dir = base / "bin"
            env = create_mock_review_clis(bin_dir, base / "review-cli.log")
            env.pop("PYTHONDONTWRITEBYTECODE", None)
            env.pop("PYTHONPYCACHEPREFIX", None)
            proposal = json.dumps({
                "reason": "등록",
                "files": {"canvas-trace/knowledge/canonical/app.md":
                          "---\ntype: Canonical\ntitle: 앱\ndescription: 기준\n---\n본문\n"},
            })
            agy = bin_dir / "agy"
            agy.write_text(
                "#!/usr/bin/env python3\n"
                "from pathlib import Path\n"
                f"assert Path.cwd() == Path({str(work)!r})\n"
                f"print('UPDATE_NEEDED')\nprint({proposal!r})\n",
            )

            retry = subprocess.run(
                [sys.executable, str(hooks / "post_commit.py"), "--retry", source],
                cwd=child, env=env, text=True, capture_output=True,
            )
            self.assertEqual(retry.returncode, 0, retry.stderr)
            index = subprocess.check_output(
                ["git", "show", f"HEAD:{canonical_review.INDEX_PATH}"], cwd=work, text=True,
            )
            self.assertIn("(canonical/app.md)", index)
            self.assertFalse((child / "canvas-trace").exists())
            for name in ("push_work.py", "open_pr.py", "record_review.py"):
                subprocess.run(
                    [sys.executable, str(workflow / name), "--help"],
                    cwd=child, env=env, check=True, capture_output=True,
                )
            for name, args in (
                ("pre-commit", []), ("post-commit", []),
                ("post-merge", ["1"]), ("pre-push", ["origin", str(base / "remote.git")]),
            ):
                subprocess.run(
                    [str(hooks / name), *args], cwd=work, env=env,
                    input=b"", check=True, capture_output=True,
                )
            self.assertEqual(list(workflow.rglob("__pycache__")), [])

    def test_canonical_updates_allow_symlink_above_repository_and_reject_links_inside(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            physical = base / "physical"
            physical.mkdir()
            work, _ = init_repo_with_bare(physical)
            alias = base / "alias"
            alias.symlink_to(physical, target_is_directory=True)
            linked_root = alias / work.name
            doc = "---\ntype: Canonical\ntitle: 앱\ndescription: 기준\n---\n본문\n"

            def proposal(filename: str) -> str:
                return json.dumps({
                    "reason": "등록",
                    "files": {f"canvas-trace/knowledge/canonical/{filename}": doc},
                })

            def head() -> str:
                return subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=work, text=True,
                ).strip()

            generated, _ = canonical_commit.commit_proposal(head(), proposal("direct.md"), root=linked_root)
            self.assertEqual(head(), generated)
            canonical = work / "canvas-trace/knowledge/canonical"
            self.assertEqual((canonical / "direct.md").read_text(), doc)

            outside = base / "outside"
            outside.mkdir()
            (outside / "protected.md").write_text("원본\n")
            (canonical / "linked-dir").symlink_to(outside, target_is_directory=True)
            (canonical / "linked-file.md").symlink_to(outside / "protected.md")
            for filename in ("linked-dir/protected.md", "linked-file.md"):
                with self.subTest(filename=filename):
                    with self.assertRaisesRegex(ValueError, "허용되지 않은 파일 경로"):
                        canonical_commit.commit_proposal(head(), proposal(filename), root=linked_root)
            self.assertEqual((outside / "protected.md").read_text(), "원본\n")
            self.assertEqual(head(), generated)

            child = work / "src"
            child.mkdir()
            (child / "app.py").write_text("value = 1\n")
            subprocess.run(["git", "add", "src/app.py"], cwd=work, check=True)
            subprocess.run(["git", "commit", "-m", "add app"], cwd=work, check=True, capture_output=True)
            source = head()
            hooks = install_bundled_hooks(work)
            bin_dir = base / "bin"
            env = create_mock_review_clis(bin_dir, base / "review-cli.log")
            (bin_dir / "agy").write_text(
                "#!/usr/bin/env python3\n"
                f"print('UPDATE_NEEDED')\nprint({proposal('retry.md')!r})\n",
            )
            retry = subprocess.run(
                [sys.executable, str(linked_root / hooks.relative_to(work) / "post_commit.py"), "--retry", source],
                cwd=linked_root / "src", env=env, text=True, capture_output=True,
            )
            self.assertEqual(retry.returncode, 0, retry.stderr)
            self.assertNotEqual(head(), source)
            self.assertEqual((canonical / "retry.md").read_text(), doc)
            self.assertIn("canonical/retry.md", (work / canonical_review.INDEX_PATH).read_text())

    def test_workflow_doc_canvas_template_passes_pre_commit_and_code_only_blocks(self) -> None:
        template = extract_canvas_template()
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            old_cwd = os.getcwd()
            os.chdir(work)
            try:
                (work / "app.py").write_text("print('hello')\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                self.assertEqual(pre_commit.main(), 1)

                canvas = work / "canvas-trace" / "knowledge" / "canvases" / "2026-12-10_sample-work.md"
                canvas.parent.mkdir(parents=True, exist_ok=True)
                canvas.write_text(template, encoding="utf-8")
                subprocess.run(["git", "add", str(canvas)], check=True)
                self.assertEqual(pre_commit.main(), 0)
            finally:
                os.chdir(old_cwd)

    def test_post_commit_timeout_records_failed_and_retry_recovers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            old_cwd = os.getcwd()
            os.chdir(work)
            try:
                subprocess.run(["git", "checkout", "-b", "feat/timeout"], check=True, capture_output=True)
                (work / "app.py").write_text("x = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: add app"], check=True, capture_output=True)
                sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                base_sha = subprocess.check_output(["git", "rev-parse", "main"], text=True).strip()

                seen_timeouts: list[float | None] = []

                def slow_cli(prompt: str, *, timeout: float | None = None) -> str:
                    seen_timeouts.append(timeout)
                    raise subprocess.TimeoutExpired(cmd=["agy"], timeout=timeout or 128)

                rc = post_commit.main([], run_cli=slow_cli)
                self.assertEqual(rc, 1)
                self.assertEqual(seen_timeouts, [post_commit.REVIEW_TIMEOUT_SECONDS])

                record = json.loads(canonical_review.result_path(sha).read_text(encoding="utf-8"))
                self.assertEqual(record["status"], "failed")
                self.assertIn("128초", record["reason"])

                problem = canonical_review.review_problem(base_sha, sha, "0" * 40)
                self.assertIsNotNone(problem)
                self.assertIn("--retry", problem)

                def ok_cli(prompt: str, *, timeout: float | None = None) -> str:
                    return "NO_UPDATE\n정본 갱신 불필요 확인"

                retry_rc = post_commit.main(["--retry", sha], run_cli=ok_cli)
                self.assertEqual(retry_rc, 0)
                recovered = json.loads(canonical_review.result_path(sha).read_text(encoding="utf-8"))
                self.assertEqual(recovered["status"], "no_update")
                self.assertIsNone(canonical_review.review_problem(base_sha, sha, "0" * 40))
            finally:
                os.chdir(old_cwd)

    def test_post_merge_reviews_clean_merge_commit_and_allows_push_without_retry(self) -> None:
        template = extract_canvas_template()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            work, _ = init_repo_with_bare(base)
            install_bundled_hooks(work)
            log_file = base / "review-cli.log"
            env = create_mock_review_clis(base / "bin", log_file, review_mode="no_update")

            subprocess.run(["git", "checkout", "-b", "feat/a"], cwd=work, check=True, capture_output=True)
            (work / "feat.py").write_text("a = 1\n", encoding="utf-8")
            canvas = work / "canvas-trace" / "knowledge" / "canvases" / "2026-12-10_feat-a.md"
            canvas.parent.mkdir(parents=True, exist_ok=True)
            canvas.write_text(template, encoding="utf-8")
            subprocess.run(["git", "add", "feat.py", str(canvas)], cwd=work, check=True)
            subprocess.run(["git", "commit", "-m", "feat: a"], cwd=work, env=env, check=True, capture_output=True)
            subprocess.run(["git", "push", "-u", "origin", "feat/a"], cwd=work, env=env, check=True, capture_output=True)

            # Advance main with a non-conflicting change (bypassing hooks as if merged on GitHub).
            subprocess.run(["git", "checkout", "main"], cwd=work, check=True, capture_output=True)
            (work / "main_only.py").write_text("m = 2\n", encoding="utf-8")
            subprocess.run(["git", "add", "main_only.py"], cwd=work, check=True)
            subprocess.run(
                ["git", "commit", "--no-verify", "-m", "main advance"],
                cwd=work, env=env, check=True, capture_output=True,
            )
            subprocess.run(["git", "push", "--no-verify", "origin", "main"], cwd=work, env=env, check=True, capture_output=True)

            # Clean merge origin/main into feat/a: post-merge should record result so push succeeds directly.
            subprocess.run(["git", "checkout", "feat/a"], cwd=work, check=True, capture_output=True)
            subprocess.run(["git", "merge", "--no-edit", "origin/main"], cwd=work, env=env, check=True, capture_output=True)
            merge_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip()
            result_file = Path(
                subprocess.check_output(
                    ["git", "rev-parse", "--git-path", f"canvas-trace/canonical-update/{merge_sha}.json"],
                    cwd=work, text=True,
                ).strip()
            )
            if not result_file.is_absolute():
                result_file = work / result_file
            self.assertTrue(result_file.is_file())
            self.assertEqual(json.loads(result_file.read_text(encoding="utf-8"))["status"], "no_update")

            push = subprocess.run(["git", "push", "origin", "feat/a"], cwd=work, env=env, capture_output=True, text=True)
            self.assertEqual(push.returncode, 0, msg=push.stderr)

    def test_post_merge_failure_still_blocks_push(self) -> None:
        template = extract_canvas_template()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            work, _ = init_repo_with_bare(base)
            install_bundled_hooks(work)
            log_file = base / "review-cli.log"
            ok_env = create_mock_review_clis(base / "bin_ok", log_file, review_mode="no_update")
            fail_env = create_mock_review_clis(base / "bin_fail", log_file, review_mode="fail")

            subprocess.run(["git", "checkout", "-b", "feat/b"], cwd=work, check=True, capture_output=True)
            (work / "feat.py").write_text("b = 1\n", encoding="utf-8")
            canvas = work / "canvas-trace" / "knowledge" / "canvases" / "2026-12-10_feat-b.md"
            canvas.parent.mkdir(parents=True, exist_ok=True)
            canvas.write_text(template, encoding="utf-8")
            subprocess.run(["git", "add", "feat.py", str(canvas)], cwd=work, check=True)
            subprocess.run(["git", "commit", "-m", "feat: b"], cwd=work, env=ok_env, check=True, capture_output=True)
            subprocess.run(["git", "push", "-u", "origin", "feat/b"], cwd=work, env=ok_env, check=True, capture_output=True)

            subprocess.run(["git", "checkout", "main"], cwd=work, check=True, capture_output=True)
            (work / "main_only.py").write_text("m = 3\n", encoding="utf-8")
            subprocess.run(["git", "add", "main_only.py"], cwd=work, check=True)
            subprocess.run(["git", "commit", "--no-verify", "-m", "main advance"], cwd=work, env=ok_env, check=True, capture_output=True)
            subprocess.run(["git", "push", "--no-verify", "origin", "main"], cwd=work, env=ok_env, check=True, capture_output=True)

            subprocess.run(["git", "checkout", "feat/b"], cwd=work, check=True, capture_output=True)
            subprocess.run(["git", "merge", "--no-edit", "origin/main"], cwd=work, env=fail_env, check=True, capture_output=True)
            merge_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip()
            result_file = Path(
                subprocess.check_output(
                    ["git", "rev-parse", "--git-path", f"canvas-trace/canonical-update/{merge_sha}.json"],
                    cwd=work, text=True,
                ).strip()
            )
            if not result_file.is_absolute():
                result_file = work / result_file
            self.assertTrue(result_file.is_file(), "post-merge must record failed JSON for the new merge commit")
            record = json.loads(result_file.read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "failed")
            self.assertIn("유효한 정본 검토 판정과 이유를 반환하지 않았습니다.", record["reason"])

            push = subprocess.run(["git", "push", "origin", "feat/b"], cwd=work, env=fail_env, capture_output=True, text=True)
            self.assertNotEqual(push.returncode, 0)
            self.assertIn("--retry", push.stderr)

    def test_post_commit_inconclusive_records_separate_status_guides_recovery_and_followup_commit_pushes(self) -> None:
        template = extract_canvas_template()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            work, _ = init_repo_with_bare(base)
            install_bundled_hooks(work)
            log_file = base / "review-cli.log"
            inconclusive_env = create_mock_review_clis(base / "bin_inc", log_file, review_mode="inconclusive")
            ok_env = create_mock_review_clis(base / "bin_ok", log_file, review_mode="no_update")

            with contextlib.chdir(work):
                subprocess.run(["git", "checkout", "-b", "feat/inc"], check=True, capture_output=True)
                (work / "app.py").write_text("v = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(
                    ["git", "commit", "--no-verify", "-m", "feat: wip"],
                    env=inconclusive_env, check=True, capture_output=True,
                )
                sha_inc = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                base_sha = subprocess.check_output(["git", "rev-parse", "main"], text=True).strip()
                rec = json.loads(canonical_review.result_path(sha_inc).read_text(encoding="utf-8"))
                self.assertEqual(rec["status"], "inconclusive")

                # Direct post_commit invocation on INCONCLUSIVE must return 1 and keep status="inconclusive".
                canonical_review.result_path(sha_inc).unlink()
                rc = post_commit.main(
                    [],
                    run_cli=lambda prompt, timeout=128: "INCONCLUSIVE\n캔버스 1번과 2번 기준이 충돌합니다.",
                )
                self.assertEqual(rc, 1)
                rec2 = json.loads(canonical_review.result_path(sha_inc).read_text(encoding="utf-8"))
                self.assertEqual(rec2["status"], "inconclusive")

                problem = canonical_review.review_problem(base_sha, sha_inc, "0" * 40)
                assert problem is not None
                self.assertIn("판단이 보류되었습니다", problem)
                self.assertIn("git commit --amend", problem)
                self.assertIn("rebase", problem)
                self.assertIn("--retry", problem)
                self.assertNotIn("원인을 확인한 뒤 python3", problem)

                # Simulate transient misjudgment recovered via --retry
                retry_rc = post_commit.main(
                    ["--retry", sha_inc],
                    run_cli=lambda prompt, timeout=128: "NO_UPDATE\n코드 단독 WIP 커밋으로 정본 미갱신",
                )
                self.assertEqual(retry_rc, 0)

                # Follow-up commit adds canvas and creates a canonical commit via UPDATE_NEEDED, then push passes.
                canvas = work / "canvas-trace" / "knowledge" / "canvases" / "2026-12-15_wip.md"
                canvas.parent.mkdir(parents=True, exist_ok=True)
                canvas.write_text(template, encoding="utf-8")
                subprocess.run(["git", "add", str(canvas)], check=True)
                subprocess.run(
                    ["git", "commit", "-m", "docs: add canvas"],
                    env=ok_env, check=True, capture_output=True,
                )
                followup_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                canonical_doc = (
                    "---\ntype: Canonical\ntitle: WIP 명세\ndescription: 후속 커밋 정본 갱신 테스트\n---\n\n"
                    "- 명세 기준.\n\n근거 · [2026-12-15_wip.md](../canvases/2026-12-15_wip.md) (REASONS 1)\n"
                )
                proposal = json.dumps({
                    "reason": "후속 캔버스 명세 반영",
                    "files": {"canvas-trace/knowledge/canonical/wip.md": canonical_doc},
                })
                # Re-run follow-up commit as UPDATE_NEEDED after clearing cached no_update to exercise canonical commit + push.
                canonical_review.result_path(followup_sha).unlink()
                upd_rc = post_commit.main(
                    [],
                    run_cli=lambda prompt, timeout=128: f"UPDATE_NEEDED\n{proposal}",
                )
                self.assertEqual(upd_rc, 0)
                upd_rec = json.loads(canonical_review.result_path(followup_sha).read_text(encoding="utf-8"))
                self.assertEqual(upd_rec["status"], "updated")
                push = subprocess.run(["git", "push", "-u", "origin", "feat/inc"], env=ok_env, capture_output=True, text=True)
                self.assertEqual(push.returncode, 0, msg=push.stderr)

            # Also verify post-merge inconclusive blocks push with inconclusive status.
            work2, _ = init_repo_with_bare(base / "sub")
            install_bundled_hooks(work2)
            subprocess.run(["git", "checkout", "-b", "feat/m"], cwd=work2, check=True, capture_output=True)
            (work2 / "f.py").write_text("a = 1\n", encoding="utf-8")
            c2 = work2 / "canvas-trace" / "knowledge" / "canvases" / "2026-12-15_m.md"
            c2.parent.mkdir(parents=True, exist_ok=True)
            c2.write_text(template, encoding="utf-8")
            subprocess.run(["git", "add", "f.py", str(c2)], cwd=work2, check=True)
            subprocess.run(["git", "commit", "-m", "feat: m"], cwd=work2, env=ok_env, check=True, capture_output=True)
            subprocess.run(["git", "push", "-u", "origin", "feat/m"], cwd=work2, env=ok_env, check=True, capture_output=True)
            subprocess.run(["git", "checkout", "main"], cwd=work2, check=True, capture_output=True)
            (work2 / "m2.py").write_text("m = 2\n", encoding="utf-8")
            subprocess.run(["git", "add", "m2.py"], cwd=work2, check=True)
            subprocess.run(["git", "commit", "--no-verify", "-m", "m2"], cwd=work2, env=ok_env, check=True, capture_output=True)
            subprocess.run(["git", "push", "--no-verify", "origin", "main"], cwd=work2, env=ok_env, check=True, capture_output=True)
            subprocess.run(["git", "checkout", "feat/m"], cwd=work2, check=True, capture_output=True)
            subprocess.run(["git", "merge", "--no-edit", "origin/main"], cwd=work2, env=inconclusive_env, check=True, capture_output=True)
            merge_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work2, text=True).strip()
            with contextlib.chdir(work2):
                merge_rec = json.loads(canonical_review.result_path(merge_sha).read_text(encoding="utf-8"))
            self.assertEqual(merge_rec["status"], "inconclusive")
            push2 = subprocess.run(["git", "push", "origin", "feat/m"], cwd=work2, env=inconclusive_env, capture_output=True, text=True)
            self.assertNotEqual(push2.returncode, 0)
            self.assertIn("판단이 보류되었습니다", push2.stderr)

    def test_post_merge_skips_fast_forward_and_squash_merges(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            work, _ = init_repo_with_bare(base)
            install_bundled_hooks(work)
            log_file = base / "review-cli.log"
            env = create_mock_review_clis(base / "bin", log_file, review_mode="no_update")

            # Create commit on branch without running hooks.
            subprocess.run(["git", "checkout", "-b", "topic"], cwd=work, check=True, capture_output=True)
            (work / "topic.py").write_text("t = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "topic.py"], cwd=work, check=True)
            subprocess.run(["git", "commit", "--no-verify", "-m", "topic"], cwd=work, env=env, check=True, capture_output=True)
            log_file.unlink(missing_ok=True)

            # Fast-forward merge into main -> post-merge must NOT invoke agy.
            subprocess.run(["git", "checkout", "main"], cwd=work, check=True, capture_output=True)
            subprocess.run(["git", "merge", "--ff-only", "topic"], cwd=work, env=env, check=True, capture_output=True)
            self.assertFalse(log_file.exists())

            # Squash merge -> post-merge receives squash_flag=1 and must NOT invoke agy.
            subprocess.run(["git", "checkout", "-b", "squash-src"], cwd=work, check=True, capture_output=True)
            (work / "sq.py").write_text("s = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "sq.py"], cwd=work, check=True)
            subprocess.run(["git", "commit", "--no-verify", "-m", "sq"], cwd=work, env=env, check=True, capture_output=True)
            log_file.unlink(missing_ok=True)

            subprocess.run(["git", "checkout", "main"], cwd=work, check=True, capture_output=True)
            subprocess.run(["git", "merge", "--squash", "squash-src"], cwd=work, env=env, check=True, capture_output=True)
            self.assertFalse(log_file.exists())

    def test_post_merge_skips_fast_forward_onto_existing_merge_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            work, _ = init_repo_with_bare(base)
            install_bundled_hooks(work)
            log_file = base / "review-cli.log"
            env = create_mock_review_clis(base / "bin", log_file, review_mode="no_update")

            # Create an existing merge commit M on branch 'other' whose 1st parent is current 'main'.
            subprocess.run(["git", "checkout", "-b", "side"], cwd=work, check=True, capture_output=True)
            (work / "side.py").write_text("s = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "side.py"], cwd=work, check=True)
            subprocess.run(["git", "commit", "--no-verify", "-m", "side"], cwd=work, env=env, check=True, capture_output=True)

            subprocess.run(["git", "checkout", "-b", "other", "main"], cwd=work, check=True, capture_output=True)
            subprocess.run(["git", "merge", "--no-ff", "--no-edit", "side"], cwd=work, env=env, check=True, capture_output=True)
            existing_merge_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip()

            # Delete any prior review file and log so we verify fast-forward does not invoke Codex at all.
            result_file = Path(
                subprocess.check_output(
                    ["git", "rev-parse", "--git-path", f"canvas-trace/canonical-update/{existing_merge_sha}.json"],
                    cwd=work, text=True,
                ).strip()
            )
            if not result_file.is_absolute():
                result_file = work / result_file
            result_file.unlink(missing_ok=True)
            log_file.unlink(missing_ok=True)

            # Fast-forward 'main' (1st parent of M) directly onto existing merge commit M.
            subprocess.run(["git", "checkout", "main"], cwd=work, check=True, capture_output=True)
            subprocess.run(["git", "merge", "--ff-only", "other"], cwd=work, env=env, check=True, capture_output=True)
            self.assertEqual(
                subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip(),
                existing_merge_sha,
            )
            self.assertFalse(log_file.exists(), "fast-forward onto an existing merge commit must not run Gemini")
            self.assertFalse(result_file.exists(), "fast-forward must not write a new review result")

    def test_conflict_resolved_merge_triggers_post_commit_and_pushes(self) -> None:
        template = extract_canvas_template()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            work, _ = init_repo_with_bare(base)
            install_bundled_hooks(work)
            log_file = base / "review-cli.log"
            env = create_mock_review_clis(base / "bin", log_file, review_mode="no_update")

            subprocess.run(["git", "checkout", "-b", "feat/conflict"], cwd=work, check=True, capture_output=True)
            (work / "shared.py").write_text("v = 'feat'\n", encoding="utf-8")
            canvas = work / "canvas-trace" / "knowledge" / "canvases" / "2026-12-10_conflict.md"
            canvas.parent.mkdir(parents=True, exist_ok=True)
            canvas.write_text(template, encoding="utf-8")
            subprocess.run(["git", "add", "shared.py", str(canvas)], cwd=work, check=True)
            subprocess.run(["git", "commit", "-m", "feat: shared"], cwd=work, env=env, check=True, capture_output=True)
            subprocess.run(["git", "push", "-u", "origin", "feat/conflict"], cwd=work, env=env, check=True, capture_output=True)

            subprocess.run(["git", "checkout", "main"], cwd=work, check=True, capture_output=True)
            (work / "shared.py").write_text("v = 'main'\n", encoding="utf-8")
            subprocess.run(["git", "add", "shared.py"], cwd=work, check=True)
            subprocess.run(["git", "commit", "--no-verify", "-m", "main shared"], cwd=work, env=env, check=True, capture_output=True)
            subprocess.run(["git", "push", "--no-verify", "origin", "main"], cwd=work, env=env, check=True, capture_output=True)

            subprocess.run(["git", "checkout", "feat/conflict"], cwd=work, check=True, capture_output=True)
            merge = subprocess.run(["git", "merge", "origin/main"], cwd=work, env=env, capture_output=True, text=True)
            self.assertNotEqual(merge.returncode, 0)

            # Resolve conflict and update canvas so pre-commit passes, then commit -> post-commit reviews merge commit.
            (work / "shared.py").write_text("v = 'resolved'\n", encoding="utf-8")
            canvas.write_text(template + "\n<!-- conflict resolved -->\n", encoding="utf-8")
            subprocess.run(["git", "add", "shared.py", str(canvas)], cwd=work, check=True)
            subprocess.run(["git", "commit", "--no-edit"], cwd=work, env=env, check=True, capture_output=True)

            push = subprocess.run(["git", "push", "origin", "feat/conflict"], cwd=work, env=env, capture_output=True, text=True)
            self.assertEqual(push.returncode, 0, msg=push.stderr)

    def test_pre_commit_allows_standalone_knowledge_index_update(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            old_cwd = os.getcwd()
            os.chdir(work)
            try:
                idx = work / canonical_review.INDEX_PATH
                idx.parent.mkdir(parents=True, exist_ok=True)
                idx.write_text("# Knowledge Index\n\n## 등록된 정본\n\n- [규칙](canonical/rule.md)\n", encoding="utf-8")
                subprocess.run(["git", "add", canonical_review.INDEX_PATH], check=True)
                self.assertEqual(pre_commit.main(), 0)
            finally:
                os.chdir(old_cwd)

    def test_glossary_only_add_and_edit_skip_canvas_and_canonical_review(self) -> None:
        path = "canvas-trace/knowledge/glossary.md"
        self.assertEqual(canonical_review.GLOSSARY_PATH, path)
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            with contextlib.chdir(work):
                glossary = work / path
                glossary.parent.mkdir(parents=True)
                for content in ("# 용어집\n", "# 용어집\n\n- 명세\n"):
                    with self.subTest(content=content):
                        glossary.write_text(content, encoding="utf-8")
                        subprocess.run(["git", "add", path], check=True)
                        self.assertEqual(pre_commit.main(), 0)
                        subprocess.run(["git", "commit", "-m", "용어집 갱신"], check=True, capture_output=True)
                        self.assertFalse(canonical_review.needs_review("HEAD"))

    def test_initial_index_template_matches_setup_skill(self) -> None:
        skill = SOURCE_DIR.parents[1] / "SKILL.md"
        match = re.search(r"```markdown\n(# Knowledge Index\n.*?)```", skill.read_text(encoding="utf-8"), re.DOTALL)
        self.assertIsNotNone(match)
        self.assertEqual(canonical_commit.INITIAL_INDEX_TEMPLATE, match.group(1))
        self.assertIn("- 용어집: `canvas-trace/knowledge/glossary.md` (첫 용어 확정 시 생성)", match.group(1))

    def test_post_commit_rejects_entire_proposal_containing_glossary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            with contextlib.chdir(work):
                source = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                canonical_path = f"{canonical_review.CANONICAL_PATH}rule.md"
                glossary_path = canonical_review.GLOSSARY_PATH
                content = "---\ntype: Canonical\ntitle: 규칙\ndescription: 설명\n---\n\n본문\n"
                proposal = json.dumps({
                    "reason": "정본과 용어집 갱신",
                    "files": {canonical_path: content, glossary_path: content},
                })

                run_cli = Mock(return_value=f"UPDATE_NEEDED\n{proposal}")
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(post_commit.review_commit(source, run_cli=run_cli), 1)
                result = json.loads(canonical_review.result_path(source).read_text(encoding="utf-8"))
                self.assertEqual(result["status"], "failed")
                self.assertIn(f"정본 Markdown 파일만 수정할 수 있습니다: {glossary_path}", result["reason"])
                for path in (canonical_path, glossary_path, canonical_review.INDEX_PATH):
                    self.assertFalse((work / path).exists(), path)
                self.assertEqual(subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(), source)
                self.assertEqual(subprocess.check_output(["git", "status", "--porcelain"], text=True), "")

    def test_canonical_commit_validates_okf_and_auto_registers_index_without_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            old_cwd = os.getcwd()
            os.chdir(work)
            try:
                idx = work / canonical_review.INDEX_PATH
                idx.parent.mkdir(parents=True, exist_ok=True)
                idx.write_text(
                    "# Knowledge Index\n\n사용자 메모 보존.\n\n## 등록된 정본\n\n"
                    "- 아직 등록된 정본이 없다. 정본 문서가 추가되면 이 목록에 상대 경로 링크를 연결한다.\n",
                    encoding="utf-8",
                )
                subprocess.run(["git", "add", canonical_review.INDEX_PATH], check=True)
                subprocess.run(["git", "commit", "-m", "chore: add index"], check=True, capture_output=True)

                subprocess.run(["git", "checkout", "-b", "feat/okf"], check=True, capture_output=True)
                (work / "greeting.py").write_text("x = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "greeting.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: greeting"], check=True, capture_output=True)
                source_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

                # 1. Invalid OKF (missing type: Canonical) must fail and record failed status
                bad_proposal = json.dumps({
                    "reason": "정본 추가",
                    "files": {"canvas-trace/knowledge/canonical/greeting.md": "# No frontmatter\nbody\n"},
                })
                rc_bad = post_commit.main([], run_cli=lambda prompt, timeout=128: f"UPDATE_NEEDED\n{bad_proposal}")
                self.assertEqual(rc_bad, 1)
                bad_rec = json.loads(canonical_review.result_path(source_sha).read_text(encoding="utf-8"))
                self.assertEqual(bad_rec["status"], "failed")
                self.assertIn("YAML frontmatter", bad_rec["reason"])
                self.assertFalse((work / "canvas-trace/knowledge/canonical/greeting.md").exists())

                # 2. Retry with valid OKF succeeds, commits canonical + updates index.md preserving user note
                valid_doc = (
                    "---\n"
                    "type: Canonical\n"
                    "title: 한국어 인사 형식\n"
                    "description: 공백 정리 및 기본 호칭 기준을 정한다.\n"
                    "---\n\n"
                    "빈 이름에는 기본 호칭 손님을 사용한다.\n"
                )
                good_proposal = json.dumps({
                    "reason": "인사 기준 반영",
                    "files": {"canvas-trace/knowledge/canonical/greeting.md": valid_doc},
                })
                rc_ok = post_commit.main(["--retry", source_sha], run_cli=lambda prompt, timeout=128: f"UPDATE_NEEDED\n{good_proposal}")
                self.assertEqual(rc_ok, 0)
                ok_rec = json.loads(canonical_review.result_path(source_sha).read_text(encoding="utf-8"))
                self.assertEqual(ok_rec["status"], "updated")

                index_text = idx.read_text(encoding="utf-8")
                self.assertIn("사용자 메모 보존.", index_text)
                self.assertNotIn("아직 등록된 정본이 없다.", index_text)
                self.assertEqual(index_text.count("(canonical/greeting.md)"), 1)
                self.assertIn("- [한국어 인사 형식](canonical/greeting.md)", index_text)

                # 3. Updating the same canonical doc again must NOT duplicate the index link
                (work / "greeting.py").write_text("x = 2\n", encoding="utf-8")
                subprocess.run(["git", "add", "greeting.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: greeting v2"], check=True, capture_output=True)
                good_proposal_v2 = json.dumps({
                    "reason": "인사 기준 보강",
                    "files": {"canvas-trace/knowledge/canonical/greeting.md": valid_doc + "\n공백도 제거한다.\n"},
                })
                rc_ok2 = post_commit.main([], run_cli=lambda prompt, timeout=128: f"UPDATE_NEEDED\n{good_proposal_v2}")
                self.assertEqual(rc_ok2, 0)
                self.assertEqual(idx.read_text(encoding="utf-8").count("(canonical/greeting.md)"), 1)
            finally:
                os.chdir(old_cwd)

    def test_canonical_commit_creates_missing_index_escapes_links_and_keeps_atomic_on_encode_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            old_cwd = os.getcwd()
            os.chdir(work)
            try:
                subprocess.run(["git", "checkout", "-b", "feat/edge"], check=True, capture_output=True)
                (work / "edge.py").write_text("x = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "edge.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: edge"], check=True, capture_output=True)
                source_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

                # 1. Second file has invalid UTF-8 surrogate -> must fail BEFORE writing first file or index
                doc1 = "---\ntype: Canonical\ntitle: 정상 문서\ndescription: 설명\n---\n\n본문\n"
                doc2_bad = "---\ntype: Canonical\ntitle: 깨진 문서\ndescription: 설명\n---\n\n본문 \ud800\n"
                bad_proposal = json.dumps({
                    "reason": "인코딩 오류 시험",
                    "files": {
                        "canvas-trace/knowledge/canonical/first.md": doc1,
                        "canvas-trace/knowledge/canonical/second.md": doc2_bad,
                    },
                })
                rc_fail = post_commit.main([], run_cli=lambda prompt, timeout=128: f"UPDATE_NEEDED\n{bad_proposal}")
                self.assertEqual(rc_fail, 1)
                self.assertFalse((work / "canvas-trace/knowledge/canonical/first.md").exists())
                self.assertFalse((work / "canvas-trace/knowledge/canonical/second.md").exists())
                self.assertFalse((work / canonical_review.INDEX_PATH).exists())

                # 2. Missing index.md is auto-created and space / bracket characters in title & filename are escaped
                special_doc = (
                    "---\n"
                    "type: Canonical\n"
                    "title: 규칙 [v1]\n"
                    "description: 공백 경로 및 대괄호 제목 테스트\n"
                    "---\n\n"
                    "본문 내용\n"
                )
                good_proposal = json.dumps({
                    "reason": "신규 인덱스 자동 생성 확인",
                    "files": {"canvas-trace/knowledge/canonical/my rule.md": special_doc},
                })
                rc_ok = post_commit.main(["--retry", source_sha], run_cli=lambda prompt, timeout=128: f"UPDATE_NEEDED\n{good_proposal}")
                self.assertEqual(rc_ok, 0)
                idx = work / canonical_review.INDEX_PATH
                self.assertTrue(idx.is_file())
                self.assertIn(r"- [규칙 \[v1\]](canonical/my%20rule.md)", idx.read_text(encoding="utf-8"))
            finally:
                os.chdir(old_cwd)

    def test_canonical_commit_preserves_hardlink_targets_ignores_code_fences_and_quotes_hash_query(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            work, _ = init_repo_with_bare(base)
            old_cwd = os.getcwd()
            os.chdir(work)
            try:
                canonical_dir = work / "canvas-trace/knowledge/canonical"
                canonical_dir.mkdir(parents=True, exist_ok=True)
                tracked_doc = canonical_dir / "shared.md"
                tracked_doc.write_text(
                    "---\ntype: Canonical\ntitle: 기존 정본\ndescription: 기존 설명\n---\n\n원본 내용\n",
                    encoding="utf-8",
                )
                idx = work / canonical_review.INDEX_PATH
                idx.write_text(
                    "# Knowledge Index\n\n"
                    "```markdown\n"
                    "- [예시](canonical/a#b?.md)\n"
                    "```\n\n"
                    "## 등록된 정본\n\n"
                    "- [기존 정본](canonical/shared.md)\n",
                    encoding="utf-8",
                )
                subprocess.run(["git", "add", str(tracked_doc), str(idx)], check=True)
                subprocess.run(["git", "commit", "-m", "chore: seed canonical and index"], check=True, capture_output=True)

                # Hardlink outside repo to both tracked canonical doc and index.md
                outside_doc = base / "outside-shared.md"
                outside_idx = base / "outside-index.md"
                os.link(tracked_doc, outside_doc)
                os.link(idx, outside_idx)
                orig_outside_doc = outside_doc.read_text(encoding="utf-8")
                orig_outside_idx = outside_idx.read_text(encoding="utf-8")

                subprocess.run(["git", "checkout", "-b", "feat/hardlink"], check=True, capture_output=True)
                (work / "work.py").write_text("v = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "work.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: work"], check=True, capture_output=True)

                updated_shared = "---\ntype: Canonical\ntitle: 기존 정본\ndescription: 갱신 설명\n---\n\n새 내용\n"
                special_doc = "---\ntype: Canonical\ntitle: 특수 경로\ndescription: 해시와 물음표\n---\n\n내용\n"
                proposal = json.dumps({
                    "reason": "하드링크·코드블록·특수문자 검증",
                    "files": {
                        "canvas-trace/knowledge/canonical/shared.md": updated_shared,
                        "canvas-trace/knowledge/canonical/a#b?.md": special_doc,
                    },
                })
                rc = post_commit.main([], run_cli=lambda prompt, timeout=128: f"UPDATE_NEEDED\n{proposal}")
                self.assertEqual(rc, 0)

                # Hardlink targets outside repo must remain completely untouched
                self.assertEqual(outside_doc.read_text(encoding="utf-8"), orig_outside_doc)
                self.assertEqual(outside_idx.read_text(encoding="utf-8"), orig_outside_idx)
                self.assertIn("새 내용", tracked_doc.read_text(encoding="utf-8"))

                # Code fence example preserved AND real percent-encoded link added
                idx_text = idx.read_text(encoding="utf-8")
                self.assertIn("```markdown\n- [예시](canonical/a#b?.md)\n```", idx_text)
                self.assertIn("- [특수 경로](canonical/a%23b%3F.md)", idx_text)

                # Re-updating a#b?.md must not duplicate the encoded link
                (work / "work.py").write_text("v = 2\n", encoding="utf-8")
                subprocess.run(["git", "add", "work.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: work v2"], check=True, capture_output=True)
                proposal_v2 = json.dumps({
                    "reason": "특수 경로 재갱신",
                    "files": {"canvas-trace/knowledge/canonical/a#b?.md": special_doc + "\n추가\n"},
                })
                rc2 = post_commit.main([], run_cli=lambda prompt, timeout=128: f"UPDATE_NEEDED\n{proposal_v2}")
                self.assertEqual(rc2, 0)
                self.assertEqual(idx.read_text(encoding="utf-8").count("(canonical/a%23b%3F.md)"), 1)
            finally:
                os.chdir(old_cwd)

    def test_updated_index_handles_fenced_placeholders_commented_headings_unclosed_blocks_and_fragments(self) -> None:
        # 1. Placeholder inside fenced code block is preserved
        with_fenced_placeholder = "## 등록된 정본\n~~~\n- 아직 등록된 정본이 없다. 예시\n~~~\n"
        updated = canonical_commit._updated_index_content(with_fenced_placeholder, [("canonical/a.md", "정본")])
        assert updated is not None
        self.assertIn("~~~\n- 아직 등록된 정본이 없다. 예시\n~~~", updated)
        self.assertIn("- [정본](canonical/a.md)", updated)

        # 2. Heading inside HTML comment is ignored; new section is appended outside comment
        with_commented_heading = "<!--\n## 등록된 정본\n## 예시\n-->\n"
        updated_comment = canonical_commit._updated_index_content(with_commented_heading, [("canonical/a.md", "정본")])
        assert updated_comment is not None
        self.assertTrue(updated_comment.startswith("<!--\n## 등록된 정본\n## 예시\n-->\n"))
        self.assertTrue(updated_comment.rstrip().endswith("## 등록된 정본\n\n- [정본](canonical/a.md)"))

        # 3. Unclosed fence or HTML comment raises clear ValueError instead of inserting hidden link
        with self.assertRaises(ValueError):
            canonical_commit._updated_index_content("## 등록된 정본\n~~~\n예시\n", [("canonical/a.md", "정본")])
        with self.assertRaises(ValueError):
            canonical_commit._updated_index_content("## 등록된 정본\n<!-- unclosed\n", [("canonical/a.md", "정본")])

        # 4. Raw URL fragment (canonical/a#b?.md -> path canonical/a) does not collide with file canonical/a#b?.md
        with_fragment = "## 등록된 정본\n\n- [다른 파일의 앵커](canonical/a#b?.md)\n"
        updated_fragment = canonical_commit._updated_index_content(with_fragment, [("canonical/a#b?.md", "정본")])
        assert updated_fragment is not None
        self.assertIn("- [다른 파일의 앵커](canonical/a#b?.md)", updated_fragment)
        self.assertIn("- [정본](canonical/a%23b%3F.md)", updated_fragment)

        # 5. Inline code containing `<!--`, comment ending on same line as `-->## 기타`, and malformed external URL
        with_inline_code = "## 등록된 정본\n\n설명에서 `<!--` 표기를 사용한다.\n"
        updated_inline = canonical_commit._updated_index_content(with_inline_code, [("canonical/a.md", "정본")])
        assert updated_inline is not None
        self.assertIn("설명에서 `<!--` 표기를 사용한다.", updated_inline)
        self.assertIn("- [정본](canonical/a.md)", updated_inline)

        with_comment_heading = "## 등록된 정본\n\n<!-- 메모\n-->## 기타\n"
        updated_cm = canonical_commit._updated_index_content(with_comment_heading, [("canonical/a.md", "정본")])
        assert updated_cm is not None
        self.assertTrue(updated_cm.rstrip().endswith("-->## 기타\n- [정본](canonical/a.md)"))

        with_malformed_url = "## 등록된 정본\n\n- [외부](http://[invalid)\n"
        updated_bad_url = canonical_commit._updated_index_content(with_malformed_url, [("canonical/a.md", "정본")])
        assert updated_bad_url is not None
        self.assertIn("- [외부](http://[invalid)", updated_bad_url)
        self.assertIn("- [정본](canonical/a.md)", updated_bad_url)

        # 6. Multiline inline code, backslash-escaped `<!--`, and heading with trailing closed HTML comment
        with_multiline_code = "## 등록된 정본\n\n설명에서 `HTML\n<!--` 표기를 사용한다.\n"
        updated_ml = canonical_commit._updated_index_content(with_multiline_code, [("canonical/a.md", "정본")])
        assert updated_ml is not None
        self.assertIn("- [정본](canonical/a.md)", updated_ml)

        with_escaped_comment = "## 등록된 정본\n\n설명에서 \\<!-- 표기를 사용한다.\n"
        updated_esc = canonical_commit._updated_index_content(with_escaped_comment, [("canonical/a.md", "정본")])
        assert updated_esc is not None
        self.assertIn("- [정본](canonical/a.md)", updated_esc)

        with_trailing_heading_comment = "## 등록된 정본 <!-- 정본 목록 -->\n\n- 아직 등록된 정본이 없다.\n"
        updated_thc = canonical_commit._updated_index_content(
            with_trailing_heading_comment, [("canonical/a.md", "정본")]
        )
        assert updated_thc is not None
        self.assertEqual(updated_thc.count("## 등록된 정본"), 1)
        self.assertNotIn("아직 등록된 정본이 없다.", updated_thc)
        self.assertIn("- [정본](canonical/a.md)", updated_thc)

    def test_cli_chatgpt_builds_disabled_skills_config_with_symlinks(self) -> None:
        import tomllib

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            real_skill_dir = base / "real-skills" / '한글 😀 "quote"'
            real_skill_dir.mkdir(parents=True)
            real_skill = real_skill_dir / "SKILL.md"
            real_skill.write_text("# code-review\n", encoding="utf-8")

            fake_home = base / "home"
            agents_skills = fake_home / ".agents" / "skills"
            agents_skills.mkdir(parents=True)
            link_dir = agents_skills / "code-review"
            link_dir.symlink_to(real_skill_dir)

            # Empty case omits -c
            self.assertEqual(cli_chatgpt.build_command([]), [
                "codex", "-a", "never", "exec", "--sandbox", "read-only", "--ephemeral", "--color", "never", "-",
            ])

            old_home = os.environ.get("HOME")
            old_codex_home = os.environ.get("CODEX_HOME")
            os.environ["HOME"] = str(fake_home)
            os.environ["CODEX_HOME"] = str(fake_home / ".codex")
            try:
                cmd = cli_chatgpt.build_command()
                self.assertIn("-c", cmd)
                cfg = cmd[cmd.index("-c") + 1]
                self.assertTrue(cfg.startswith("skills.config=["))
                parsed = tomllib.loads(cfg)
                paths = [entry["path"] for entry in parsed["skills"]["config"]]
                self.assertIn(str(link_dir / "SKILL.md"), paths)
                self.assertIn(str(real_skill.resolve()), paths)
                self.assertTrue(all(entry["enabled"] is False for entry in parsed["skills"]["config"]))
            finally:
                if old_home is None:
                    os.environ.pop("HOME", None)
                else:
                    os.environ["HOME"] = old_home
                if old_codex_home is None:
                    os.environ.pop("CODEX_HOME", None)
                else:
                    os.environ["CODEX_HOME"] = old_codex_home

    def test_tool_only_changes_bypass_hooks_while_mixed_and_canvas_commits_still_trigger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, bare = init_repo_with_bare(Path(tmp))
            subprocess.run(["git", "checkout", "-b", "maintenance/update-tool"], cwd=work, check=True, capture_output=True)

            # 1. Tool-only change passes pre-commit, needs_review=False, post-commit/pre-push skip CLI
            tool_dir = work / "canvas-trace" / "hooks"
            tool_dir.mkdir(parents=True, exist_ok=True)
            (work / "canvas-trace" / "WORKFLOW.md").write_text("# updated workflow\n", encoding="utf-8")
            (tool_dir / "pre_push.py").write_text("# updated hook\n", encoding="utf-8")
            (work / "canvas-trace" / "install-state.json").write_text('{"version": "1"}\n', encoding="utf-8")
            subprocess.run(["git", "add", "canvas-trace"], cwd=work, check=True)

            old_cwd = os.getcwd()
            os.chdir(work)
            try:
                self.assertEqual(pre_commit.main(), 0)
                subprocess.run(["git", "commit", "-m", "chore: update canvas-trace tool"], cwd=work, check=True, capture_output=True)
                tool_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip()
                self.assertFalse(canonical_review.needs_review(tool_sha))

                post_cli = Mock(side_effect=AssertionError("post-commit CLI must not run for tool-only commit"))
                self.assertEqual(post_commit.process_commit(tool_sha, run_cli=post_cli), 0)
                post_cli.assert_not_called()

                push_cli = Mock(side_effect=AssertionError("pre-push CLI must not run for tool-only diff"))
                stdin_data = f"refs/heads/maintenance/update-tool {tool_sha} refs/heads/maintenance/update-tool {'0' * 40}\n"
                with (
                    patch.object(sys, "stdin", io.StringIO(stdin_data)),
                    patch.object(sys, "argv", ["pre-push", "origin", str(bare)]),
                ):
                    self.assertEqual(pre_push.main(run_validation=push_cli), 0)
                push_cli.assert_not_called()

                # 2. Mixed commit (tool + project code) still requires canvas in pre-commit
                (work / "canvas-trace" / "WORKFLOW.md").write_text("# updated again\n", encoding="utf-8")
                (work / "app.py").write_text("print('hi')\n", encoding="utf-8")
                subprocess.run(["git", "add", "canvas-trace/WORKFLOW.md", "app.py"], cwd=work, check=True)
                self.assertEqual(pre_commit.main(), 1)

                # Adding valid canvas allows commit, and needs_review + pre-push validation run
                canvas_path = work / "canvas-trace" / "knowledge" / "canvases" / "2026-12-20_mixed.md"
                canvas_path.parent.mkdir(parents=True, exist_ok=True)
                canvas_path.write_text(extract_canvas_template(), encoding="utf-8")
                subprocess.run(["git", "add", str(canvas_path)], cwd=work, check=True)
                self.assertEqual(pre_commit.main(), 0)
                subprocess.run(["git", "commit", "-m", "feat: mixed change"], cwd=work, check=True, capture_output=True)
                mixed_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip()
                self.assertTrue(canonical_review.needs_review(mixed_sha))

                post_cli_mixed = Mock(return_value="NO_UPDATE\n테스트 확인")
                self.assertEqual(post_commit.process_commit(mixed_sha, run_cli=post_cli_mixed), 0)
                post_cli_mixed.assert_called_once()
                self.assertIn("도구 파일 변경은 대상 프로젝트의 정본·명세 검토 대상에서 제외해", post_cli_mixed.call_args.args[0])

                push_cli_mixed = Mock(return_value="PASS\n일치 확인")
                stdin_mixed = f"refs/heads/maintenance/update-tool {mixed_sha} refs/heads/maintenance/update-tool {'0' * 40}\n"
                with (
                    patch.object(sys, "stdin", io.StringIO(stdin_mixed)),
                    patch.object(sys, "argv", ["pre-push", "origin", str(bare)]),
                ):
                    self.assertEqual(pre_push.main(run_validation=push_cli_mixed), 0)
                push_cli_mixed.assert_called_once()

                # 3. Canvas-only commit under canvas-trace/knowledge/canvases/ still triggers needs_review
                canvas_path.write_text(extract_canvas_template() + "\n", encoding="utf-8")
                subprocess.run(["git", "add", str(canvas_path)], cwd=work, check=True)
                subprocess.run(["git", "commit", "-m", "docs: update canvas"], cwd=work, check=True, capture_output=True)
                canvas_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip()
                self.assertTrue(canonical_review.needs_review(canvas_sha))

                # 4. Renaming a project file into canvas-trace/ must NOT bypass pre-push validation (--no-renames)
                subprocess.run(["git", "checkout", "-b", "feat/rename-check", "main"], cwd=work, check=True, capture_output=True)
                (work / "service.py").write_text("VALUE = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "service.py"], cwd=work, check=True)
                subprocess.run(["git", "commit", "-m", "add service"], cwd=work, check=True, capture_output=True)
                subprocess.run(["git", "push", "-u", "origin", "feat/rename-check"], cwd=work, check=True, capture_output=True)
                rename_base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip()
                (work / "canvas-trace" / "hooks").mkdir(parents=True, exist_ok=True)
                subprocess.run(["git", "mv", "service.py", "canvas-trace/hooks/service.py"], cwd=work, check=True)
                subprocess.run(["git", "commit", "-m", "move service into tool dir"], cwd=work, check=True, capture_output=True)
                rename_head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip()
                self.assertFalse(pre_push._is_tool_only_diff(rename_base, rename_head))

                # 5. Multi-ref push: tool-only ref does not skip validation for subsequent product ref
                multi_cli = Mock(return_value="PASS\n일치 확인")
                stdin_multi = (
                    f"refs/heads/maintenance/update-tool {tool_sha} refs/heads/maintenance/update-tool {'0' * 40}\n"
                    f"refs/heads/maintenance/update-tool {mixed_sha} refs/heads/maintenance/update-tool {'0' * 40}\n"
                )
                with (
                    patch.object(sys, "stdin", io.StringIO(stdin_multi)),
                    patch.object(sys, "argv", ["pre-push", "origin", str(bare)]),
                ):
                    self.assertEqual(pre_push.main(run_validation=multi_cli), 0)
                multi_cli.assert_called_once_with(
                    subprocess.check_output(["git", "rev-parse", "main"], cwd=work, text=True).strip(),
                    mixed_sha,
                )

                # 6. _is_tool_only_diff git failure returns 1 cleanly with stderr message
                err_diff = io.StringIO()
                with (
                    contextlib.redirect_stderr(err_diff),
                    patch.object(pre_push, "_is_tool_only_diff", side_effect=subprocess.CalledProcessError(128, ["git", "diff"])),
                    patch.object(sys, "stdin", io.StringIO(stdin_data)),
                    patch.object(sys, "argv", ["pre-push", "origin", str(bare)]),
                ):
                    self.assertEqual(pre_push.main(run_validation=push_cli), 1)
                self.assertIn("변경 파일 목록을 확인하지 못했습니다", err_diff.getvalue())
            finally:
                os.chdir(old_cwd)

    def test_installed_shell_hooks_e2e_tool_only_skip_review_clis(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            work, _bare = init_repo_with_bare(base)
            install_bundled_hooks(work)
            log_file = base / "cli.log"
            env = create_mock_review_clis(base / "bin", log_file)

            # Real git commit, merge, and push for tool-only changes skip agy and codex
            subprocess.run(["git", "checkout", "-b", "maintenance/e2e"], cwd=work, check=True, capture_output=True)
            (work / "canvas-trace" / "WORKFLOW.md").write_text("# workflow v2\n", encoding="utf-8")
            subprocess.run(["git", "add", "canvas-trace/WORKFLOW.md"], cwd=work, check=True)
            subprocess.run(["git", "commit", "-m", "chore: tool update"], cwd=work, env=env, check=True, capture_output=True)
            subprocess.run(["git", "push", "-u", "origin", "maintenance/e2e"], cwd=work, env=env, check=True, capture_output=True)
            self.assertFalse(log_file.exists())

            # Tool-only non-ff merge also skips post-merge review CLI
            subprocess.run(["git", "checkout", "-b", "maintenance/e2e-side", "main"], cwd=work, check=True, capture_output=True)
            (work / "canvas-trace" / "install-state.json").write_text('{"v": 2}\n', encoding="utf-8")
            subprocess.run(["git", "add", "canvas-trace/install-state.json"], cwd=work, check=True)
            subprocess.run(["git", "commit", "-m", "chore: state file"], cwd=work, env=env, check=True, capture_output=True)
            subprocess.run(["git", "checkout", "maintenance/e2e"], cwd=work, check=True, capture_output=True)
            subprocess.run(["git", "merge", "--no-ff", "maintenance/e2e-side", "-m", "merge tool state"], cwd=work, env=env, check=True, capture_output=True)
            self.assertFalse(log_file.exists())

    def test_post_commit_skips_cli_after_incomplete_ancestor_and_reports_oldest_on_pre_push(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            with contextlib.chdir(work):
                base_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                subprocess.run(["git", "checkout", "-b", "feat/skip"], check=True, capture_output=True)

                # Commit A fails canonical review
                (work / "app.py").write_text("v = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: commit A"], check=True, capture_output=True)
                sha_a = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                canonical_review.save_result(sha_a, "failed", "타임아웃 실패")

                # Follow-up commit B skips CLI and does not create canonical commit
                (work / "app.py").write_text("v = 2\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: commit B"], check=True, capture_output=True)
                sha_b = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

                run_cli = Mock(return_value="NO_UPDATE\n갱신 불필요")
                stderr_b = io.StringIO()
                with contextlib.redirect_stderr(stderr_b):
                    rc_b = post_commit.main([], run_cli=run_cli)
                self.assertEqual(rc_b, 1)
                run_cli.assert_not_called()
                self.assertEqual(subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(), sha_b)
                self.assertIn(f"앞선 커밋 {sha_a}의 정본 검토가 완료되지 않아(failed)", stderr_b.getvalue())
                self.assertIn("옛 자동 정본 커밋은 제외하고 후속 커밋을 다시 적용·검증", stderr_b.getvalue())
                rec_b = json.loads(canonical_review.result_path(sha_b).read_text(encoding="utf-8"))
                self.assertEqual(rec_b["status"], "failed")
                self.assertEqual(rec_b["blocked_by"], sha_a)

                # Intermediate non-review commit M + chained source commit C still point to root blocker A
                (work / "README.md").write_text("# readme\n", encoding="utf-8")
                subprocess.run(["git", "add", "README.md"], check=True)
                subprocess.run(["git", "commit", "-m", "docs: readme"], check=True, capture_output=True)
                (work / "app.py").write_text("v = 3\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: commit C"], check=True, capture_output=True)
                sha_c = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

                stderr_c = io.StringIO()
                with contextlib.redirect_stderr(stderr_c):
                    rc_c = post_commit.main([], run_cli=run_cli)
                self.assertEqual(rc_c, 1)
                run_cli.assert_not_called()
                self.assertIn(f"앞선 커밋 {sha_a}의 정본 검토가 완료되지 않아(failed)", stderr_c.getvalue())
                rec_c = json.loads(canonical_review.result_path(sha_c).read_text(encoding="utf-8"))
                self.assertEqual(rec_c["blocked_by"], sha_a)

                # pre-push review_problem reports oldest failed commit A first, not B or C
                problem = canonical_review.review_problem(base_sha, sha_c, "0" * 40)
                assert problem is not None
                self.assertTrue(problem.startswith(f"{sha_a}:"), msg=problem)
                self.assertIn(f"--retry {sha_a}", problem)

                # Even when A is already the remote tip (excluded by ^remote_sha), B's blocked_by traces back to A
                problem_remote_a = canonical_review.review_problem(base_sha, sha_b, sha_a)
                assert problem_remote_a is not None
                self.assertTrue(problem_remote_a.startswith(f"{sha_a}:"), msg=problem_remote_a)
                self.assertIn(f"--retry {sha_a}", problem_remote_a)

                # Rewinding to A, recovering A via --retry (creating A-정본), then cherry-picking B runs CLI normally
                canonical_doc = (
                    "---\ntype: Canonical\ntitle: 복구 명세\ndescription: 복구 후 재적용 테스트\n---\n\n"
                    "- 명세 기준.\n"
                )
                proposal = json.dumps({
                    "reason": "복구 시 정본 반영",
                    "files": {"canvas-trace/knowledge/canonical/recovery.md": canonical_doc},
                })
                subprocess.run(["git", "reset", "--hard", sha_a], check=True, capture_output=True)
                rc_retry_a = post_commit.main(
                    ["--retry", sha_a],
                    run_cli=lambda prompt, timeout=128: f"UPDATE_NEEDED\n{proposal}",
                )
                self.assertEqual(rc_retry_a, 0)

                subprocess.run(["git", "cherry-pick", sha_b], check=True, capture_output=True)
                sha_b_reapplied = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                self.assertNotEqual(sha_b_reapplied, sha_b)
                rc_b_reapplied = post_commit.main([], run_cli=run_cli)
                self.assertEqual(rc_b_reapplied, 0)
                self.assertEqual(run_cli.call_count, 1)
                self.assertIsNone(canonical_review.review_problem(base_sha, sha_b_reapplied, "0" * 40))

                # If A was recovered to no_update while B kept its SHA with blocked_by=A, review_problem points to B and --retry B succeeds
                subprocess.run(["git", "reset", "--hard", sha_b], check=True, capture_output=True)
                canonical_review.save_result(sha_a, "no_update", "갱신 불필요")
                problem_after_a_ok = canonical_review.review_problem(base_sha, sha_b, sha_a)
                assert problem_after_a_ok is not None
                self.assertTrue(problem_after_a_ok.startswith(f"{sha_b}:"), msg=problem_after_a_ok)
                rc_retry_b = post_commit.main(["--retry", sha_b], run_cli=run_cli)
                self.assertEqual(rc_retry_b, 0)
                self.assertEqual(run_cli.call_count, 2)

                # Amending a failed HEAD commit replaces A (parent is main) and is NOT blocked by old A
                subprocess.run(["git", "reset", "--hard", sha_a], check=True, capture_output=True)
                canonical_review.save_result(sha_a, "inconclusive", "문서 모순")
                (work / "app.py").write_text("v = 11\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "--amend", "-m", "feat: commit A amended"], check=True, capture_output=True)
                rc_amended = post_commit.main([], run_cli=run_cli)
                self.assertEqual(rc_amended, 0)
                self.assertEqual(run_cli.call_count, 3)

    def test_post_commit_skips_cli_after_more_than_64_non_review_commits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            with contextlib.chdir(work):
                subprocess.run(["git", "checkout", "-b", "feat/many-docs"], check=True, capture_output=True)
                (work / "app.py").write_text("v = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: A"], check=True, capture_output=True)
                sha_a = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                canonical_review.save_result(sha_a, "failed", "초기 실패")

                for idx in range(66):
                    (work / "README.md").write_text(f"# doc {idx}\n", encoding="utf-8")
                    subprocess.run(["git", "add", "README.md"], check=True)
                    subprocess.run(["git", "commit", "-m", f"docs: {idx}"], check=True, capture_output=True)

                (work / "app.py").write_text("v = 2\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: B after 66 docs"], check=True, capture_output=True)
                sha_b = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

                run_cli = Mock(return_value="NO_UPDATE\n갱신 불필요")
                rc_b = post_commit.main([], run_cli=run_cli)
                self.assertEqual(rc_b, 1)
                run_cli.assert_not_called()
                rec_b = json.loads(canonical_review.result_path(sha_b).read_text(encoding="utf-8"))
                self.assertEqual(rec_b["blocked_by"], sha_a)

    def test_post_commit_skips_cli_on_in_progress_and_missing_canonical_ancestor(self) -> None:
        import fcntl
        from review_lock import open_review_lock, try_lock

        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            with contextlib.chdir(work):
                subprocess.run(["git", "checkout", "-b", "feat/edge"], check=True, capture_output=True)
                (work / "app.py").write_text("v = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: A"], check=True, capture_output=True)
                sha_a = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

                (work / "app.py").write_text("v = 2\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: B"], check=True, capture_output=True)
                sha_b = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

                run_cli = Mock(return_value="NO_UPDATE\n갱신 불필요")

                # 1. Ancestor A is actively locked (in_progress)
                with open_review_lock(canonical_review.result_path(sha_a)) as lock_a:
                    self.assertTrue(try_lock(lock_a, fcntl.LOCK_EX))
                    stderr_prog = io.StringIO()
                    with contextlib.redirect_stderr(stderr_prog):
                        rc_prog = post_commit.main([], run_cli=run_cli)
                self.assertEqual(rc_prog, 1)
                run_cli.assert_not_called()
                self.assertIn(f"앞선 커밋 {sha_a}의 정본 검토가 진행 중이어서", stderr_prog.getvalue())

                # 2. Ancestor A claims updated with a canonical_sha missing from current history
                base_sha = subprocess.check_output(["git", "rev-parse", "main"], text=True).strip()
                canonical_review.save_result(sha_a, "updated", "정본 갱신됨", canonical_sha="f" * 40)
                stderr_missing = io.StringIO()
                with contextlib.redirect_stderr(stderr_missing):
                    rc_missing = post_commit.main([], run_cli=run_cli)
                self.assertEqual(rc_missing, 1)
                run_cli.assert_not_called()
                self.assertIn(f"앞선 커밋 {sha_a}의 정본 커밋이 현재 브랜치 이력에 없어", stderr_missing.getvalue())
                rec_b = json.loads(canonical_review.result_path(sha_b).read_text(encoding="utf-8"))
                self.assertEqual(rec_b["blocked_by"], sha_a)

                # pre-push review_problem (even with A as remote tip) guides --retry A when canonical_sha is missing from HEAD
                problem_missing = canonical_review.review_problem(base_sha, sha_b, sha_a)
                assert problem_missing is not None
                self.assertIn(f"{sha_a}: 정본 커밋 {'f' * 40}가 현재 브랜치 이력에 없습니다.", problem_missing)
                self.assertIn(f"--retry {sha_a}", problem_missing)

                # Following the guidance: reset to A, --retry A actually re-runs CLI and recreates canonical commit, then B' succeeds
                canonical_doc = (
                    "---\ntype: Canonical\ntitle: 누락 복구 명세\ndescription: 누락 정본 재시도 복구 테스트\n---\n\n"
                    "- 명세 기준.\n"
                )
                proposal = json.dumps({
                    "reason": "누락된 정본 커밋 재생성",
                    "files": {"canvas-trace/knowledge/canonical/missing-recovery.md": canonical_doc},
                })
                subprocess.run(["git", "reset", "--hard", sha_a], check=True, capture_output=True)
                rc_retry_missing = post_commit.main(
                    ["--retry", sha_a],
                    run_cli=lambda prompt, timeout=128: f"UPDATE_NEEDED\n{proposal}",
                )
                self.assertEqual(rc_retry_missing, 0)
                recreated_rec = json.loads(canonical_review.result_path(sha_a).read_text(encoding="utf-8"))
                self.assertEqual(recreated_rec["status"], "updated")
                self.assertNotEqual(recreated_rec["canonical_sha"], "f" * 40)

                subprocess.run(["git", "cherry-pick", sha_b], check=True, capture_output=True)
                sha_b_after_recovery = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                rc_b_after = post_commit.main([], run_cli=run_cli)
                self.assertEqual(rc_b_after, 0)
                self.assertEqual(run_cli.call_count, 1)
                self.assertIsNone(canonical_review.review_problem(base_sha, sha_b_after_recovery, "0" * 40))

    def test_post_merge_skips_cli_when_either_parent_has_incomplete_canonical_review(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            work, _ = init_repo_with_bare(base)
            install_bundled_hooks(work)
            log_file = base / "cli.log"
            env = create_mock_review_clis(base / "bin", log_file, review_mode="no_update")

            with contextlib.chdir(work):
                # 1. First parent has incomplete (inconclusive) commit A
                subprocess.run(["git", "checkout", "-b", "feat/merge-p1"], check=True, capture_output=True)
                (work / "app.py").write_text("v = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "--no-verify", "-m", "feat: A"], env=env, check=True, capture_output=True)
                sha_a = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                canonical_review.save_result(sha_a, "inconclusive", "문서 근거 충돌")
                log_file.unlink(missing_ok=True)

                subprocess.run(["git", "checkout", "main"], check=True, capture_output=True)
                (work / "main_only.py").write_text("m = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "main_only.py"], check=True)
                subprocess.run(["git", "commit", "--no-verify", "-m", "chore: main update"], env=env, check=True, capture_output=True)
                log_file.unlink(missing_ok=True)
                subprocess.run(["git", "checkout", "feat/merge-p1"], check=True, capture_output=True)

                merge_p1 = subprocess.run(
                    ["git", "merge", "--no-ff", "--no-edit", "main"],
                    env=env, capture_output=True, text=True, check=True,
                )
                merge_p1_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                self.assertFalse(log_file.exists())
                self.assertIn(f"앞선 커밋 {sha_a}의 정본 검토가 완료되지 않아(inconclusive)", merge_p1.stderr)
                rec_p1 = json.loads(canonical_review.result_path(merge_p1_sha).read_text(encoding="utf-8"))
                self.assertEqual(rec_p1["status"], "failed")
                self.assertEqual(rec_p1["blocked_by"], sha_a)

                # 2. Second parent (merged branch) has incomplete commit A while first parent is clean
                subprocess.run(["git", "checkout", "-b", "feat/clean-target", "main"], check=True, capture_output=True)
                merge_p2 = subprocess.run(
                    ["git", "merge", "--no-ff", "--no-edit", sha_a],
                    env=env, capture_output=True, text=True, check=True,
                )
                merge_p2_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                self.assertFalse(log_file.exists())
                self.assertIn(f"앞선 커밋 {sha_a}의 정본 검토가 완료되지 않아(inconclusive)", merge_p2.stderr)
                rec_p2 = json.loads(canonical_review.result_path(merge_p2_sha).read_text(encoding="utf-8"))
                self.assertEqual(rec_p2["status"], "failed")
                self.assertEqual(rec_p2["blocked_by"], sha_a)

    def test_canonical_commit_message_includes_titles_reason_and_valid_source_commit_trailer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            with contextlib.chdir(work):
                subprocess.run(["git", "checkout", "-b", "feat/canonical-msg"], check=True, capture_output=True)
                (work / "app.py").write_text("v = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: login policy"], check=True, capture_output=True)
                source_sha_1 = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
                subprocess.run(["git", "config", "--local", "commit.cleanup", "strip"], check=True)

                # 1. Single canonical doc with multiline YAML title & CRLF reason
                doc_login = (
                    "---\n"
                    "type: Canonical\n"
                    "title: >-\n"
                    "  로그인\n"
                    "  정책\n"
                    "description: 로그인 기준을 정의한다.\n"
                    "---\n\n"
                    "- 로그인 정책 기준.\n"
                )
                proposal_1 = json.dumps({
                    "reason": "#123 로그인 실패 잠금 기준을 추가했다.\r\n기존 로그인 정책 문서에 반영했다.",
                    "files": {"canvas-trace/knowledge/canonical/a-login.md": doc_login},
                })
                canonical_sha_1, returned_reason = canonical_commit.commit_proposal(source_sha_1, proposal_1, root=work)
                self.assertEqual(returned_reason, "#123 로그인 실패 잠금 기준을 추가했다.\n기존 로그인 정책 문서에 반영했다.")

                subject_1 = subprocess.check_output(["git", "show", "-s", "--format=%s", canonical_sha_1], text=True).strip()
                body_1 = subprocess.check_output(["git", "show", "-s", "--format=%b", canonical_sha_1], text=True)
                raw_msg_1 = subprocess.check_output(["git", "show", "-s", "--format=%B", canonical_sha_1], text=True)
                self.assertEqual(subject_1, "정본 갱신: 로그인 정책")
                self.assertEqual(
                    body_1.strip(),
                    f"#123 로그인 실패 잠금 기준을 추가했다.\n기존 로그인 정책 문서에 반영했다.\n\nSource-Commit: {source_sha_1}",
                )
                parsed_trailers_1 = subprocess.check_output(
                    ["git", "interpret-trailers", "--parse"],
                    input=raw_msg_1,
                    text=True,
                ).splitlines()
                self.assertEqual(parsed_trailers_1, [f"Source-Commit: {source_sha_1}"])
                # Index link also uses normalized single-line title
                index_text = (work / canonical_review.INDEX_PATH).read_text(encoding="utf-8")
                self.assertIn("- [로그인 정책](canonical/a-login.md)", index_text)

                # 2. Multiple canonical docs in reverse JSON key order + unchanged file excluded
                (work / "app.py").write_text("v = 2\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: session and auth"], check=True, capture_output=True)
                source_sha_2 = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

                doc_session = (
                    "---\ntype: Canonical\ntitle: 세션 만료\ndescription: 세션 기준.\n---\n\n- 15분 만료.\n"
                )
                doc_auth = (
                    "---\ntype: Canonical\ntitle: 권한 기준\ndescription: 권한 기준.\n---\n\n- 역할 분리.\n"
                )
                # Intentionally insert keys in reverse path order (z before b) and include unchanged a-login.md
                proposal_2 = json.dumps({
                    "reason": "세션 만료와 권한 기준을 함께 반영했다.",
                    "files": {
                        "canvas-trace/knowledge/canonical/z-session.md": doc_session,
                        "canvas-trace/knowledge/canonical/b-auth.md": doc_auth,
                        "canvas-trace/knowledge/canonical/a-login.md": doc_login,
                    },
                })
                canonical_sha_2, _ = canonical_commit.commit_proposal(source_sha_2, proposal_2, root=work)
                subject_2 = subprocess.check_output(["git", "show", "-s", "--format=%s", canonical_sha_2], text=True).strip()
                # Sorted by relative path: b-auth.md (권한 기준), z-session.md (세션 만료); unchanged a-login.md excluded
                self.assertEqual(subject_2, "정본 갱신: 권한 기준, 세션 만료")
                raw_msg_2 = subprocess.check_output(["git", "show", "-s", "--format=%B", canonical_sha_2], text=True)
                parsed_trailers_2 = subprocess.check_output(
                    ["git", "interpret-trailers", "--parse"],
                    input=raw_msg_2,
                    text=True,
                ).splitlines()
                self.assertEqual(parsed_trailers_2, [f"Source-Commit: {source_sha_2}"])

                # 3. Index-only update when canonical file content is identical (even under core.autocrlf=true CRLF worktree)
                subprocess.run(["git", "config", "--local", "core.autocrlf", "true"], check=True)
                b_auth_path = work / "canvas-trace/knowledge/canonical/b-auth.md"
                b_auth_path.unlink()
                subprocess.run(["git", "checkout", "--", "canvas-trace/knowledge/canonical/b-auth.md"], check=True)
                self.assertIn(b"\r\n", b_auth_path.read_bytes())
                (work / canonical_review.INDEX_PATH).unlink()
                subprocess.run(["git", "add", "-u", canonical_review.INDEX_PATH], check=True)
                subprocess.run(["git", "commit", "-m", "chore: drop index for test"], check=True, capture_output=True)
                source_sha_3 = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

                proposal_3 = json.dumps({
                    "reason": "누락된 정본 인덱스를 복구했다.",
                    "files": {"canvas-trace/knowledge/canonical/b-auth.md": doc_auth},
                })
                canonical_sha_3, _ = canonical_commit.commit_proposal(source_sha_3, proposal_3, root=work)
                subject_3 = subprocess.check_output(["git", "show", "-s", "--format=%s", canonical_sha_3], text=True).strip()
                self.assertEqual(subject_3, "정본 갱신: 정본 인덱스")
                subprocess.run(["git", "config", "--local", "core.autocrlf", "false"], check=True)

                # 4. Same-title distinct canonical files are both listed, and '---' in reason stays trailer-safe
                (work / "app.py").write_text("v = 3\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: shared title docs"], check=True, capture_output=True)
                source_sha_4 = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

                doc_dup_1 = "---\ntype: Canonical\ntitle: 공통 규칙\ndescription: 규칙 A.\n---\n\n- A.\n"
                doc_dup_2 = "---\ntype: Canonical\ntitle: 공통 규칙\ndescription: 규칙 B.\n---\n\n- B.\n"
                proposal_4 = json.dumps({
                    "reason": "첫 문장.\n---\n둘째 문장.\n# ------------------------ >8 ------------------------\n셋째 문장.",
                    "files": {
                        "canvas-trace/knowledge/canonical/d1.md": doc_dup_1,
                        "canvas-trace/knowledge/canonical/d2.md": doc_dup_2,
                    },
                })
                canonical_sha_4, _ = canonical_commit.commit_proposal(source_sha_4, proposal_4, root=work)
                subject_4 = subprocess.check_output(["git", "show", "-s", "--format=%s", canonical_sha_4], text=True).strip()
                self.assertEqual(subject_4, "정본 갱신: 공통 규칙, 공통 규칙")
                raw_msg_4 = subprocess.check_output(["git", "show", "-s", "--format=%B", canonical_sha_4], text=True)
                self.assertIn("—", raw_msg_4.splitlines())
                self.assertIn("›8", raw_msg_4)
                parsed_trailers_4 = subprocess.check_output(
                    ["git", "interpret-trailers", "--parse"],
                    input=raw_msg_4,
                    text=True,
                ).splitlines()
                self.assertEqual(parsed_trailers_4, [f"Source-Commit: {source_sha_4}"])

                # 5. NUL and invalid UTF-8 in reason and YAML title are rejected before modifying any files
                bad_nul_proposal = json.dumps({
                    "reason": "잘못된\x00이유",
                    "files": {"canvas-trace/knowledge/canonical/c-bad.md": doc_auth},
                })
                with self.assertRaisesRegex(ValueError, "NUL"):
                    canonical_commit.commit_proposal(canonical_sha_4, bad_nul_proposal, root=work)
                self.assertFalse((work / "canvas-trace/knowledge/canonical/c-bad.md").exists())

                bad_utf8_proposal = json.dumps({
                    "reason": "잘못된 \ud800 이유",
                    "files": {"canvas-trace/knowledge/canonical/c-bad.md": doc_auth},
                })
                with self.assertRaisesRegex(ValueError, "UTF-8"):
                    canonical_commit.commit_proposal(canonical_sha_4, bad_utf8_proposal, root=work)
                self.assertFalse((work / "canvas-trace/knowledge/canonical/c-bad.md").exists())

                bad_title_utf8 = "---\ntype: Canonical\ntitle: \"제목 \\ud800\"\ndescription: 설명.\n---\n\n- 본문.\n"
                with self.assertRaisesRegex(ValueError, "UTF-8"):
                    canonical_commit.validate_canonical_content(
                        "canvas-trace/knowledge/canonical/c-bad.md",
                        bad_title_utf8,
                    )
                with self.assertRaisesRegex(ValueError, "NUL"):
                    canonical_commit.validate_canonical_content(
                        "canvas-trace/knowledge/canonical/c-bad.md",
                        "---\ntype: Canonical\ntitle: \"제목\\0\"\ndescription: 설명.\n---\n\n- 본문.\n",
                    )

    def test_post_commit_prompt_and_workflow_doc_define_commit_context_and_canonical_reason(self) -> None:
        workflow_text = WORKFLOW_DOC.read_text(encoding="utf-8")
        self.assertIn("작업 커밋 메시지 작성 기준", workflow_text)
        self.assertIn("##### 후속 작업 커밋 메시지 예시", workflow_text)
        self.assertIn("PR 병합 전 작업·검토 단위", workflow_text)
        self.assertIn("squash 병합 커밋", workflow_text)
        self.assertIn("본문 생략", workflow_text)
        self.assertIn("본문 보충(1~2문장)", workflow_text)
        self.assertIn("최초 작업 커밋", workflow_text)
        self.assertIn("후속 작업 커밋", workflow_text)
        self.assertIn("근거 참조", workflow_text)
        self.assertIn("결정 갱신", workflow_text)
        self.assertIn("정본 갱신: <제목>", workflow_text)
        self.assertIn("Source-Commit: <커밋-SHA>", workflow_text)

        captured_prompts: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            work, _ = init_repo_with_bare(Path(tmp))
            with contextlib.chdir(work):
                (work / "app.py").write_text("x = 1\n", encoding="utf-8")
                subprocess.run(["git", "add", "app.py"], check=True)
                subprocess.run(["git", "commit", "-m", "feat: prompt check"], check=True, capture_output=True)
                rc = post_commit.main(
                    [],
                    run_cli=lambda prompt, timeout=128: (captured_prompts.append(prompt) or "NO_UPDATE\n불필요"),
                )
                self.assertEqual(rc, 0)
        self.assertEqual(len(captured_prompts), 1)
        self.assertIn("1~3문장", captured_prompts[0])
        self.assertIn("자동 정본 커밋 본문에 사용되므로", captured_prompts[0])


if __name__ == "__main__":
    unittest.main()
