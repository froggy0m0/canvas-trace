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

## PR 초안 작성·검증

이 저장소의 PR 초안을 작성·수정하거나 게시 전에 검증할 때는 [WORKFLOW.md](skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md)의 아래 절을 따른다. 적용 범위는 이 저장소 PR의 문안 작성과 실제 변경 근거 대조로 한정한다.

- **작성 기준:** [공통 가독성·문체 가이드](skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md#공통-가독성문체-가이드), [PR 작성 기준](skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md#pr-작성-기준), [PR 본문 템플릿](skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md#pr-본문-템플릿)
- **검증 기준:** [PR 교차검토와 병합](skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md#pr-교차검토와-병합)의 실행 절차에 따라 PR 제목과 본문 원문 전체를 실제 변경과 대조하고, [검증 및 교차검토 판정 기준](skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md#검증-및-교차검토-판정-기준)의 PR 교차검토 전용 차단 항목을 확인한다.

**우선순위**

- **제목 타입:** 커밋·PR·squash 제목 타입은 위 「커밋·PR 타입 기준」을 따른다.
- **본문·문안:** 외부 범용 PR 템플릿보다 이 저장소 기준을 우선한다.
