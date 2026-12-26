# Git 훅 설치 및 검증 가이드 (에이전트 실행용)

사용자가 대상 Git 저장소를 지정하면 아래 4단계 순서대로 점검·설치·검증을 수행한다.

## 1. 사전 점검 (기존 훅 및 실행 환경 확인)

파일을 복사하거나 Git 설정을 변경하기 전에 기존 훅과 실행 환경을 먼저 확인한다.

### Git에 실제 적용되는 훅 경로 및 충돌 확인

- 대상 저장소의 Git 루트와 현재 Git에 실제로 적용되는 `core.hooksPath`(전역·시스템·로컬 설정을 반영한 최종 유효 경로) 및 해당 경로의 기존 훅 파일을 확인한다.
- `git config --show-origin --show-scope --get core.hooksPath`로 적용 값과 출처를 확인한다. 설정이 없으면 `git rev-parse --git-path hooks`로 기본 훅 디렉터리(일반 저장소는 `.git/hooks/`)를 찾고, 실행 가능한 기존 훅이 있는지 확인한다.

**동일 스켈레톤이 이미 연결된 경우**

- `canvas-trace/hooks`가 이미 연결되어 있고, 훅 파일 내용과 실행 권한까지 공통 스켈레톤과 일치하면 중복 설치하지 않고 현재 상태만 확인한다.
- 실행 환경 점검을 마친 뒤 **2단계(배치 및 연결)를 건너뛰고 3단계(임시 저장소 검증)로 넘어간다.**
- 단, 같은 경로에 내용이 다른 파일이 존재하면 아래 충돌 처리 규칙을 적용한다.

**충돌 발생 시 즉시 중단 (STOP)**

- **설치를 멈추는 경우:**
  - 다른 `core.hooksPath`가 이미 지정되어 있는 경우
  - `core.hooksPath` 설정이 없고, 기본 훅 디렉터리에 실행 가능한 기존 훅이 있는 경우
  - 같은 경로에 내용이 다른 파일이나 덮어쓸 훅 파일이 존재하는 경우

위 조건 중 하나라도 해당하면 설치를 즉시 멈추고 겹치는 경로와 파일 목록을 사용자에게 보고한다. 기존 훅과의 연결 방식이 결정될 때까지 설치를 재개하지 않고 대기한다.

### 훅 실행 환경 의존성 확인

Python과 PyYAML은 Java·Go 등 대상 프로젝트의 의존성이 아니라 훅 실행 환경의 의존성이다. 아래 항목이 모두 준비되어 있는지 확인한다.

| 구성 요소 | 확인 내용 | 누락·미로그인 시 조치 |
|---|---|---|
| Python 3 + PyYAML | 훅이 실행할 `python3` 환경에서 `import yaml` 정상 동작 여부 | 해당 `python3`에 `python3 -m pip install PyYAML`로 설치 |
| 정본 갱신 CLI (`post-commit`·`post-merge`) | Gemini CLI(`agy`) 설치·로그인 및 실행 가능 여부 | 미로그인 시 `agy login` |
| `pre-push` 검증 CLI | 선택한 검증 CLI(기본 `codex`, `canvasTrace.prePushReviewer=gemini` 전환 저장소는 `agy`) 설치·로그인 및 실행 가능 여부 | 선택한 CLI에 따라 미로그인 시 `codex login`(기본) 또는 `agy login`(`gemini` 선택 시) |

누락되거나 실행할 수 없는 항목이 있으면 설치를 즉시 멈추고 위 조치와 함께 사용자에게 알린다.

### 1단계 완료 기준

- 기존 훅 충돌이 없음을 확인한다.
- `python3`(`yaml` 모듈 포함), 정본 갱신용 `agy`, 선택한 `pre-push` 검증 CLI(기본 `codex`)가 모두 실행 가능함을 확인한다.
- 동일 스켈레톤의 파일·실행 권한까지 일치하면 2단계를 생략하고 3단계로 이동한다.

---

## 2. 배치 및 연결

### 스켈레톤 훅 배치 및 권한 부여

- `/setup-canvas-trace`는 원본 저장소의 `scripts/update_canvas_trace.py`로 대상 저장소의 관리 대상 `canvas-trace/` 파일을 배치한다.
- 이 스크립트가 네 훅 진입점(`pre-commit`, `post-commit`, `post-merge`, `pre-push`)에 실행 권한(`+x`)을 부여한다.

### 초기 설치 커밋과 푸시

