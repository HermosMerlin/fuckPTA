from __future__ import annotations

import importlib
import sys
import unittest


class FakeStore:
    def save_task(self, task):
        return task

    def log(self, level: str, message: str) -> None:
        return None


class WorkflowLazyImportTests(unittest.TestCase):
    def test_engine_init_does_not_import_ai_client(self) -> None:
        sys.modules.pop("ai_client", None)
        sys.modules.pop("infra.solver_service", None)
        sys.modules.pop("workflow", None)

        workflow = importlib.import_module("workflow")
        self.assertNotIn("ai_client", sys.modules)

        engine = workflow.WorkflowEngine(FakeStore())
        self.assertIsNone(engine.solver)
        self.assertIsNone(engine.solver_service)
        self.assertNotIn("ai_client", sys.modules)


if __name__ == "__main__":
    unittest.main()
