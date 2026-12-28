---
name: update-canvas-trace
description: 이미 canvas-trace가 설치된 대상 프로젝트에 최신 배포 자산을 반영한다.
disable-model-invocation: true
---

# canvas-trace 배포 자산 업데이트

1. **경로 확인**
   - **대상 저장소 (`<target_dir>`):** 사용자가 지정한 경로를 쓰고, 없으면 현재 작업 디렉터리의 Git 작업트리 루트로 정한다. Git 루트를 찾을 수 없으면 대상 경로를 확인한다.
   - **원본 저장소 (`<repo_root>`):** 이 `SKILL.md`의 실제 경로(`realpath`)를 구하고, 파일이 있는 디렉터리에서 상위 2단계인 저장소로 정한다.
   - **완료 조건:** 두 저장소 경로와 `<repo_root>/scripts/update_canvas_trace.py`의 존재를 확인하면 다음 단계로 진행한다.

2. **원본 저장소 최신화**
   - **최신화 실행:** `<repo_root>`가 `main` 브랜치이고 작업 트리가 깨끗하면 `git -C "<repo_root>" pull --ff-only`를 실행한다.
   - **예외 처리:** 다른 브랜치이거나 미커밋 변경이 있으면 최신화를 생략하고 현재 로컬 원본 상태로 계속할지 사용자에게 확인한다.
   - **완료 조건:** 최신화에 성공하거나 사용자가 로컬 원본 사용에 동의하면 다음 단계로 진행한다.

3. **변경 미리보기**
   - **실행:** `python3 "<repo_root>/scripts/update_canvas_trace.py" "<target_dir>" --dry-run`을 실행한다.
   - **종료 조건:** 성공한 출력의 모든 관리 파일이 `UP_TO_DATE`이면 파일 변경 없이 현재 상태를 보고하고 종료한다.
   - **진행 조건:** `ADD`나 `UPDATE`가 있으면 다음 단계로 진행한다.

4. **배포 자산 반영**
   - **실행:** `python3 "<repo_root>/scripts/update_canvas_trace.py" "<target_dir>"`을 실행해 관리 대상 파일만 덮어쓴다.
   - **보존 범위:** `canvas-trace/knowledge/**`, `AGENTS.md`, 비관리 파일은 보존한다.
   - **원본 저장소 삭제 파일 처리:** 원본 저장소에서 삭제된 파일도 대상 저장소에서 자동으로 삭제하지 않는다.
   - **완료 조건:** 명령이 성공하면 다음 단계로 진행한다.

5. **결과 확인 및 보고**
   - **상태 확인:** 대상 저장소에서 `git status --short -- canvas-trace/`와 `git diff --stat -- canvas-trace/`를 확인한다.
   - **보고 항목:** 변경 항목(`ADD`/`UPDATE`), 보존 항목, 수동 확인 사항(`AGENTS.md`에서 `canvas-trace/WORKFLOW.md`로 연결되는 안내, `git config --show-origin --show-scope --get core.hooksPath`, GitHub 설정)을 보고하면 완료한다.

**적용 규칙**

- **커밋·푸시 원칙:** 대상 저장소의 커밋·푸시는 사용자 요청 시에만 진행한다.
- **검증 생략:** 도구 파일 단독 변경은 로컬 훅의 캔버스·정본·내용 검증을 자동 생략한다.