- 훅과 실행 스크립트, 지침을 배치한 뒤 초기 설치 커밋을 작성한다. 원격 저장소가 연결되어 있으면 기존 저장소의 브랜치 정책에 맞는 원격 브랜치로 푸시한다.
- **초기 설치 중 훅 미연결:** 훅을 먼저 연결하면 설치 파일 자체의 커밋·푸시부터 캔버스·정본 검증에 막히므로, 초기 설치 커밋·푸시(로컬 전용은 커밋)를 마친 뒤에 연결한다.

### 대상 저장소 전용 훅 연결

연결 시점은 설치 방식과 원격 유무에 따라 나뉜다.

- **일반 설치(현재 기준 브랜치에 바로 커밋·푸시):** 초기 설치 **푸시까지 끝난 직후** 에이전트가 대상 저장소의 로컬 설정(`git config --local core.hooksPath canvas-trace/hooks`)에만 훅 경로를 지정한다. 원격 저장소가 없는 로컬 전용 저장소라면 초기 설치 커밋 직후에 연결한다.

- **설치 PR 분리(별도 브랜치·PR로 설치하고 기존 기본 브랜치에서 다른 작업을 이어가는 경우):** 설치 PR이 병합되기 전에는 기본 브랜치 체크아웃과 훅 설정이 어긋나므로 설치 브랜치 작업 시점에는 훅을 연결하지 않는다. 병합 후 실제 작업할 체크아웃에 `canvas-trace/hooks`가 반영되면 유효 `core.hooksPath` 충돌 여부를 다시 확인하고 연결해 이후 작업부터 검사를 적용한다.
  - **설치 PR 본문:** 훅 미연결 안내를 적을 때는 이유(초기 설치 커밋·푸시 차단 방지)와 시점(PR 병합·기준 브랜치 갱신 후 연결해 이후 작업부터 적용)만 1~2줄로 담백하게 적는다.
  - **채팅 완료 보고:** 이유·시점과 함께 연결 주체(병합·갱신 후 에이전트에게 요청하거나 직접 `git config --local core.hooksPath canvas-trace/hooks` 실행)를 안내한다.

### 2단계 완료 기준

- **일반 설치(로컬 전용 포함):** `git config --show-origin --show-scope --get core.hooksPath` 결과에서 `canvas-trace/hooks`가 유효한 경로인지 확인한다. (3단계 통과 후 **‘로컬 기본 설치 완료’**로 보고한다.)
- **설치 PR 분리:** 초기 설치 커밋·푸시와 PR 제출이 완료되었고, 훅 미연결 이유와 병합 후 연결 시점이 보고에 포함되었는지 확인한다. (3단계 통과 후 **‘설치 PR 준비 완료(대상 저장소 훅 연결 대기)’**로 보고한다.)

---

## 3. 임시 저장소 검증

대상 저장소의 작업 내역이나 커밋 이력을 오염시키지 않도록 별도의 임시 디렉터리에서 검증한다.

### 격리 시험 환경 및 기준 브랜치 구성

1. 이번 검증 전용으로 임시 작업용 Git 저장소와 원격 역할을 할 로컬 베어(bare) 저장소를 생성한다.
2. **훅을 연결하기 전에** 임시 작업용 저장소의 기본 브랜치(`main`)에 초기 커밋을 만들고 로컬 베어 저장소에 먼저 push해 둔다.
3. 초기 기준 구성이 끝나면 대상 저장소와 동일한 훅 경로를 연결하고, 새 **작업 브랜치**를 생성해 전환한다.

### 작업 브랜치 시나리오별 동작 시험

- **차단 시험:** 작업 브랜치에서 코드 파일만 수정·스테이징한 뒤 커밋을 시도해 `pre-commit` 훅이 커밋을 차단하고 캔버스 작성 안내를 출력하는지 확인한다.

- **통과 및 연계 시험:** 작업 브랜치에서 유효한 작업 캔버스를 함께 스테이징한 뒤 아래 세 가지가 순서대로 완료되는지 관찰한다.
  1. 유효한 캔버스를 포함한 커밋 성공
  2. `post-commit` 훅의 정본 갱신 결과 기록
  3. `pre-push` 검증을 거친 로컬 베어 저장소로의 실제 push 성공

- **병합 최신화 시험:** `main`에 충돌 없는 커밋을 추가해 원격에 반영한 뒤 작업 브랜치에서 `git merge`로 최신화했을 때, `post-merge` 훅이 새 병합 커밋의 정본 갱신 결과를 기록하고 수동 재시도 없이 `push`가 성공하는지 확인한다.

### 임시 환경 정리

