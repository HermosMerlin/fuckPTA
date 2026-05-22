from __future__ import annotations

import unittest
from typing import cast

from playwright.sync_api import Page
from pta_client import PTAClient
from pta_models import ProblemRow


class FakeAnswerButton:
    def __init__(self, text: str, *, visible: bool = True, enabled: bool = True) -> None:
        self.text: str = text
        self.visible: bool = visible
        self.enabled: bool = enabled
        self.clicked: bool = False

    def is_visible(self) -> bool:
        return self.visible

    def is_enabled(self) -> bool:
        return self.enabled

    def inner_text(self) -> str:
        return self.text

    def text_content(self) -> str:
        return self.text

    def get_attribute(self, _name: str) -> str:
        return ""

    def click(self) -> None:
        self.clicked = True


class FakeAnswerPage:
    def __init__(self, buttons: list[FakeAnswerButton], events: list[str]) -> None:
        self.buttons: list[FakeAnswerButton] = buttons
        self.events: list[str] = events

    def query_selector_all(self, selector: str) -> list[FakeAnswerButton]:
        self.events.append(f"query:{selector}")
        return self.buttons

    def evaluate(self, _script: str, button: FakeAnswerButton) -> None:
        self.events.append(f"evaluate:{button.text}")
        button.clicked = True

    def wait_for_timeout(self, milliseconds: int) -> None:
        self.events.append(f"wait:{milliseconds}")


class RecordingPTAClient(PTAClient):
    def __init__(self, buttons: list[FakeAnswerButton]) -> None:
        super().__init__()
        self.events: list[str] = []
        self.page = cast(Page, cast(object, FakeAnswerPage(buttons, self.events)))

    def enter_problem_set(self, set_id: str) -> None:
        self.events.append(f"enter:{set_id}")

    def goto_preferred_problem_type(self) -> None:
        self.events.append("goto-preferred-type")

    def list_problems_in_table(self, set_id: str = "") -> list[ProblemRow]:
        self.events.append(f"parse-table:{set_id}")
        return []


class PTAClientProblemFetchTests(unittest.TestCase):
    def test_list_problems_enters_answering_before_type_and_table_parse(self) -> None:
        start = FakeAnswerButton("开始答题")
        client = RecordingPTAClient([start])

        rows = client.list_problems_for_set("set-1")

        self.assertEqual(rows, [])
        self.assertTrue(start.clicked)
        self.assertLess(client.events.index("enter:set-1"), client.events.index("goto-preferred-type"))
        self.assertLess(client.events.index("wait:2000"), client.events.index("goto-preferred-type"))
        self.assertLess(client.events.index("goto-preferred-type"), client.events.index("parse-table:set-1"))

    def test_answer_entry_click_ignores_hidden_and_arbitrary_buttons(self) -> None:
        arbitrary = FakeAnswerButton("普通按钮")
        hidden_start = FakeAnswerButton("开始答题", visible=False)
        continue_button = FakeAnswerButton("继续答题")
        client = RecordingPTAClient([arbitrary, hidden_start, continue_button])

        client.enter_problem_set_answering("set-1")

        self.assertFalse(arbitrary.clicked)
        self.assertFalse(hidden_start.clicked)
        self.assertTrue(continue_button.clicked)


if __name__ == "__main__":
    unittest.main()
