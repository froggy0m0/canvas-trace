# 마크다운 문서 구조·가독성 자료 수집

마크다운 문서의 구조와 가독성 원칙을 정리하기 위해 1차 출처에서 직접 조회·수집한 8개 항목의 참고 근거 메모다. 실제 실행 규칙 정본은 [WORKFLOW.md](../../skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md)의 「공통 가독성·문체 가이드」를 따른다.
각 항목은 **분야 구분자**([공통], [Technical Writing], [IA]), **확인된 1차 원문 출처·규칙**, **한국어 전/후 예시**로 정리하고, 필요한 항목에 **'자체 적용'** 항목을 덧붙인다. (전/후 예시는 원문 규칙을 한국어 실무 상황에 맞춰 작성한 참고 예시이며 원문 직역 인용은 아니다.)

---

## 검토 대상 범위

* **주요 대상:** 운영 문서(`WORKFLOW.md`, `hook-setup.md`), 정본·캔버스, PR 설명, 설계·결정 기록(`workflow-decisions.md`), README

---

## 1. [공통] 여러 분야에서 공통으로 언급되는 후보 (3개)

* **[공통] 한 블록 한 주제 (청킹)**
  * **1차 원문 출처:**
    * Google Technical Writing, [Paragraphs](https://developers.google.com/tech-writing/one/paragraphs) — "Focus each paragraph on a single topic"
    * NN/g, [How Chunking Helps Content Processing](https://www.nngroup.com/articles/chunking/) — "Chunking Text Content"
  * **원문 확인 규칙:** 문단 하나를 독립된 논리 단위로 만들고 한 주제에 집중한다. 주제와 직접 관계없는 문장은 삭제하거나 다른 문단으로 옮기고, 짧은 문단·소제목·목록·여백으로 관련 정보를 묶는다.
  * **참고 예시 (전 → 후):**
    * 전:
      ```markdown
      배포 전 통합 테스트를 실행한다. 장애가 발생하면 이전 버전으로 복구한다.
      ```
    * 후:
      ```markdown
      배포 전 통합 테스트를 실행한다.

      장애가 발생하면 이전 버전으로 복구한다.
      ```

* **[공통] 핵심 먼저 · 앞 배치**
  * **1차 원문 출처:**
    * Google Technical Writing, [Paragraphs](https://developers.google.com/tech-writing/one/paragraphs) — "Write a great opening sentence"
    * NN/g, [Inverted Pyramid: Writing for Comprehension](https://www.nngroup.com/articles/inverted-pyramid/) — "How to Write in the Inverted Pyramid Style"
    * Google Style Guide, [Sentence structure](https://developers.google.com/style/sentence-structure) — 조건·목적 선배치
    * Google Style Guide, [Cross-references and linking](https://developers.google.com/style/cross-references) — "Write descriptive link text" → "Descriptive phrases as link text"
  * **원문 확인 규칙:** 문단과 절에서는 첫 문장에 중심 내용을 두고 보충 근거는 중요도 순으로 뒤에 배치한다. 개별 지시 문장에서는 독자가 적용 여부를 먼저 판단할 수 있게 적용 조건과 실행 목적을 동작 앞에 둔다. 링크 문구는 목적지를 설명하는 짧은 문구로 쓰고 중요한 단어를 앞에 둔다. (단계별 절차는 실행 순서 우선)
  * **참고 예시 (전 → 후):**
    * 전: "캐시 응답 지연을 발견해 로그를 분석했고, 오류율도 높아 배포를 중단했다."
    * 후: "배포를 중단했다. 캐시 응답 지연을 발견해 로그를 분석했고, 오류율도 높았다."

* **[공통] 목록 구조화 · 병렬성**
  * **1차 원문 출처:**
    * Google Technical Writing, [Lists and tables](https://developers.google.com/tech-writing/one/lists-and-tables) — "Choose the correct type of list", "Keep list items parallel"
    * Google Style Guide, [Lists](https://developers.google.com/style/lists) — "Types of lists", "Parallel syntax"
  * **원문 확인 규칙:** 순서를 바꾸면 의미가 달라지는 항목은 번호 목록, 순서가 무관한 항목은 불릿 목록으로 쓴다. 같은 목록의 항목은 문법 형태·논리적 범주·문장부호를 맞춘다.
  * **참고 예시 (전 → 후):**
    * 전:
      ```markdown
      - 서버 중지
      - 설정 파일을 수정한다.
      - 마지막으로 서버 재시작
      ```
    * 후:
      ```markdown
      1. 서버를 중지한다.
      2. 설정 파일을 수정한다.
      3. 서버를 재시작한다.
      ```

---

## 2. [Technical Writing] 목록·표·제목·서식 후보 (4개)

* **[Technical Writing] 라벨형 목록 + 도입 문장**
  * **1차 원문 출처:**
    * Google Style Guide, [Lists](https://developers.google.com/style/lists) — "Introductory sentences for lists", "Description lists that use run-in headings"
    * Google Style Guide, [Tables](https://developers.google.com/style/tables) — "Introductory sentences for tables"
  * **원문 확인 규칙:** 여러 용어·개념을 설명할 때 항목 앞에 라벨을 두는 설명 목록을 사용할 수 있으며, 라벨 뒤 구분자는 콜론이나 마침표로 통일한다. 목록에는 보통 완전한 도입 문장을 붙이되 바로 앞 제목만으로 맥락이 충분하면 생략할 수 있다. 표에는 목적을 설명하는 완전한 도입 문장을 붙인다.
  * **자체 적용:** 한 항목에 조건·형식·예외가 여럿 붙으면 상위 불릿에 한 줄 도입을 두고 하위 목록을 `**라벨:** 설명` 형태로 분리한다. (하위 목록 강제나 고정 라벨 명명법은 원문 규정이 아니다.)
  * **참고 예시 (전 → 후):**
    * 전:
      ```markdown
      - 재시도는 일시적 오류에 적용하고 최대 3회이며 인증 오류는 제외한다.
      ```
    * 후:
      ```markdown
      - **재시도 정책:** 일시적 오류에 한해 재시도를 적용한다.
        - **횟수:** 최대 3회까지 재시도한다.
        - **예외:** 인증 오류는 재시도하지 않는다.
      ```

* **[Technical Writing] 목록 vs 표 선택**
  * **1차 원문 출처:**
    * Google Style Guide, [Tables](https://developers.google.com/style/tables) — "List or table?", "Places not to use tables", "Responsive tables"
    * Plain Language Guidelines (GSA 아카이브), [Use tables to make complex material easier to understand](https://raw.githubusercontent.com/GSA/plainlanguage.gov/main/_pages/guidelines/design/use-tables-to-make-complex-material-easier-to-understand.md) — 본문 및 "Examples" → "If-then table"
  * **원문 확인 규칙:** 표는 행·열 관계에 의미가 있는 자료에 사용한다. 한 열짜리 나열이나 긴 단순 목록을 공간 절약용 표로 만들지 않는다. 복잡한 조건과 결과를 명확히 전달하는 데 조건–결과표(If-then table)가 유용하다.
  * **원문 확인 메모:** Google은 가능하면 화면 크기에 대응하는 표 CSS를 사용하도록 권고한다. 마크다운 표의 반응형 동작은 뷰어의 CSS 지원에 달려 있다.
  * **참고 예시 (전 → 후):**
    * 전: "일시적 오류는 최대 3회 재시도 후 실패하면 알림을 보낸다. 인증 오류는 재시도하지 않고 토큰을 갱신한다. 권한 오류는 재시도하지 않고 요청을 차단한다."
    * 후:
      ```markdown
      오류 유형별 재시도 여부와 후속 조치는 다음과 같다.

      | 오류 유형 | 재시도 | 후속 조치 |
      |---|---|---|
      | 일시적 오류 | 최대 3회 | 실패 시 알림 전송 |
      | 인증 오류 | 안 함 | 토큰 갱신 |
      | 권한 오류 | 안 함 | 요청 차단 |
      ```

* **[Technical Writing] 소제목과 제목 계층**
  * **1차 원문 출처:**
    * Google Style Guide, [Headings and titles](https://developers.google.com/style/headings) — "Heading and title text", "Hierarchy and structure"
    * Plain Language Guidelines (GSA 아카이브), [Add useful headings](https://raw.githubusercontent.com/GSA/plainlanguage.gov/main/_pages/guidelines/organize/add-useful-headings.md) — "Types of headings", "Add page-level structure", "Be concise and descriptive"
  * **원문 확인 규칙:** 제목만으로 내용을 예측할 수 있게 구체적으로 쓴다. 독자가 실제로 묻는 질문을 알면 질문형 제목이 유용하다. 제목은 논리적 계층으로 구성하고 단계를 건너뛰지 않으며, 글자 크기를 바꾸려고 제목 단계를 선택하지 않는다.
  * **참고 예시 (전 → 후):**
    * 전:
      ```markdown
      ## 운영
      #### 기타
      배포 실패 시 이전 버전으로 복구한다.
      ```
    * 후:
      ```markdown
      ## 운영
      ### 배포 실패 시 어떻게 복구하는가?
      배포 실패 시 이전 버전으로 복구한다.
      ```

* **[Technical Writing] 서식 역할 분리 (백틱 · 볼드 · 이탤릭)**
  * **1차 원문 출처:**
    * Google Style Guide, [Text-formatting summary](https://developers.google.com/style/text-formatting) — "Bold", "Italic"
    * Google Style Guide, [Code in text](https://developers.google.com/style/code-in-text) — 도입부, "Some specific items to put in code font"
  * **원문 확인 규칙:** 파일명·명령어·코드 식별자·설정값 등은 코드 서식으로 표시해 문자열 경계를 분명하게 한다. Google 원문은 볼드를 UI 요소와 문장 앞 라벨에 사용하고 강조용 볼드는 금지하며, 이탤릭은 절제하고 중요성은 가능한 한 문구 자체로 전달한다.
  * **자체 적용:**
    * **백틱:** Google 원문의 코드 서식 기준을 바탕으로 파일명·명령어·코드 식별자·상태값·설정값과 마크다운 문법 리터럴 예시에 사용한다. (원문은 코드 서식 대상을 비한정 목록으로 다룬다.)
    * **볼드:** Google 원문의 강조 금지 기준을 완화해, 마크다운 스캔 편의를 위해 항목 제목·라벨·핵심어에 볼드를 허용한다. (단, 문장 전체 남발은 지양한다.)
  * **참고 예시 (전 → 후):**
    * 전:
      ```markdown
      **config.yaml**에서 *retry_count*를 **3**으로 설정한다. **반드시 적용 전에 확인한다.**
      ```
    * 후:
      ```markdown
      `config.yaml`에서 `retry_count`를 `3`으로 설정한다. 적용 전에 값을 반드시 확인한다.
      ```

---

## 3. [IA] 여백·시각적 분리 후보 (1개)

* **[IA] 여백·시각적 분리 (White Space / Law of Proximity)**
  * **1차 원문 출처:**
    * NN/g, [Proximity Principle in Visual Design](https://www.nngroup.com/articles/gestalt-proximity/) — "Place Related Elements near Each Other"
    * NN/g, [How Chunking Helps Content Processing](https://www.nngroup.com/articles/chunking/) — "Chunking Text Content"
  * **원문 확인 규칙:** 관련 요소는 가깝게, 서로 다른 그룹은 더 멀리 배치해 여백 차이로 정보의 묶음과 경계를 드러낸다. 제목은 앞 절의 본문보다 자신이 설명하는 본문에 가깝게 둔다.
  * **자체 적용:** 마크다운 소스에서는 하위 목록이 없는 일반 불릿 사이에는 빈 줄을 넣지 않고, 하위 목록을 포함한 최상위 항목 묶음이나 문단·목록 같은 서로 다른 블록 사이에 빈 줄을 둔다. (NN/g 근접성 원칙을 참고한 소스 편집 기준)
  * **참고 예시 (전 → 후 — 마크다운 소스에서 그룹 경계 구분):**
    * 전:
      ```markdown
      - **배포 전:**
        - 통합 테스트 실행
        - 설정값 확인
      - **배포 후:**
        - 헬스체크 확인
        - 오류율 모니터링
      ```
    * 후:
      ```markdown
      - **배포 전:**
        - 통합 테스트 실행
        - 설정값 확인

      - **배포 후:**
        - 헬스체크 확인
        - 오류율 모니터링
      ```

---

## 4. 제외 검토 후보 (초기 선별 및 원문 대조 후 제외)

아래 항목은 한국어·실무 환경과 맞지 않거나 과잉 규칙으로 판단해 채택 후보에서 제외한 항목이다.

* **[Technical Writing] 제외 검토**
  * **제목 대소문자 규칙 (sentence case):** 한글 자체에는 대소문자 구분이 없음
  * **마크다운 제목 내 번호 금지 (`## 1. ~` 형태):** 본문 번호 목록이 아니라 섹션 제목에 숫자를 쓰지 말라는 규칙으로, 단계 탐색이나 기존 템플릿 구조와 충돌
  * **단일 항목 목록 금지:** 템플릿·확장용 목록(`WORKFLOW.md` 캔버스 템플릿 등)과 충돌
  * **고정 수치 강제 (15~20단어, 중첩 2~3단계, 속성 3개 이상 표):** 한국어에서는 수치 대신 실제 가독성·모호성으로 판단
  * **긴 문서 개요·목차 강제:** 길이 기준이 모호해 짧은 문서에도 불필요한 목차가 붙는 부작용 유발

* **[IA] 제외 검토**
  * **F-패턴 독립 규칙:** 청킹·소제목·앞 배치 원칙과 역할 중복
  * **문서 주 목적 구분 (Diátaxis):** 역할이 이미 정해진 저장소 문서(`WORKFLOW.md`, 정본, PR 등)에서는 실익이 작고 분류 고민만 증가