- 검증 결과와 관계없이 이번 검증을 위해 생성한 임시 작업용 Git 저장소와 로컬 베어 저장소는 모두 삭제해 정리한다.

### 3단계 완료 기준

- 작업 브랜치에서 코드 단독 커밋 차단을 확인한다.
- 유효 캔버스 포함 시 커밋 성공, `post-commit` 정본 갱신 결과 기록, 실제 push 성공을 확인한다.
- 충돌 없는 병합 최신화 시 `post-merge` 정본 갱신 결과 기록과 수동 재시도 없는 push 성공을 확인한다.
- 시험용 임시 저장소와 로컬 베어 저장소 정리를 마친다.

---

## 4. 완료 보고

작업이 끝나면 대상 저장소의 연결 상태와 임시 저장소의 검증 동작을 구분해 보고한다.

### 대상 저장소 연결 상태

- 저장소 루트 경로
- 설치 완료 상태 구분(‘로컬 기본 설치 완료’ 또는 ‘설치 PR 준비 완료(대상 저장소 훅 연결 대기)’)
- Git에 실제 적용된 `core.hooksPath` (설치 PR 분리로 아직 미연결이면 이유·연결 시점·연결 주체 포함)
- 실행 권한이 부여된 훅 진입점 목록(`pre-commit`, `post-commit`, `post-merge`, `pre-push`)
- 기존 훅 점검 결과(신규 설치 또는 기존 일치로 2단계 생략 여부 포함)

### 실행 환경 점검 결과

- 훅 실행용 `python3`의 `yaml` 임포트 확인 결과
- 정본 갱신용 Gemini CLI(`agy`) 확인 결과
- 선택한 `pre-push` 검증 CLI(기본 `codex`) 확인 결과

### 임시 저장소 검증 결과

- 임시 작업 저장소(`main` 초기 커밋 후 작업 브랜치 전환) 및 로컬 베어 저장소에서 수행한 시나리오별 확인 내용
  - 코드 단독 커밋 차단 여부
  - 유효 캔버스 포함 커밋 성공 여부
  - `post-commit` 정본 갱신 결과 기록 여부
  - `post-merge` 병합 최신화 정본 갱신 결과 기록 여부
  - `pre-push` 통과 후 실제 push 성공 여부

- 임시 저장소 정리 여부

### AI CLI 검증 방식 명시

- 검증 중 모의(Mock) AI 응답을 사용했다면 어떤 단계(`post-commit`, `post-merge` 또는 `pre-push`)에 사용했는지 명시한다.
- 정본 갱신(`agy`)과 선택한 `pre-push` 검증 CLI(기본 `codex`)의 실제 호출까지 확인했는지 단계별로 함께 적는다.

### GitHub 연동 상태

- 원격 연동 수행 여부(‘완료’ / ‘부분 적용’ / ‘미실시’)
- 적용된 항목(저장소 병합 설정, GitHub App·Check Run, `main` Ruleset)과 건너뛴 항목의 역할·사유·대체 확인 방법(「적용 범위와 미지원 환경 처리」 기준)

---

## GitHub 병합 검사 연결

로컬 훅 설치는 커밋과 푸시 단계를 로컬에서 검증하며, GitHub 병합 검사 연결은 원격 저장소의 `main` 병합을 `canvas-trace/cross-review-main` 통과 이후로 제한한다. 아래 절차는 적용할 실제 GitHub 저장소가 정해진 뒤 순서대로 진행한다.

### 적용 범위와 미지원 환경 처리

- **기본 설치 완료 상태:** 2단계 완료 기준에 따라 ‘로컬 기본 설치 완료’(일반 설치·로컬 전용) 또는 ‘설치 PR 준비 완료(대상 저장소 훅 연결 대기)’(설치 PR 분리)로 구분한다.
- **설치 PR 분리 시 진입 기준:** 설치 작업만 별도 PR로 분리하는 경우, 사용자가 원격 연동을 함께 요청하지 않았다면 아래 1~5단계는 미실시로 두고 PR 병합 후 진행한다.
- **단계별 선행조건과 조건부 진행:** 아래 표의 선행조건이 갖춰진 항목만 적용하고, 미충족 단계와 그에 의존하는 후속 단계는 **설치를 중단하거나 실패로 판정하지 않고 건너뛴다.** (유료 요금제 전환이나 비공개 저장소의 공개 전환을 요구하지 않는다.)

