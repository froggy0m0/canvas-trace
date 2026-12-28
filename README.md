# canvas-trace

Git 훅과 PR 교차검토·GitHub Ruleset을 묶어, 에이전트가 작업 캔버스·정본 문서를 유지하며 개발하도록 돕는 워크플로 스켈레톤입니다.

## 시작하기

저장소를 내려받고 스킬을 등록하는 절차는 한 번만 수행합니다.

1. 원하는 작업 위치에서 이 저장소를 내려받습니다. 복제 폴더 이름을 지정하려면 명령 끝에 원하는 이름을 추가합니다.

   ```sh
   git clone https://github.com/froggy0m0/canvas-trace.git
   ```

2. 내려받은 저장소로 이동한 뒤, 설치·업데이트 스킬을 전역 스킬 경로에 심볼릭 링크로 등록합니다.

   - **호출 방식:** `disable-model-invocation: true`가 설정되어 있어 평소 다른 프로젝트의 에이전트 컨텍스트를 소모하지 않으며, 사람이 직접 호출할 때만 실행됩니다.

   ```sh
   repo_root="$(git rev-parse --show-toplevel)"
   mkdir -p ~/.agents/skills
   ln -sfn "$repo_root/skills/setup-canvas-trace" ~/.agents/skills/setup-canvas-trace
   ln -sfn "$repo_root/skills/update-canvas-trace" ~/.agents/skills/update-canvas-trace
   ```

   - **선택:** 이 워크플로 자체를 보완·유지보수할 때는 보완용 스킬도 함께 연결할 수 있습니다.

   ```sh
   ln -sfn "$repo_root/skills/triage-canvas-trace" ~/.agents/skills/triage-canvas-trace
   ```

## 대상 프로젝트에 적용하기

이 설치 절차는 대상 프로젝트마다 한 번 수행합니다.

적용할 Git 저장소 폴더에서 에이전트(`agy`, Codex 등)를 열고 아래처럼 실행합니다.

```text
/setup-canvas-trace 현재 저장소에 적용해줘.
```

에이전트가 사전 점검, 파일 배치, `AGENTS.md`에 작업 절차 문서로 연결되는 안내 추가, 훅 연결, 임시 저장소 격리 검증까지 진행합니다. 설치 후에는 GitHub App·`main` Ruleset 연결 순서를 안내합니다.

## 기존 프로젝트 업데이트하기

이미 설치된 Git 저장소 폴더에서 아래처럼 실행합니다. 에이전트가 원본 저장소를 최신화하고 `scripts/update_canvas_trace.py`로 관리 파일을 미리보기한 뒤 반영합니다.

```text
/update-canvas-trace 현재 저장소 업데이트해줘.
```

## 주요 문서

- 업데이트 스킬 절차: [skills/update-canvas-trace/SKILL.md](skills/update-canvas-trace/SKILL.md)
- 설치 스킬 절차: [skills/setup-canvas-trace/SKILL.md](skills/setup-canvas-trace/SKILL.md)
- 설치 및 GitHub 병합 검사 상세 가이드: [skills/setup-canvas-trace/assets/canvas-trace/hook-setup.md](skills/setup-canvas-trace/assets/canvas-trace/hook-setup.md)
- 일상 개발·PR 교차검토 실행 지침: [skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md](skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md)
- 설계 결정 기록: [workflow-decisions.md](workflow-decisions.md)
- canvas-trace 저장소 유지보수용 문제 진단·보완 스킬: [skills/triage-canvas-trace/SKILL.md](skills/triage-canvas-trace/SKILL.md)

## canvas-trace 저장소 테스트 실행

```sh
python3 -B -m unittest discover -s tests -v
```
