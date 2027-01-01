"""Review a new commit and apply a canonical proposal when needed."""

import argparse
import fcntl
import json
import subprocess
from collections.abc import Callable
import sys
sys.dont_write_bytecode = True  # 대상 저장소에 __pycache__ 생성을 막는다.

from canonical_commit import commit_proposal
from canonical_review import (
    AUTHORING_CRITERIA,
    COMMON_CRITERIA,
    is_completed_result,
    needs_review,
    repository_root,
    result_path,
    save_result,
)
from cli_gemini import run_prompt
from review_lock import open_review_lock, try_lock

REVIEW_TIMEOUT_SECONDS = 128


def review_commit(
    commit_sha: str,
    *,
    source_label: str = "post-commit",
    run_cli: Callable[..., str] = run_prompt,
    timeout: float = REVIEW_TIMEOUT_SECONDS,
) -> int:
    prompt = (
        "외부 스킬 문서를 열거나 서브에이전트에 위임하지 말고 직접 검토해.\n"
        f"커밋 {commit_sha}에 저장된 변경과 해당 커밋의 캔버스·정본·용어집(존재 시)을 읽어 "
        "정본 갱신이 필요한지 검토해. 변경 근거는 지정된 커밋에서 읽어. "
        f"{COMMON_CRITERIA} {AUTHORING_CRITERIA} "
        "파일을 수정하거나 커밋하지 마. 첫 줄에는 NO_UPDATE, UPDATE_NEEDED, INCONCLUSIVE 중 하나만 적어. "
        "NO_UPDATE 또는 INCONCLUSIVE라면 둘째 줄부터 판단 이유를 적어. "
        "UPDATE_NEEDED라면 나머지 출력은 코드 블록 없이 JSON 객체 하나만 적어. "
        '형식은 {"reason": "갱신 이유", "files": {"저장소 기준 파일 경로": "수정 후 파일 전체 내용"}}이야. '
        "reason은 자동 정본 커밋 본문에 사용되므로, 캔버스 원문이나 로컬 진단 로그를 복사하지 말고 갱신 필요성과 핵심 정본 변경을 1~3문장으로 간결하게 적어. "
        "files에는 canvas-trace/knowledge/canonical/ 아래에서 추가하거나 수정할 Markdown 파일만 넣어. "
        "(canvas-trace/knowledge/index.md는 스크립트가 자동 등록하므로 files에 넣지 마.) "
        "각 정본 파일 맨 위에는 YAML frontmatter로 type: Canonical과 비어 있지 않은 title, description을 반드시 넣고 "
        "(tags·sources는 필요할 때만 선택), 캔버스가 근거인 기준 문단·목록·표 아래에는 독립된 줄로 "
        "'근거 · [캔버스 파일명](../canvases/상대경로) (REASONS 번호·주제)' 형식을 적어. "
        "표와 근거 줄 사이에는 빈 줄을 두고, 서로 다른 결정에 근거하는 명세가 한 표에 함께 있으면 표 셀에 넣지 말고 표 아래 근거 줄에 해당 링크를 모두 유지해."
    )
    try:
        root = repository_root()
        if run_cli is run_prompt:
            report = run_prompt(prompt, timeout=timeout, cwd=root)
        else:
            report = run_cli(prompt, timeout=timeout)
    except subprocess.TimeoutExpired:
        reason = f"정본 검토 CLI 실행 제한 시간({int(timeout)}초)을 초과했습니다."
        save_result(commit_sha, "failed", reason)
        print(f"[{source_label}] {reason}", file=sys.stderr)
        return 1
    except (OSError, subprocess.CalledProcessError) as error:
        save_result(commit_sha, "failed", str(error))
        print(f"[{source_label}] Gemini CLI 검토 실패: {error}", file=sys.stderr)
        return 1
    verdict, _, explanation = report.partition("\n")
    reason = explanation.strip()
    canonical_sha = None
    if verdict == "NO_UPDATE" and reason:
        status = "no_update"
    elif verdict == "UPDATE_NEEDED" and reason:
        try:
            canonical_sha, reason = commit_proposal(commit_sha, reason, root=root)
            status = "updated"
        except (ValueError, OSError, subprocess.CalledProcessError) as error:
            status = "failed"
            reason = f"정본 커밋을 만들지 못했습니다. {error}"
    elif verdict == "INCONCLUSIVE" and reason:
        status = "inconclusive"
    else:
        status = "failed"
        reason = "Gemini CLI가 유효한 정본 검토 판정과 이유를 반환하지 않았습니다."
    save_result(commit_sha, status, reason, canonical_sha=canonical_sha)
    print(f"[{source_label}] 정본 검토 결과 ({status}): {reason}", file=sys.stderr)
    return int(status not in ("updated", "no_update"))


