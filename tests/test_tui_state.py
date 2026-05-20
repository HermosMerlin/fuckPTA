from __future__ import annotations

import unittest

from app.state import AppState, QUEUE_IDLE, QUEUE_PAUSED, QUEUE_PAUSE_REQUESTED, QUEUE_RUNNING


class AppStateTests(unittest.TestCase):
    def test_focus_navigation_and_selection_snapshot(self) -> None:
        state = AppState()

        state.focus_next_region()
        self.assertEqual(state.focus_region, "center")
        state.focus_previous_region()
        self.assertEqual(state.focus_region, "center")

        state.selected_sets.add("set-1")
        state.selected_problems_by_set["set-2"] = {"p-2", "p-1"}
        full_set_ids, subset_problem_ids = state.selection_snapshot()
        self.assertEqual(full_set_ids, ["set-1"])
        self.assertEqual(subset_problem_ids["set-2"], ["p-1", "p-2"])

    def test_navigation_stack_and_center_indices_round_trip(self) -> None:
        state = AppState()
        state.center_view = "sets"
        state.current_problem_set_id = "set-1"
        state.set_center_index("sets", 2)
        state.push_navigation()

        state.center_view = "problems"
        state.current_problem_set_id = "set-2"
        state.set_center_index("problems", 5)
        entry = state.pop_navigation()

        self.assertIsNotNone(entry)
        state.restore_navigation(entry)
        self.assertEqual(state.center_view, "sets")
        self.assertEqual(state.current_problem_set_id, "set-1")
        self.assertEqual(state.center_index("sets"), 2)

    def test_queue_lifecycle_aliases_are_available(self) -> None:
        state = AppState()
        state.queue_state = QUEUE_RUNNING
        self.assertEqual(state.queue_state, QUEUE_RUNNING)
        state.queue_state = QUEUE_PAUSE_REQUESTED
        self.assertEqual(state.queue_state, QUEUE_PAUSE_REQUESTED)
        state.queue_state = QUEUE_PAUSED
        self.assertEqual(state.queue_state, QUEUE_PAUSED)
        state.queue_state = QUEUE_IDLE
        self.assertEqual(state.queue_state, QUEUE_IDLE)

    def test_state_accepts_compat_snapshot_fields_without_affecting_core_state(self) -> None:
        state = AppState()
        state.ui.health_snapshot = object()
        state.ui.hint_snapshot = object()
        state.ui.detail_snapshot = object()
        state.ui.supplement_snapshot = object()
        state.queue.snapshot = object()
        state.data.problem_set_cards = []
        state.data.problem_cards_by_set = {}
        state.data.attempt_list_snapshot = object()

        state.center_view = "sets"
        state.set_center_index("sets", 1)

        self.assertEqual(state.center_view, "sets")
        self.assertEqual(state.center_index("sets"), 1)

    def test_navigation_keeps_snapshot_and_card_fields_available(self) -> None:
        state = AppState()
        health_snapshot = object()
        queue_snapshot = object()
        attempt_snapshot = object()
        cards = [object()]
        problem_cards = {"set-1": [object()]}

        state.ui.health_snapshot = health_snapshot
        state.queue.snapshot = queue_snapshot
        state.data.attempt_list_snapshot = attempt_snapshot
        state.data.problem_set_cards = cards
        state.data.problem_cards_by_set = problem_cards

        state.center_view = "sets"
        state.current_problem_set_id = "set-1"
        state.push_navigation()
        state.center_view = "queue"
        state.push_navigation()

        entry = state.pop_navigation()
        self.assertIsNotNone(entry)
        state.restore_navigation(entry)

        self.assertIs(state.ui.health_snapshot, health_snapshot)
        self.assertIs(state.queue.snapshot, queue_snapshot)
        self.assertIs(state.data.attempt_list_snapshot, attempt_snapshot)
        self.assertIs(state.data.problem_set_cards, cards)
        self.assertIs(state.data.problem_cards_by_set, problem_cards)


if __name__ == "__main__":
    unittest.main()