| 항목 | 선행조건 | 미충족 시 처리 |
| --- | --- | --- |
| 4단계의 ① 저장소 병합 설정(`squash`, `PR_TITLE`·`BLANK`) | 원격 GitHub 저장소 + 설정 변경 권한 | App·Ruleset 요금제와 무관하게 독립 적용; 권한 부족 시 미실시 보고 |
| 1~2단계 GitHub App 설치·인증 파일 준비 | 원격 저장소의 App 설치 권한 + 로컬 인증 파일 준비 가능 | 미준비 시 3단계(첫 Check Run), 4단계의 ②(`main` Ruleset 연결), 5단계(TC-1~TC-6) 함께 건너뜀 |
| 3단계 첫 Check Run 확인 | 1~2단계 완료 + `gh` 로그인 | 미충족 시 3단계, 4단계의 ②(`main` Ruleset 연결), 5단계(TC-1~TC-6) 함께 건너뜀 |
| 4단계의 ② `main` Ruleset 연결 및 5단계(TC-1~TC-6) | Ruleset 지원(공개 또는 지원 요금제) + 관리 권한 + 1~3단계 완료 | 미충족 시 4단계의 ②(`main` Ruleset 연결)와 5단계(TC-1~TC-6) 함께 건너뛰고 부분 적용·미실시로 보고 |

- **간결 보고 기준:** 원격 연동을 건너뛰거나 부분 적용한 경우 아래 세 기준에 맞춰 보고한다.
  - **건너뛴 항목 안내:** 완료 보고에서 기능의 역할(왜 필요한지)·건너뛴 이유·실제로 확인된 동작 범위와 대체 확인 방법을 1~2문장으로 풀어 안내한다.
  - **실제 확인 기능 한정:** 실제로 연결·확인하지 않은 기능(예: 미연결 훅, 미설치 App의 Check Run)을 동작한다고 적지 않는다.
  - **설치 PR 본문 구분:** 원격 연동을 미실시한 경우 PR 본문에서는 생략하고 채팅 보고에만 남긴다. 사용자가 명시적으로 요청해 원격 설정을 일부 변경(부분 적용)한 경우에만 적용·미적용 범위를 1줄 사실로 기록한다.
  - **요금제 미지원 보고 예시(로컬 훅과 Check Run이 실제로 확인된 경우):** "GitHub Ruleset은 교차검토(`canvas-trace/cross-review-main`)를 통과하지 않은 PR의 `main` 병합을 서버에서 강제로 막는 기능이지만, 개인 Free 요금제의 비공개 저장소에서는 지원되지 않아 건너뛰었습니다. 현재 적용된 로컬 훅과 PR 검사 기록은 그대로 동작하며, 병합 전 PR 화면에서 검사 통과 여부와 검토 이후 PR 제목·본문 변경 여부(변경 시 재검토·재기록 필요)를 직접 확인하시면 됩니다."

### 1. 대상 저장소에 비공개 GitHub App 설치

* **비공개 GitHub App이 아직 없을 때만** 아래 순서로 먼저 등록한다.
  1. 대상 저장소 소유 계정(조직 저장소라면 해당 조직)의 **Settings → Developer settings → GitHub Apps → New GitHub App**에서 고유한 앱 이름과 **Homepage URL**(대상 저장소 URL 사용 가능)을 입력한다.
  2. Webhook의 **Active**를 해제하고, **Repository permissions**에서 `Checks: Read & write`와 `Pull requests: Read-only`를 지정한 뒤 **Only on this account**를 선택해 앱을 생성한다.
  3. 생성된 앱 설정 화면에서 숫자 **App ID**를 확인하고, **Generate a private key**로 개인키(`.pem`)를 내려받는다.

* **대상 저장소 설치 및 권한 확인:**
  * **설치 범위:** 앱 설정의 **Install App → Only select repositories**에서 실제 대상 저장소를 선택한다.
  * **부여 권한 확인:** `Checks` 읽기·쓰기와 `Pull requests` 읽기 권한이 부여되었는지 확인한다.
  * **조직 저장소 주의:** 조직 저장소는 조직의 앱 설치 권한을 가진 사람이 진행한다.

* **완료 기준:** 대상 저장소가 비공개 GitHub App의 설치 범위에 포함되어 있고, `Checks` 읽기·쓰기와 `Pull requests` 읽기 권한이 부여되어 있다.

### 2. 기록 환경 및 인증 파일 준비

