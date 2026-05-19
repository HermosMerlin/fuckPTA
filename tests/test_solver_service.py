from __future__ import annotations

import unittest

from ai_client import AISolver
from domain.ai_models import ProblemMaterial, SolverRequest
from infra.solver_service import ProblemMaterialBuilder


class SolverPromptTests(unittest.TestCase):
    def test_prompt_requires_no_comments_and_focus(self) -> None:
        solver = AISolver()
        request = SolverRequest(
            title="A + B",
            material=ProblemMaterial(
                title="A + B",
                statement="Read two integers and output their sum.",
                notes=["Ignore unrelated page chrome."],
            ),
            solver_profile="focused",
            require_no_comments=True,
        )
        prompt = solver.build_prompt(request)
        self.assertIn("Do not include markdown fences, commentary, analysis, or any code comments.", prompt)
        self.assertIn("Profile: focused.", prompt)


class ProblemMaterialBuilderTests(unittest.TestCase):
    def test_builder_filters_noise_and_extracts_sections(self) -> None:
        builder = ProblemMaterialBuilder()
        material = builder.build(
            title="Demo",
            content=(
                "Collect\n"
                "Time Limit 400 ms\n"
                "Read two integers and output their sum.\n"
                "Constraints: 1 <= n <= 1000\n"
                "Sample Input\n"
                "1 2\n"
                "Sample Output\n"
                "3\n"
                "Submit"
            ),
            raw_text="unused",
        )
        self.assertNotIn("Collect", material.statement)
        self.assertIn("Read two integers", material.statement)
        self.assertIn("Constraints:", material.constraints[0])
        self.assertTrue(material.examples)

    def test_builder_falls_back_to_raw_text_when_content_missing(self) -> None:
        builder = ProblemMaterialBuilder()
        material = builder.build(title="Demo", content="", raw_text="Raw statement only")
        self.assertEqual(material.statement, "Raw statement only")
        self.assertEqual(material.raw_text, "Raw statement only")


if __name__ == "__main__":
    unittest.main()
