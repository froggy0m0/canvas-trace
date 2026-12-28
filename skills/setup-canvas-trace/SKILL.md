---
name: setup-canvas-trace
description: 대상 프로젝트에 canvas-trace Git 훅과 푸시·PR·교차검토 환경을 설치하고 검증한다.
disable-model-invocation: true
---

# canvas-trace 설치 및 검증

대상 저장소는 사용자가 지정한 저장소다. 경로를 따로 지정하지 않으면 현재 작업 디렉터리의 Git 저장소를 사용한다. Git 루트를 찾을 수 없으면 대상 경로를 확인한다.

1. 단일 원본인 [설치 및 검증 가이드](assets/canvas-trace/hook-setup.md)를 읽는다. 이 스킬의 `assets/canvas-trace/`가 개발 원본이자 대상 저장소에 복사하는 설치 파일이다.
2. 가이드의 사전 점검에 따라 실행 환경과 기존 훅을 확인한다. `git config --show-origin --show-scope --get core.hooksPath`로 유효 설정을 확인하고, 설정이 없으면 기본 훅 디렉터리를 점검한다. 충돌이 있으면 겹치는 경로와 파일을 보고하고 연결 방식이 정해질 때까지 멈춘다.
3. 관리 파일을 한 번에 배치한다.
   - **원본 저장소 경로:** 이 `SKILL.md`의 실제 경로(`realpath`)를 구하고, 파일이 있는 디렉터리에서 상위 2단계인 원본 저장소를 `<repo_root>`로 정한다.
   - **실행 스크립트 전제:** `<repo_root>/scripts/update_canvas_trace.py`가 존재하는지 확인한다.
   - **대상 저장소 경로:** 대상 저장소의 Git 작업트리 루트를 `<target_dir>`로 정한다.
   - **미리보기와 중단 조건:** `python3 "<repo_root>/scripts/update_canvas_trace.py" "<target_dir>" --dry-run`을 실행한다. `UPDATE`가 하나라도 나오면 즉시 멈추고 해당 경로를 보고한다. 기존 관리 파일을 덮어쓰려면 사용자가 `/update-canvas-trace`를 호출하도록 안내한다.
   - **파일 배치:** 미리보기가 성공하고 `ADD`와 `UP_TO_DATE`만 나오면 `python3 "<repo_root>/scripts/update_canvas_trace.py" "<target_dir>"`을 실행한다. 이 명령으로 훅과 실행 권한(`+x`), `push_work.py`, `open_pr.py`, `record_review.py`, `WORKFLOW.md`를 포함한 모든 관리 파일을 배치한다.
4. **실행 및 인증 확인**
   - **로컬 실행 확인:** 대상 저장소 루트에서 `python3 canvas-trace/push_work.py --help`가 실행되는지 확인한다.
   - **GitHub CLI 인증 확인:** GitHub CLI(`gh`) 로그인 상태를 확인하고, 준비되지 않았다면 PR 생성에 필요한 조치를 보고한다.
5. 작업 캔버스와 정본을 안내하는 OKF 지식 인덱스, 그리고 실행 지침으로 연결되는 `AGENTS.md` 안내를 준비한다.
   - **OKF 지식 인덱스 준비 (`canvas-trace/knowledge/index.md`):** `canvas-trace/knowledge/index.md`가 없을 때만 아래 「OKF 지식 인덱스 템플릿」으로 최소 `index.md`를 생성한다. 기존 `index.md`나 `knowledge/` 파일이 이미 있으면 덮어쓰지 않고 그대로 보존한다. (예시 정본을 실제 정책처럼 배포하거나 빈 디렉터리를 억지로 커밋하지 않는다.)
   - **`AGENTS.md` 포인터 반영:** 아래 「AGENTS.md 워크플로 포인터 반영」 절차에 따라 대상 저장소 `AGENTS.md`에 짧은 라우팅 포인터를 반영한다. 상세 절차는 `canvas-trace/WORKFLOW.md` 한 곳에서 관리한다.
6. 신규 설치 파일을 커밋한다. 원격 저장소가 연결되어 있으면 푸시하고, 설치 PR로 분리하는 경우 PR 제출까지 완료한다. `core.hooksPath` 연결 여부·시점·완료 상태 구분은 가이드 2단계를 따른다. 같은 훅이 이미 연결되어 있으면 기존 설정을 사용한다.
7. **로컬 임시 검증 수행:** 이번 실행을 위해 만든 임시 작업 저장소와 로컬 베어 저장소에서 가이드의 로컬 검증을 수행한다.
   - **정리:** 검증 결과와 관계없이 생성한 두 저장소를 정리하고, 로컬 연결 상태와 시험 결과를 정리한다.
   - **임시 저장소에서 검증하는 범위:** 로컬 훅(`pre-commit` 코드 단독 커밋 차단 및 유효 캔버스 포함 커밋 통과, `post-commit`·`post-merge` 정본 갱신 결과 기록, `pre-push` 검증 통과)과 로컬 베어 저장소로의 실제 푸시 성공까지만 확인한다.
   - **실제 GitHub 연결 후 검증하는 범위:** `canvas-trace/cross-review-main` Check Run 기록, `main` Ruleset의 웹·CLI 병합 차단·허용, 선행 PR이 병합되면 최신 `main`을 반영하도록 요구하고 이를 반영한 새 커밋의 필수 검사가 모두 통과한 뒤에만 병합을 허용하는지, 직접·강제 푸시 차단은 임시 저장소에서 확인하지 않는다. 이 항목들은 실제 GitHub 저장소를 연결한 뒤 아래 8단계에서 검증한다.

