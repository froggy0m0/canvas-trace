---
name: update-canvas-trace
description: 이미 canvas-trace가 설치된 대상 프로젝트에 최신 배포 자산을 반영한다.
disable-model-invocation: true
---

# canvas-trace 배포 자산 업데이트

1. **경로 확인:** 대상 저장소는 사용자가 지정한 경로, 없으면 현재 작업 디렉터리의 Git 작업트리 루트로 정하고 `<target_dir>`로 사용한다. 이 `SKILL.md`의 실제 경로(`realpath`)를 구하고, 파일이 있는 디렉터리에서 상위 2단계인 원본 저장소를 `<repo_root>`로 정한다. 두 저장소 경로와 `<repo_root>/scripts/update_canvas_trace.py`의 존재를 확인하면 다음 단계로 진행한다. Git 루트를 찾을 수 없으면 대상 경로를 확인한다.
2. **원본 저장소 최신화:** `<repo_root>`가 `main` 브랜치이고 작업 트리가 깨끗하면 `git -C "<repo_root>" pull --ff-only`를 실행한다. 다른 브랜치이거나 미커밋 변경이 있으면 `pull`을 생략하고 현재 로컬 원본 상태로 계속할지 사용자에게 확인한다. 최신화에 성공하거나 사용자가 로컬 원본 사용에 동의하면 다음 단계로 진행한다.
3. **작업 분리 확인:** `<target_dir>`의 현재 브랜치와 `git status --short`를 확인한다. 미커밋·untracked 변경이 있거나 현재 브랜치가 `main` 또는 기존 작업 브랜치면 중단하고, 기준 브랜치 최신 커밋에서 별도 `git worktree`와 업데이트 전용 브랜치를 만들어 `<target_dir>`로 지정하게 안내한다. (`stash`는 `worktree` 불가 시 사용자 동의 하에 단시간 예외로만 안내한다.)
4. **미리보기:** `python3 "<repo_root>/scripts/update_canvas_trace.py" "<target_dir>" --dry-run`을 실행한다. 전부 `UP_TO_DATE`면 보고 후 종료하고, 실패(로컬 Git 충돌·기타 오류)하면 오류 내용을 보고하고 중단한다.
5. **자산 반영:** `python3 "<repo_root>/scripts/update_canvas_trace.py" "<target_dir>"`을 실행해 관리 파일만 갱신한다. `canvas-trace/knowledge/**`, `AGENTS.md`, 비관리 파일, 삭제된 업스트림 파일은 보존되며, 실행이 실패하면 일부만 반영됐을 수 있음을 함께 보고하고 중단한다.
6. **보고 및 PR 요청:** 스크립트 출력(`ADD`/`UPDATE`)과 `git status --short -- canvas-trace/`, `git diff --stat -- canvas-trace/`를 대조해 변경 항목과 수동 확인 사항(`AGENTS.md`, `core.hooksPath`, GitHub 설정)을 요약한다. 커밋·푸시·PR 생성은 사용자 요청 시에만 수행하며, 이번 업데이트의 도구 파일 단독 변경 PR이 열려 있으면 사용자에게 병합을 바로 요청한다.
7. **정리 및 기준 최신화:** 별도 `worktree`를 쓴 경우 PR 병합이 완료되고 미완료 변경이 없을 때만 제거한다(병합 보류·거절 시 유지하고 보고). 기존 브랜치에는 원격 기준 브랜치(`<base_branch>`, 예: `origin/main`)를 대상으로 단독·미푸시 브랜치면 `rebase`, 공유·푸시된 브랜치면 `merge`로 반영을 안내한다.
