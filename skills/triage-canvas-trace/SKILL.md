---
name: triage-canvas-trace
description: canvas-trace 사용 중 발견한 문제를 재현하고 필요한 보완을 검증한다.
disable-model-invocation: true
---

# canvas-trace 문제 진단 및 보완

실전 프로젝트에서 `canvas-trace`를 쓰다 겪은 오류, 엣지케이스, 운영 불편함을 진단하고 필요한 최소 보완까지 검증하는 절차다. 수정 대상은 테스트(`tests/test_distribution_assets.py`)가 있는 개발 저장소의 단일 원본(`skills/setup-canvas-trace/assets/canvas-trace/`)이며, 작업 시작 전에 이 개발 저장소 경로를 확인한다.

## 1. 재현

- 문제가 발생한 진입점(`pre-commit`, `post-commit`, `post-merge`, `pre-push`, `push_work.py`, `open_pr.py`, `record_review.py`, PR 교차검토 등)을 특정한다.
- 실제로 실행된 파일(단일 원본 `skills/setup-canvas-trace/assets/canvas-trace/`인지, 대상 저장소에 설치된 사본인지)을 확인한다.
- 유효 Git 설정(`core.hooksPath`, `canvasTracePrBase`, `canvasTrace.prePushReviewer` 및 `CANVAS_TRACE_PRE_PUSH_REVIEWER`)을 확인한다.
- 진입점이 실제로 읽은 입력과 기대·관찰 결과를 확보한다. 커밋 전 검사는 스테이징 상태, 푸시·PR 검토는 비교 기준과 대상 SHA를 남긴다.
- 지연·타임아웃이면 어느 단계(훅 실행 잠금 대기, `post-commit`, `pre-push` 검증, `gh api` 호출)에서 시간이 쓰였는지 기록한다.

**완료 기준:** 제보된 모든 증상에 진입점·실행 사본·검사 입력·기대/관찰 결과가 기록되거나, 부족한 자료와 그로 인해 판단할 수 없는 범위가 명시된다.

## 2. 분류와 조치 결정

확보한 근거를 현행 기준 문서와 대조해 각 증상을 분류하고, 기존 기준으로 풀 수 있는 가장 작은 조치를 고른다.

| 분류 | 판별 근거 | 조치 |
| --- | --- | --- |
| 결함 | 현행 기준과 다르게 동작하는 코드·훅·프롬프트 문제 | 원본 수정과 회귀 테스트로 진행. |
| 환경·설치 문제 | 대상 저장소의 훅 연결 누락, 구버전 사본, 권한·인증 설정 문제 | 해결 절차만 안내. |
| 문서 불일치 | 동작은 맞으나 안내 문구가 빠졌거나 엇갈린 경우 | 해당 규칙의 기준을 정하는 문서만 보완. |
| 정책 변경 제안 | 기존 설계 결정 자체를 바꿔야 하는 경우 | 기존 결정 이유와 변경 트레이드오프를 정리해 사람과 방향을 합의한 뒤 해당 변경에 착수. |
| 판단 보류 | 재현 근거가 부족한 경우 | 추가로 필요한 자료와 확인 방법을 기록. |

증상별로 조치나 종료 사유를 남기고, 수정 근거가 확보된 항목만 3단계로 넘긴다. 수정할 항목이 하나도 없으면 이 단계에서 확인 결과와 다음 조치를 보고하고 마친다.

**완료 기준:** 모든 증상에 분류 근거와 조치(또는 종료 사유)가 연결된다. 정책 변경 항목이 있으면 착수 전에 사람의 방향 확인을 마친다.

## 3. 보완

합의된 범위에 맞춰 단일 원본(`skills/setup-canvas-trace/assets/canvas-trace/`)과 테스트(`tests/`), 관련 스킬·결정 문서를 수정한다.

- **문서 단일 소유권:** 바뀐 내용은 그 규칙을 소유한 문서 한 곳에 반영한다. 설치 스킬이 대상 저장소의 `AGENTS.md`에 추가하는 워크플로 안내 블록처럼 독립적으로 읽히는 템플릿에 영향이 있을 때만 해당 문구를 대조해 맞춘다.
- **정책 변경 기록:** 기존 설계 결정을 바꿨다면 변경 이유를 `workflow-decisions.md`에 남긴다.
- **회귀 검증:** 결함이나 새 경계 조건을 수정할 때는 회귀 테스트가 수정 전 실패하고 수정 후 통과하는지 확인한다. 기존 테스트로 검증되면 해당 테스트를 기록한다.