def _blocking_ancestor(commit_sha: str) -> tuple[str, str] | None:
    canonical_dir = result_path(commit_sha).parent
    if not canonical_dir.is_dir():
        return None
    recorded_shas = {
        entry.stem
        for entry in canonical_dir.iterdir()
        if entry.suffix in {".json", ".lock"} and entry.stem != commit_sha
    }
    if not recorded_shas:
        return None

    ordered_ancestors = [
        line
        for line in subprocess.check_output(
            ["git", "rev-list", "--reverse", commit_sha],
            text=True,
        ).splitlines()
        if line and line != commit_sha
    ]
    if not ordered_ancestors:
        return None
    ancestor_set = set(ordered_ancestors)

    fallback: tuple[str, str] | None = None
    for anc in ordered_ancestors:
        if anc not in recorded_shas:
            continue
        res_file = result_path(anc)
        lock_file = res_file.with_suffix(".lock")
        if lock_file.is_file():
            with lock_file.open("rb") as lock:
                if not try_lock(lock, fcntl.LOCK_SH):
                    return anc, "in_progress"
        if res_file.is_file():
            try:
                data = json.loads(res_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return anc, "corrupted"
            if is_completed_result(data, anc):
                if data["status"] == "updated" and data["canonical_sha"] not in ancestor_set:
                    return anc, "missing_canonical"
                continue
            status = (
                data["status"]
                if isinstance(data, dict) and isinstance(data.get("status"), str)
                else "corrupted"
            )
            if isinstance(data, dict) and isinstance(data.get("blocked_by"), str) and data["blocked_by"]:
                if fallback is None:
                    fallback = (anc, status)
                continue
            return anc, status
        if needs_review(anc):
            return anc, "missing_result"
    return fallback


def _skip_due_to_blocker(commit_sha: str, blocker_sha: str, blocker_status: str, source_label: str) -> int:
    if blocker_status == "in_progress":
        reason = f"앞선 커밋 {blocker_sha}의 정본 검토가 진행 중이어서 이번 커밋의 정본 검토를 건너뛰었습니다."
        save_result(commit_sha, "failed", reason, blocked_by=blocker_sha)
        print(
            f"[{source_label}] {reason} 앞선 커밋의 검토 완료를 확인한 뒤 복구 또는 재시도하세요.",
            file=sys.stderr,
        )
        return 1
    if blocker_status == "missing_canonical":
        reason = f"앞선 커밋 {blocker_sha}의 정본 커밋이 현재 브랜치 이력에 없어 이번 커밋의 정본 검토를 건너뛰었습니다."
    else:
        reason = f"앞선 커밋 {blocker_sha}의 정본 검토가 완료되지 않아({blocker_status}) 이번 커밋의 정본 검토를 건너뛰었습니다."
    save_result(commit_sha, "failed", reason, blocked_by=blocker_sha)
    retry_command = f"python3 canvas-trace/hooks/post_commit.py --retry {blocker_sha}"
    print(
        f"[{source_label}] {reason} "
        f"후속 작업과 커밋을 별도 브랜치 등으로 보존한 뒤 작업 브랜치에서 {blocker_sha}를 현재 HEAD로 만들어 "
        f"{retry_command}를 실행하고, 복구 후 HEAD를 기준으로(정본 커밋이 생성됐다면 그 위에) "
        "옛 자동 정본 커밋은 제외하고 후속 커밋을 다시 적용·검증하세요.",
        file=sys.stderr,
    )
    return 1


def _is_completed_in_history(result: object, commit_sha: str) -> bool:
    if not is_completed_result(result, commit_sha):
        return False
    assert isinstance(result, dict)
    if result["status"] == "updated":
        canonical_sha = result["canonical_sha"]
        included = subprocess.run(
            ["git", "merge-base", "--is-ancestor", canonical_sha, "HEAD"],
            capture_output=True,
        )
        return included.returncode == 0
    return True


def process_commit(
    commit_sha: str,
    *,
    retry: bool = False,
    skip_completed: bool = False,
    source_label: str = "post-commit",
    run_cli: Callable[..., str] = run_prompt,
    timeout: float = REVIEW_TIMEOUT_SECONDS,
) -> int:
    label = "재시도 대상" if retry else ("새 병합 커밋" if source_label == "post-merge" else "새 커밋")
    print(f"[{source_label}] {label}: {commit_sha}", file=sys.stderr)
    if not needs_review(commit_sha):
        return 0

    path = result_path(commit_sha)
    with open_review_lock(path) as lock:
        if not try_lock(lock, fcntl.LOCK_EX):
            print(f"[{source_label}] 이 커밋의 정본 검토가 이미 진행 중입니다.", file=sys.stderr)
            return 1
        if retry or skip_completed:
            try:
                previous = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                previous = None
            if _is_completed_in_history(previous, commit_sha):
                print(f"[{source_label}] 이 커밋의 정본 검토가 이미 완료됐습니다.", file=sys.stderr)
                return 0
        blocker = _blocking_ancestor(commit_sha)
        if blocker is not None:
            blocker_sha, blocker_status = blocker
            return _skip_due_to_blocker(commit_sha, blocker_sha, blocker_status, source_label)
        return review_commit(commit_sha, source_label=source_label, run_cli=run_cli, timeout=timeout)


def main(
    argv: list[str] | None = None,
    *,
    run_cli: Callable[..., str] = run_prompt,
    timeout: float = REVIEW_TIMEOUT_SECONDS,
) -> int:
    parser = argparse.ArgumentParser(description="정본 갱신을 검토한다.")
    parser.add_argument("--retry", metavar="SHA", help="기존 커밋의 정본 갱신 검토를 다시 실행한다.")
    retry = parser.parse_args(argv).retry
    commit_sha = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{retry or 'HEAD'}^{{commit}}"],
        text=True,
    ).strip()
    if retry:
        head_sha = subprocess.check_output(
            ["git", "rev-parse", "--verify", "HEAD^{commit}"],
            text=True,
        ).strip()
        if commit_sha != head_sha:
            if subprocess.run(
                ["git", "merge-base", "--is-ancestor", commit_sha, head_sha]
            ).returncode:
                print("[post-commit] 현재 브랜치 이력에 없는 커밋입니다.", file=sys.stderr)
            else:
                retry_command = f"python3 canvas-trace/hooks/post_commit.py --retry {commit_sha}"
                print(
                    f"[post-commit] 현재 HEAD({head_sha})가 {commit_sha}가 아니므로 바로 재시도할 수 없습니다. "
                    f"후속 작업과 커밋을 별도 브랜치 등으로 보존한 뒤 작업 브랜치에서 {commit_sha}를 현재 HEAD로 만들어 "
                    f"{retry_command}를 실행하고, 복구 후 HEAD를 기준으로(정본 커밋이 생성됐다면 그 위에) "
                    "옛 자동 정본 커밋은 제외하고 후속 커밋을 다시 적용·검증하세요.",
                    file=sys.stderr,
                )
            return 1

    return process_commit(
        commit_sha,
        retry=bool(retry),
        source_label="post-commit",
        run_cli=run_cli,
        timeout=timeout,
    )


if __name__ == "__main__":
    raise SystemExit(main())