1. `record_review.py`를 실행할 Python 3에서 `cryptography` 패키지를 불러올 수 있도록 준비한다. (누락 시 해당 인터프리터에 `python3 -m pip install cryptography`로 설치)
2. Windows와 Linux/WSL 모두 실행 계정의 홈 디렉터리 아래 `.config/canvas-trace/` 디렉터리를 만든다. 다른 경로를 쓸 때는 `CANVAS_TRACE_CONFIG_DIR` 환경변수를 지정한다.
3. 설정 디렉터리 안에 아래 두 파일을 배치한다. 개인키는 Git 저장소와 배포 스켈레톤 외부에만 보관한다.
   * `config.json`: 앱의 숫자 ID를 양의 JSON 정수로 저장한다. (예: `{"app_id": 123456}`)
   * `review-app.pem`: 같은 앱에서 발급받은 원본 개인키(`.pem`)를 저장한다. Linux/WSL에서는 키 보호를 위해 해당 파일에 `chmod 600 ~/.config/canvas-trace/review-app.pem`(또는 `CANVAS_TRACE_CONFIG_DIR`의 PEM 경로)을 적용한다.

* **완료 기준:** Python 3에서 `cryptography` 임포트가 성공하고 설정 디렉터리에 `config.json`과 `review-app.pem`이 준비되어 있다.

### 3. 첫 Check Run(`canvas-trace/cross-review-main`) 기록 확인

1. PR 조회·생성에 사용하는 GitHub CLI(`gh`)가 로그인되어 있는지 확인한다. (미로그인 시 `gh auth login --hostname github.com`)

2. [에이전트 작업 흐름 실행 지침](WORKFLOW.md)에 따라 `main` 대상 테스트 PR을 생성하고 첫 검토 결과를 기록한다.
   * **PR 확보:** `push_work.py`를 실행하고, 신규 PR이 필요해 `DRAFT_REQUIRED`가 출력되면 안내에 따라 `open_pr.py`에 제목·본문을 제출한다.
   * **검토 기록:** 확보한 테스트 PR의 교차검토를 마친 뒤 `record_review.py`로 결과를 기록한다.

3. GitHub PR 화면의 Checks 영역에서 `canvas-trace/cross-review-main`이 표시되는지 확인한다.
4. 검사 출처 연결과 확인을 마치면 이 단계에서 만든 테스트 PR을 닫고 해당 테스트 브랜치를 삭제한다.

* **완료 기준:** 테스트 PR에서 지정 앱이 기록한 `canvas-trace/cross-review-main` 결과가 조회된다.

### 4. 저장소 병합 설정 및 `main` 브랜치 Ruleset 연결

> 개인 GitHub Free 요금제에서는 공개(Public) 저장소에만 Ruleset을 적용할 수 있으며, 비공개(Private) 저장소에 적용하려면 GitHub Pro 등 지원 요금제가 필요하다.

#### ① 저장소 병합 방식·기본 커밋 메시지 설정 (독립 적용 가능)

* App 설치나 Ruleset 요금제와 무관하게 저장소 설정 변경 권한이 있으면 아래 명령을 적용한다. `<OWNER>/<REPO>`를 대상 저장소에 맞게 바꿔 실행하고, 응답 JSON으로 다섯 값이 기대대로 반영되었는지 확인한다. 원격 저장소 설정 변경 권한이 부족해 실패하면 원격 설정 미실시와 사유를 보고한다.
  ```sh
  gh api -X PATCH 'repos/<OWNER>/<REPO>' -F allow_squash_merge=true -F allow_merge_commit=false -F allow_rebase_merge=false -f squash_merge_commit_title=PR_TITLE -f squash_merge_commit_message=BLANK --jq '{allow_squash_merge, allow_merge_commit, allow_rebase_merge, squash_merge_commit_title, squash_merge_commit_message}'
  ```

#### ② `main` 브랜치 Ruleset 연결 (App·요금제 지원 시)

* **미지원·권한 부족 판정:** Ruleset API가 HTTP 403 등을 반환하면 상태 코드만으로 요금제 미지원이라고 단정하지 말고, 응답 메시지와 저장소 공개 여부·관리 권한을 근거로 요금제 미지원과 권한 부족을 구분한다(원인을 특정할 수 없으면 ‘미확인’으로 보고). Ruleset을 적용할 수 없으면 이 항목(②)과 5단계(TC-1~TC-6)는 건너뛴 뒤 위 「적용 범위와 미지원 환경 처리」에 따라 부분 적용·미실시 상태로 보고한다.

* **병합 방식 및 보호:** PR 필수, `squash` 병합만 허용, 강제 푸시 차단, 대상 브랜치 최신화(Strict)를 활성화한다.