**완료 기준:** 바뀐 항목마다 변경 유형에 해당하는 구현·소유 문서·회귀 테스트가 서로 맞고, 파일 구성 변경이 있으면 `tests/test_distribution_assets.py`의 기대 목록과 훅 실행 권한(`+x`)도 함께 갱신된다.

## 4. 검증

자동 테스트와 실전 경로를 검증한다.

- 바이트코드 캐시 생성을 막아 전체 테스트를 실행한다.

  ```sh
  python3 -B -m unittest discover -s tests -v
  ```

- 검증 결과는 아래 기준에 따라 기록한다.
  - **출처 구분:** 모의 응답으로 확인한 결과와 실제 CLI·원격에서 관찰한 결과를 구분한다.
  - **실전 검증**
    - **완료 조건:** 프롬프트·판정 품질·소요 시간이나 GitHub API·Ruleset 동작이 원인인 변경은 해당 실전 경로의 기대 결과를 확인하면 검증 완료로 보고한다.
    - **실행 불가 시:** 실전 경로를 실행할 수 없으면 미검증 범위와 사유를 기록한다.
- 최종 보고에 **자동 테스트 결과**, **실전 경로 확인 결과 또는 미검증 범위·사유**, **재현 전후 차이**, **이미 설치된 다른 저장소에 수동 반영이 필요한 변경 여부**를 모두 적는다.

**완료 기준:** 단일 원본 구조·권한 테스트를 포함한 전체 unittest가 통과하고, 위 네 가지 필수 보고 항목이 빠짐없이 정리된다.

---

## 상황별 참조 문서

해당 증상이나 변경에 맞는 원본 문서를 연다.

- 현행 작업 절차, 캔버스 규격, `--retry` 복구, PR 교차검토·Check Run 판정 기준: [WORKFLOW.md](../setup-canvas-trace/assets/canvas-trace/WORKFLOW.md)
- 기존 정책의 배경 확인 및 정책 변경 기록: [workflow-decisions.md](../../workflow-decisions.md)
- 유효 `core.hooksPath`, 실행 환경, 로컬 임시 검증, GitHub App·Ruleset 설정: [hook-setup.md](../setup-canvas-trace/assets/canvas-trace/hook-setup.md)
- 초기 설치 복사 항목과 대상 저장소 `AGENTS.md` 주입 템플릿: [setup-canvas-trace/SKILL.md](../setup-canvas-trace/SKILL.md)
- 단일 원본 파일 구성, 정규 파일 여부, 훅 실행 권한 검증 기준: [test_distribution_assets.py](../../tests/test_distribution_assets.py)

## 진단·검증 시 주의할 함정

- **기존 설치 사본은 자동 갱신되지 않음**
  - **제약:** `test_distribution_assets.py`가 통과해도 이미 다른 프로젝트에 설치된 훅이나 `AGENTS.md`는 자동으로 바뀌지 않는다.

- **Git URL 재작성과 테스트 경계**
  - **제약:** `git remote get-url --push`는 `insteadOf`/`pushInsteadOf` 설정에 따라 로컬 경로를 반환할 수 있어 `push_work.py`의 GitHub URL 검사에서 막힐 수 있다.
  - **검증 방법:** `push_work.py` 인자 전달은 단위 테스트로, PR 생성은 실제 로컬 푸시 후 `open_pr.py`에 `--title`·`--body-file`을 넘기는 서브프로세스 실행으로 검증한다.

- **SHA 고정으로 못 잡는 PR 설명 변경**
  - **제약:** `record_review.py`는 기록 시점에 `pr_text_sha256`을 대조하고 Check Run 요약에 남기지만, Check Run 기록 완료 이후에 PR 제목·본문만 수정된 경우는 `head_sha`·`base_sha`가 그대로라 자동 감지되지 않는다.
  - **조사 방법:** 설명 불일치나 재검토 누락을 조사할 때는 커밋 쌍·Check Run 요약의 해시와 함께 당시 PR 제목·본문을 같이 확보한다.
