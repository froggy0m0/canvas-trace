---
name: update-canvas-trace
description: 이미 canvas-trace가 설치된 대상 프로젝트에 최신 배포 자산을 반영한다.
disable-model-invocation: true
---

# canvas-trace 배포 자산 업데이트

1. **경로 확인:** 대상 저장소는 사용자가 지정한 경로, 없으면 현재 작업 디렉터리의 Git 작업트리 루트로 정하고 `<target_dir>`로 사용한다. 이 `SKILL.md`의 실제 경로(`realpath`)를 구하고, 파일이 있는 디렉터리에서 상위 2단계인 원본 저장소를 `<repo_root>`로 정한다. 두 저장소 경로와 `<repo_root>/scripts/update_canvas_trace.py`의 존재를 확인하면 다음 단계로 진행한다. Git 루트를 찾을 수 없으면 대상 경로를 확인한다.
2. **원본 저장소 최신화:** `<repo_root>`가 `main` 브랜치이고 작업 트리가 깨끗하면 `git -C "<repo_root>" pull --ff-only`를 실행한다. 다른 브랜치이거나 미커밋 변경이 있으면 `pull`을 생략하고 현재 로컬 원본 상태로 계속할지 사용자에게 확인한다. 최신화에 성공하거나 사용자가 로컬 원본 사용에 동의하면 다음 단계로 진행한다.
3. **변경 미리보기:** `python3 "<repo_root>/scripts/update_canvas_trace.py" "<target_dir>" --dry-run`을 실행한다. 성공한 출력의 모든 관리 파일이 `UP_TO_DATE`이면 파일 변경 없이 현재 상태를 보고하고 종료한다. `ADD`나 `UPDATE`가 있으면 다음 단계로 진행한다.
4. **배포 자산 반영:** `python3 "<repo_root>/scripts/update_canvas_trace.py" "<target_dir>"`을 실행해 관리 대상 파일만 덮어쓴다. `canvas-trace/knowledge/**`, `AGENTS.md`, 비관리 파일은 보존되며, 삭제된 업스트림 파일도 자동 삭제하지 않는다. 명령이 성공하면 다음 단계로 진행한다.
5. **결과 확인 및 보고:** 대상 저장소에서 `git status --short -- canvas-trace/`와 `git diff --stat -- canvas-trace/`를 확인한다. 변경 항목(`ADD`/`UPDATE`), 보존 항목, 수동 확인 사항(`AGENTS.md` 포인터, `git config --show-origin --show-scope --get core.hooksPath`, GitHub 설정)을 보고하면 완료한다. 대상 저장소의 커밋·푸시는 사용자 요청 시에만 진행한다. 도구 파일 단독 변경은 로컬 훅의 캔버스·정본·내용 검증을 자동 생략한다.
