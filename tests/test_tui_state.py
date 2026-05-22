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
        self.assertEqual(state.selection_snapshot(), ["set-1"])
        self.assertEqual(state.selection_count(), 1)

    def test_navigation_stack_and_center_indices_round_trip(self) -> None:
        state = AppState()
        state.center_view = "home"
        state.set_center_index("home", 2)
        state.push_navigation()

        state.center_view = "queue"
        state.set_center_index("queue", 5)
        entry = state.pop_navigation()

        if entry is None:
            self.fail("navigation entry was not restored")
        state.restore_navigation(entry)
        self.assertEqual(state.center_view, "home")
        self.assertEqual(state.center_index("home"), 2)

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

    def test_snapshot_and_card_fields_remain_current_state_fields(self) -> None:
        state = AppState()
        health_snapshot = object()
        queue_snapshot = object()
        cards = [object()]

        state.ui.health_snapshot = health_snapshot
        state.queue.snapshot = queue_snapshot
        state.data.problem_set_cards = cards

        self.assertIs(state.ui.health_snapshot, health_snapshot)
        self.assertIs(state.queue.snapshot, queue_snapshot)
        self.assertIs(state.data.problem_set_cards, cards)


if __name__ == "__main__":
    unittest.main()