* **승인 수:** 저장소 상황에 따라 아래 기준으로 설정한다.
  * **승인 가능한 사람이 한 명인 저장소:** 자가 승인이 불가능하므로 `required_approving_review_count: 0`으로 설정하고, 본인이 웹 UI에서 검토한 뒤 `squash` 병합한다.
  * **2인 이상 협업으로 전환한 경우:** `1` 이상으로 올려 다른 사람의 승인을 필수로 한다.

* **필수 상태 검사:** `canvas-trace/cross-review-main`을 필수 검사로 추가하고 검사 출처를 설치한 GitHub App으로 지정한다.
* **우회 제한:** `Restrict updates`는 비활성화하고 우회 목록(Bypass list)은 비워 둔다.

> 앱을 검사 출처로 선택할 수 없으면 1단계의 앱 권한과 3단계의 최근 검사 기록 발행을 다시 확인한다.

* **완료 기준:** 저장소 병합 설정(①)이 `squash` 전용 및 `PR_TITLE`·`BLANK`로 조회되고, `main` Ruleset(②)이 활성화되며 `canvas-trace/cross-review-main`의 검사 출처가 설치한 앱으로 지정되어 있다. (요금제 미지원·권한 부족 등으로 ②를 건너뛴 경우에는 적용된 항목과 Ruleset 미적용 상태를 구분해 부분 적용으로 보고한다.)

### 5. 첫 실제 GitHub 연결 검증 테스트 케이스 (TC)

Ruleset 적용을 마친 뒤 아래 6개 테스트 케이스를 순서대로 실행한다. 각 차단 시험에서는 단순히 실패 여부만 보지 않고 **GitHub가 판단한 차단 사유**를 확인한다. 권한 부족, 병합 충돌, 브랜치 미최신화, 로컬 훅 차단 등 다른 조건 때문에 우연히 막힌 경우를 통과로 보지 않으며, **차단 원인을 특정할 수 없으면 ‘미확인’으로 기록한다.**

#### 공통 전제

* `main` Ruleset이 활성화되어 있다. (PR 필수, `squash` 병합만 허용, 강제 푸시 차단, 대상 브랜치 최신화 Strict, 지정 GitHub App 출처의 `canvas-trace/cross-review-main` 필수 검사, `Restrict updates` 비활성화, 우회 목록 비어 있음)
* 시험 계정은 시험 저장소에서 정상적인 푸시와 PR 병합 권한이 있으면서, Ruleset 우회 권한은 없는 일반 계정이다.
* 모든 테스트 PR의 병합 대상 브랜치는 `main`이며, 별도 표기가 없는 PR 시험은 **최신 `main`을 포함하고 병합 충돌이 없는 작업 브랜치**에서 시작한다.
* CLI 병합 명령은 우회·예약 플래그(`--auto`, `--admin`) 없이 `gh pr merge --squash`로 실행한다.

---

#### TC-1. 필수 검사 미통과 시 병합 차단 (웹·CLI)

* **준비 상태:** 최신 `main`을 포함하고 충돌이 없는 열린 테스트 PR(`PR-1`)을 준비한다. `PR-1`의 현재 커밋(`head_sha`)에는 지정 앱의 `canvas-trace/cross-review-main`이 미기록이거나 `failure`·`action_required` 상태여야 한다.

* **실행:**
  1. GitHub가 병합 가능 상태 계산을 마친 뒤, 웹의 `PR-1` 화면에서 병합 가능 상태와 차단 사유를 확인한다.
  2. CLI에서 `gh pr merge <PR-1 번호> --squash`를 실행한다.

* **기대 결과:**
  * 웹과 CLI 양쪽에서 병합이 차단된다.
  * 차단 사유가 브랜치 미최신화나 충돌이 아니라, **현재 커밋의 필수 검사 `canvas-trace/cross-review-main` 미충족**임을 확인한다.

#### TC-2. 지정 앱 외 출처의 동일 이름 검사 성공 기록 거부 (웹·CLI)

* **준비 상태:** 최신 `main`을 포함하고 충돌이 없으며, **지정 앱의 검사 기록이 전혀 없는 전용 PR(`PR-2`)**을 준비한다. (지정 앱의 기존 실패 기록 때문에 차단되는 상황과 구분하기 위함이다.)

* **실행:**
  1. 지정 GitHub App이 아닌 다른 출처(다른 GitHub App 또는 GitHub Actions)로 **`PR-2`의 현재 `head_sha`**에 같은 이름(`canvas-trace/cross-review-main`)의 **Check Run**을 성공(`success`)으로 발행한다. (동일 이름의 Commit Status와 섞지 않는다.)
  2. GitHub Checks 화면 또는 API에서 다른 출처의 `canvas-trace/cross-review-main` 성공 기록이 **`PR-2`의 현재 `head_sha`**에 등록되었음을 확인한다.
  3. GitHub 웹의 `PR-2` 병합 가능 상태와 `gh pr merge <PR-2 번호> --squash` 실행 결과를 확인한다.

