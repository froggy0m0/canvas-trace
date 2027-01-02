"""Verify workflow section links in the repository's root AGENTS.md."""

import re
import unittest
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = "skills/setup-canvas-trace/assets/canvas-trace/WORKFLOW.md"


class AgentsLinksTests(unittest.TestCase):
    def test_루트_AGENTS의_WORKFLOW_절_링크가_모두_실제_제목을_가리킨다(self):
        # Given: 루트 AGENTS.md가 참조하는 WORKFLOW.md 섹션 앵커와 WORKFLOW.md 본문
        agents = (ROOT_DIR / "AGENTS.md").read_text(encoding="utf-8")
        workflow = (ROOT_DIR / WORKFLOW_PATH).read_text(encoding="utf-8")
        linked_anchors = set(re.findall(rf"\]\({re.escape(WORKFLOW_PATH)}#([^\s)]*)\)", agents))

        # When: WORKFLOW.md의 코드 블록을 제외한 실제 헤딩에서 앵커 목록을 추출
        workflow = re.sub(r"^[ \t]*```[^\n]*\n.*?^[ \t]*```[ \t]*$", "", workflow, flags=re.M | re.S)
        headings = re.findall(r"^ {0,3}#{1,6}[ \t]+(.+)$", workflow, flags=re.M)
        heading_anchors = set()
        for heading in headings:
            title = re.sub(r"[ \t]+#+[ \t]*$", "", heading).strip()
            anchor = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
            unique_anchor = anchor
            suffix = 1
            while unique_anchor in heading_anchors:
                unique_anchor = f"{anchor}-{suffix}"
                suffix += 1
            heading_anchors.add(unique_anchor)

        # Then: 링크가 하나 이상 존재하고 모든 앵커가 실제 헤딩에 포함되어야 함
        self.assertTrue(linked_anchors, "AGENTS.md에 WORKFLOW.md 섹션 링크가 없습니다.")
        missing_anchors = linked_anchors - heading_anchors
        self.assertEqual(missing_anchors, set(), "유효하지 않은 WORKFLOW.md 앵커가 있습니다.")
