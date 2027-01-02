# canvas-trace 저장소 작업 규칙

이 파일은 `canvas-trace` 저장소 자체의 작업 규칙이며, 대상 저장소에 배포하는 스켈레톤 자산(`skills/setup-canvas-trace/assets/canvas-trace/`)에는 포함되지 않는다.

## 커밋·PR 타입 기준

이 저장소의 배포용 코드·훅과 에이전트 실행 지침(`skills/*/SKILL.md`, `WORKFLOW.md`, `hook-setup.md`)은 단순 참고 문서가 아니라 절차와 판정 기준을 직접 지시하는 **실행 스펙**으로 취급한다. 커밋 메시지, PR 제목, squash 병합 커밋 제목의 타입은 파일 확장자(`.md`)가 아니라 **실행 스펙 여부와 변경 성격**으로 결정한다.

| 타입 | 주요 대상 | 적용 기준 |
|---|---|---|
| `feat` | 코드·훅·실행 지침 | 없던 새 기능·절차·규칙을 추가할 때 |
| `fix` | 코드·훅·실행 지침 | 잘못된 동작·기준을 교정하거나 해석 오작동을 막기 위해 기준을 바로잡을 때 |
| `refactor` | 코드·훅·실행 지침 | 동작·절차·판정 결과를 유지한 채 가독성·문체·구조만 정비할 때 |
| `docs` | 참고·기록 문서 (`README.md`, `docs/`, `workflow-decisions.md`) | 설명·연구·결정 기록 문서를 작성·정비할 때 |
| `test` | 테스트 (`tests/`) | 테스트만 단독으로 추가·수정·수리할 때 |
| `chore` | 저장소 관리·운영 규칙 (`.gitignore`, 루트 `AGENTS.md` 등) | 배포 자산·제품 동작과 무관한 저장소 설정이나 저장소 전용 운영 규칙을 변경할 때 |

* **혼합 변경 시**
  * **커밋:** 하나의 목적을 이루는 코드·지침·테스트·참고 문서 변경은 그 주된 목적의 타입을 따르며, 독립된 목적이 섞이면 커밋을 분리한다.
  * **PR 제목 타입:** 해당 PR의 주된 목적을 기준으로 정한다.

## 메인 저장소 작업 절차

1. `main`에서 직접 작업하지 않는다. 작업 브랜치를 만들고 커밋마다 하나의 목적만 담는다. 메시지 본문은 [작업 커밋 메시지 작성 기준](skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md#작업-커밋-메시지-작성-기준)을 따른다.
2. 변경 후 `python3 -B -m unittest discover -s tests -v`와 `git diff --check`를 모두 실행해 통과를 확인한다.
3. [공통 가독성·문체 가이드](skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md#공통-가독성문체-가이드), [PR 작성 기준](skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md#pr-작성-기준), [PR 본문 템플릿](skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md#pr-본문-템플릿)에 따라 문안을 작성한다. 작업 브랜치를 Git으로 푸시한 뒤 기존 Draft PR은 `gh pr edit`로 갱신하고, 없으면 `gh pr create --draft`로 게시한다. 갱신에 실패하면 `gh api -X PATCH repos/OWNER/REPO/pulls/번호`로 수정한다.
4. 게시된 최신 PR 제목·본문 원문 전체를 작업·대상 브랜치의 커밋과 실제 변경에 대조해 독립 교차검토한다. [검증 및 교차검토 판정 기준](skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md#검증-및-교차검토-판정-기준)의 PR 차단 항목을 적용한다. 검토 후 코드나 PR 제목·본문이 바뀌면 최신 원문 전체를 다시 검토한다.
5. 최종 교차검토가 통과하면 [PR 교차검토와 병합](skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md#pr-교차검토와-병합)의 웹 squash 병합용 인덱스 요약 형식으로 보고한다.

메인 저장소에서는 작업 캔버스(`REASONS` 포함), 정본·용어집 절차, 대상 저장소 자동화 스크립트(`push_work.py`, `open_pr.py`, `record_review.py`), Check Run 기록을 적용하지 않는다.