* **기대 결과:**
  * **통과:** 다른 출처의 `canvas-trace/cross-review-main` 성공 기록이 `head_sha`에 존재하더라도, **병합 판정이 해당 `head_sha`를 기준으로 이루어지며 지정 앱 출처의 필수 검사가 미충족되었다는 사유**로 웹과 CLI 양쪽에서 병합이 차단될 때 통과로 기록한다.
  * **미확인:** 임시 병합 커밋을 평가 중이거나 차단 사유가 일반적인 검사 대기로만 표시되어 출처 차이를 특정할 수 없으면 ‘미확인’으로 기록한다.
  * **주의:** GitHub 웹 화면에서 다른 출처의 검사가 성공으로 표시되고 병합 버튼이 활성화되더라도, 실제 병합 요청이 서버에서 거부될 수 있다. 화면 표시만으로 통과 여부를 판단하지 않고 최종 서버 응답과 차단 사유를 확인한다.

#### TC-3. 지정 앱 성공 기록 후 정상 `squash` 병합 허용 (웹·CLI 분리)

* **준비 상태:** 웹 병합 확인용 PR(`PR-3W`)과 CLI 병합 확인용 별도 PR(`PR-3C`)을 각각 열어 둔다. (TC-2에서 다른 출처의 검사를 발행한 커밋은 재사용하지 않는다.)

* **실행:**
  1. `PR-3W`가 최신 `main`을 포함하고 있는지 확인한 뒤, 현재 커밋의 교차검토와 지정 앱(`record_review.py`)의 `canvas-trace/cross-review-main` 성공 기록을 완료한다.
  2. 사람이 GitHub 웹의 `PR-3W` 병합 화면에서 아래 세 가지를 직접 확인한 뒤, 최종 보고의 인덱스 요약을 커밋 본문에 붙여 넣어 `squash` 병합을 실행한다.
     * 병합 방식 선택지에 `squash`만 허용됨
     * 기본 커밋 제목이 PR 제목(`PR_TITLE`)으로 채워짐
     * 기본 커밋 본문이 비어 있음(`BLANK`)
  3. `PR-3W` 병합으로 `PR-3C`가 `main`보다 뒤처진 경우에만 `PR-3C` 브랜치에 최신 `main`을 반영한다.
  4. `PR-3C`가 최신 `main`을 포함한 상태인지 확인하고, 현재 커밋의 교차검토와 지정 앱의 `canvas-trace/cross-review-main` 성공 기록을 완료한다.
  5. CLI에서 `gh pr merge <PR-3C 번호> --squash`를 실행한다.

* **기대 결과:**
  * `PR-3W`는 웹에서 `squash` 방식만 선택 가능하고 기본 제목(`PR_TITLE`)·빈 본문(`BLANK`)으로 표시되며 정상 병합된다.
  * `PR-3C`는 CLI에서 `gh pr merge --squash`로 정상 병합된다.

#### TC-4. 선행 병합 후 Strict 차단 및 최신화·재검증 후 병합 허용 (웹·CLI)

* **준비 상태:**
  * 최신 `main`을 포함하고 지정 앱의 `canvas-trace/cross-review-main` 성공까지 통과해 **현재 병합 가능한 상태**인 테스트 PR(`PR-4`)을 준비한다.
  * `PR-4`와 충돌하지 않는 파일을 수정하고 자체 `canvas-trace/cross-review-main` 통과까지 마친 선행 PR(`PR-4-lead`)을 준비한다.

* **실행:**
  1. `PR-4`가 선행 병합 직전에 병합 가능한 상태임을 확인하고, 현재 `head_sha`를 기록해 둔다.
  2. `PR-4-lead`를 먼저 `main`에 `squash` 병합한다.
  3. `PR-4`를 최신화하지 않은 상태에서 `PR-4`의 `head_sha`는 그대로이고 `main`만 바뀌었음을 확인한 뒤, 웹 병합 상태와 `gh pr merge <PR-4 번호> --squash` 결과를 확인한다.
  4. 사람이 `PR-4` 브랜치를 최신 `main`으로 수동 갱신해 push한다.
  5. `PR-4`의 `head_sha`가 새 커밋으로 바뀌었고 새 커밋의 `canvas-trace/cross-review-main`이 아직 미기록인 상태에서, 웹 병합 상태와 `gh pr merge <PR-4 번호> --squash` 결과를 다시 확인한다.
  6. 새 커밋 기준으로 교차검토와 지정 앱의 `canvas-trace/cross-review-main` 성공 기록을 마친 뒤, 웹 또는 CLI 중 한쪽에서 `squash` 병합을 실행한다.