8. **후속 GitHub 연결 및 최종 완료 보고**
   - **진행 조건:** 적용할 실제 GitHub 저장소가 정해진 뒤 [GitHub 병합 검사 연결](assets/canvas-trace/hook-setup.md#github-병합-검사-연결) 절차를 따르고, 마지막으로 가이드 4단계 형식에 맞춰 최종 완료 보고를 작성한다.
   - **설치 PR 분리 시:** 설치 작업만 별도 PR로 분리하는 경우, 사용자가 원격 연동을 함께 요청하지 않았다면 이 단계의 원격 설정·검증은 미실시로 두고 PR 병합 후 진행한다.
   - **포함 범위:** 비공개 GitHub App 설치, 인증 파일 배치, 첫 Check Run 확인, 저장소 squash 병합 전용·기본 커밋 메시지(`PR_TITLE`·`BLANK`) 설정, Ruleset 연결·병합 시험을 포함한다.
   - **미지원·미준비 환경 처리:** 원격 부재, App·인증 파일 미준비, 권한 부족, 요금제 미지원 등으로 진행할 수 없는 단계와 후속 의존 단계는 설치를 중단하지 않고 건너뛴다. 상세 선행조건과 보고 기준은 [적용 범위와 미지원 환경 처리](assets/canvas-trace/hook-setup.md#적용-범위와-미지원-환경-처리)를 따른다.
   - **보고 구분:** 최종 완료 보고에서는 임시 저장소의 로컬 검증 결과(모의 AI 응답 사용 여부 및 정본 갱신 `agy`·`pre-push` 검증 CLI의 실제 호출 확인 여부 포함)와 실제 GitHub 연결 결과(완료·부분 적용·미실시)를 구분해 적는다. 로컬 훅·푸시 검증만 통과한 상태를 원격 Check Run이나 병합 차단까지 검증된 것처럼 보고하지 않는다.

## OKF 지식 인덱스 템플릿 (`canvas-trace/knowledge/index.md`)

대상 저장소에 `canvas-trace/knowledge/index.md`가 없을 때만 아래 내용으로 생성한다.

```markdown
# Knowledge Index

이 디렉터리는 프로젝트의 작업 캔버스, 정본 문서, 용어집을 관리한다.

- 작업 캔버스: `canvas-trace/knowledge/canvases/YYYY-MM-DD_작업명.md`
- 정본 문서: `canvas-trace/knowledge/canonical/주제명.md`
- 용어집: `canvas-trace/knowledge/glossary.md` (첫 용어 확정 시 생성)
- 작업 시작·캔버스 작성·커밋 복구·PR 교차검토 절차: [에이전트 작업 흐름 실행 지침](../WORKFLOW.md)

## 등록된 정본

- 아직 등록된 정본이 없다. 정본 문서가 추가되면 이 목록에 상대 경로 링크를 연결한다.
```

## AGENTS.md 워크플로 포인터 반영

- **실행 시점:** 신규 설치와 기존 설치 모두 대상 저장소의 `AGENTS.md`를 구성할 때 수행한다.
- **작업 절차:**
  1. 대상 저장소 루트의 `AGENTS.md` 존재 여부와 기존 내용을 확인한다. 파일이 없으면 새로 생성하고, 이미 있으면 기존 내용을 모두 보존한다.
  2. 문서 안에 이전 설치에서 추가한 `Canvas Trace`, `Agent Workflow`, `작업 브랜치 푸시 및 PR 생성`, `PR 교차검토 지침` 블록이나 관련 기존 지침이 있는지 확인한다.
  3. 확인 결과에 따라 아래 분기 중 하나를 수행한다.
     - **이전 설치 스킬이 추가한 블록이 있는 경우:** 중복 추가하지 않고 아래 `## Canvas Trace` 포인터 블록으로 갱신한다.
     - **저장소에서 직접 작성한 지침이 같은 내용을 이미 담고 있는 경우:** 수정하거나 중복 추가하지 않고 기존 지침을 그대로 사용한다.
     - **출처가 불분명하거나 저장소 고유 지침과 충돌하는 경우:** 덮어쓰지 않고 멈춘 뒤, 해당 위치와 내용을 사용자에게 보고한다.
     - **관련 지침이 없는 경우:** 문서 끝에 아래 `## Canvas Trace` 포인터 블록을 한 번 추가한다.
- **완료 기준:** `AGENTS.md`의 기존 내용이 손상되지 않았으며, 충돌이 없는 상태에서 `canvas-trace/WORKFLOW.md`로 연결되는 포인터가 문서 내에 한 곳에만 존재하는 것을 확인하면 완료한다.

```markdown
## Canvas Trace

이 저장소는 `canvas-trace` 작업 흐름을 따른다.
- 작업 시작(정본·용어집 확인, 캔버스 작성), 로컬 커밋·복구, 대상 브랜치·검증자 설정: [canvas-trace/WORKFLOW.md](canvas-trace/WORKFLOW.md)의 「작업 시작과 로컬 커밋·푸시」를 따른다.
- 브랜치 푸시(`push_work.py`), 신규 PR 초안 제출(`DRAFT_REQUIRED` → `open_pr.py`), PR 교차검토 및 Check Run 기록(`record_review.py`): [canvas-trace/WORKFLOW.md](canvas-trace/WORKFLOW.md)의 「PR 교차검토와 병합」을 따른다.
```
