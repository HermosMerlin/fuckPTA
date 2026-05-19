from __future__ import annotations

import threading
import time
import unittest

from infra.background_runner import BackgroundRunner


class BackgroundRunnerTests(unittest.TestCase):
    def test_same_group_serializes_when_concurrency_is_one(self) -> None:
        runner = BackgroundRunner()
        order: list[str] = []
        done = threading.Event()

        def make_work(name: str):
            def work():
                order.append(f"start-{name}")
                time.sleep(0.05)
                order.append(f"end-{name}")
                return name

            return work

        def post_result(result):
            if result == "b":
                done.set()

        runner.submit("queue", make_work("a"), post_result, concurrency=1)
        runner.submit("queue", make_work("b"), post_result, concurrency=1)

        self.assertTrue(done.wait(1.0))
        self.assertEqual(order, ["start-a", "end-a", "start-b", "end-b"])

    def test_same_group_allows_parallel_when_concurrency_is_two(self) -> None:
        runner = BackgroundRunner()
        started = threading.Event()
        release = threading.Event()
        order: list[str] = []
        done_count = 0
        done = threading.Event()

        def work_a():
            order.append("start-a")
            started.set()
            release.wait(1.0)
            order.append("end-a")
            return "a"

        def work_b():
            started.wait(1.0)
            order.append("start-b")
            release.set()
            order.append("end-b")
            return "b"

        def post_result(result):
            nonlocal done_count
            done_count += 1
            if done_count == 2:
                done.set()

        runner.submit("queue", work_a, post_result, concurrency=2)
        runner.submit("queue", work_b, post_result, concurrency=2)

        self.assertTrue(done.wait(1.0))
        self.assertIn("start-a", order)
        self.assertIn("start-b", order)
        self.assertLess(order.index("start-b"), order.index("end-a"))


if __name__ == "__main__":
    unittest.main()