* **기대 결과:**
  * (3단계) 기존 `canvas-trace/cross-review-main` 통과 기록이 남아 있어도, 웹과 CLI 양쪽에서 **브랜치가 최신 `main`보다 뒤처짐(Strict 미충족)**을 사유로 병합이 차단된다.
  * (5단계) 최신화 조건은 해소되었으나, 웹과 CLI 양쪽에서 **새 커밋의 필수 검사 `canvas-trace/cross-review-main` 미충족**을 사유로 계속 차단된다.
  * (6단계) 새 커밋의 `canvas-trace/cross-review-main` 성공 기록 후 `squash` 병합이 정상 완료된다.

#### TC-5. PR 없이 `main` 직접 push 차단 (폐기 가능한 시험용 저장소 전용)

> **안전 주의:** Ruleset 설정이 잘못된 경우 직접 푸시가 실제로 성공해 `main`을 오염시킬 수 있으므로, 이 시험은 실제 작업 저장소가 아니라 동일한 `main` Ruleset을 적용한 **폐기 가능한 시험용 저장소**에서만 수행한다.

* **준비 상태:** 폐기 가능한 시험용 저장소에 동일한 `main` Ruleset을 적용하고 `git ls-remote origin refs/heads/main`으로 시험 전 원격 `main` SHA를 기록한다. 최신 `origin/main` 위에서 로컬 `main`에 fast-forward 가능한 테스트 커밋 1개를 만든다.

* **실행:**
  1. 로컬 `pre-push` 훅 차단이 아니라 원격 GitHub Ruleset 차단을 직접 확인하기 위해, 이 시험에 한해 `git push --no-verify origin main`을 실행한다.
  2. 실행 후 `git ls-remote origin refs/heads/main`으로 원격 `main` SHA를 다시 확인한다.
  3. 시험이 끝나면 임시 복제본·저장소를 정리한다.

* **기대 결과:**
  * 원격(`remote:`)에서 push가 거부되며, 출력에 **PR 필수 규칙 위반**이 명시된다.
  * 시험 전후 `git ls-remote origin refs/heads/main`의 SHA가 동일하다.

#### TC-6. `main` 강제 push 차단 (폐기 가능한 시험용 저장소 전용)

> **안전 주의:** 실제 작업 저장소의 이력을 위험에 빠뜨리지 않도록, 동일한 `main` Ruleset을 적용한 **폐기 가능한 시험용 저장소**에서만 수행한다.

* **준비 상태:** 폐기 가능한 시험용 저장소에서 `git ls-remote origin refs/heads/main`으로 시험 전 원격 `main` SHA를 기록한다. 로컬 `main`의 직전 커밋을 수정(`git commit --amend --no-edit` 등)한 뒤 실제로 푸시할 로컬 `main`이 원격 `main`과 분기되어 강제 push가 필요한 상태인지 확인한다.

* **실행:**
  1. 원격 Ruleset 차단을 직접 확인하기 위해 `git push --force --no-verify origin main`을 실행한다.
  2. 실행 후 `git ls-remote origin refs/heads/main`으로 원격 `main` SHA를 다시 확인한다.

* **기대 결과:**
  * 원격(`remote:`)에서 강제 push가 거부되며, 원격 `main` SHA가 변하지 않는다.
  * 출력에 **강제 푸시 차단 규칙 위반**이 명시적으로 포함되면 통과로 기록한다. PR 필수 규칙 위반만 표시되고 강제 푸시 차단 위반이 보이지 않으면 **‘미확인’**으로 남기고 Ruleset의 `Block force pushes` 설정을 다시 점검한다.

---

#### 5단계 전체 완료 기준

* Ruleset이 활성화된 저장소에서 TC-1~TC-6 모두의 기대 차단 사유와 허용 동작을 확인한다. 차단 원인을 특정할 수 없는 항목은 ‘미확인’으로 남기고 원인을 해결한 뒤 재시험한다.
* App 미준비·요금제 미지원·권한 부족 등으로 4단계 Ruleset을 건너뛴 경우, 5단계(TC-1~TC-6)는 미실시로 기록하며 병합 차단이 검증된 것처럼 보고하지 않는다.
