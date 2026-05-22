from __future__ import annotations

from pathlib import Path
import unittest

from ai_client import AISolver
from domain.ai_models import ProblemMaterial, SolverRequest
from infra.solver_service import ProblemMaterialBuilder
from pta_models import ProblemSetPageSnapshot, ProblemStatementSnapshot, ProblemTableSnapshot, SubmissionResultSnapshot
from pta_parsing import PTAPageParser, SubmissionResultNormalizer


FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "pta_samples"


def read_fixture(name: str) -> str:
    return (FIXTURE_DIR / name).read_text(encoding="utf-8")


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


class PTASampleParsingTests(unittest.TestCase):
    def test_problem_set_snapshot_parses_candidates(self) -> None:
        parser = PTAPageParser()
        snapshot = ProblemSetPageSnapshot(
            target_url="https://pintia.cn/problem-sets/active",
            final_url="https://pintia.cn/problem-sets/active",
            title="Active",
            html=read_fixture("problem_set_page.html"),
            body_text=read_fixture("problem_set_page.txt"),
        )
        candidates = parser.parse_problem_set_candidates(snapshot)
        self.assertEqual([item.id for item in candidates], ["pset-1001", "pset-2002"])
        self.assertEqual(candidates[0].problem_count, 8)
        self.assertEqual(candidates[0].course_name, "数据结构课程")
        self.assertEqual(candidates[0].teacher_name, "李老师")
        self.assertEqual(candidates[1].course_name, "Algorithm Lab")
        self.assertEqual(candidates[1].teacher_name, "Prof. Wang")

    def test_problem_set_metadata_strips_ui_noise(self) -> None:
        parser = PTAPageParser()

        metadata = parser._derive_problem_set_metadata(  # noqa: SLF001
            "数据结构作业一",
            "[Pasted ~4 lines] Toggle Sidebar 数据结构作业一 / 算法课 / 李老师",
            "https://pintia.cn/problem-sets/active",
        )

        course_name = str(metadata["course_name"] or "")
        teacher_name = str(metadata["teacher_name"] or "")

        self.assertEqual(course_name, "算法课")
        self.assertEqual(teacher_name, "李老师")
        self.assertNotIn("Toggle Sidebar", course_name)

    def test_problem_set_metadata_does_not_borrow_next_row_deadline(self) -> None:
        parser = PTAPageParser()

        metadata = parser._derive_problem_set_metadata(  # noqa: SLF001
            "2026.05：实战二 递归及应用 － 1、基本项目 关闭时间:23:59 已开放 成都大学 Tower",
            "2026.05：实战二 递归及应用 － 1、基本项目\n关闭时间:\n23:59\n已开放\n成都大学\nTower\n2025秋《C语言基础》：综合复习题集\n关闭时间:\n2026-12-31 23:59",
            "https://pintia.cn/problem-sets/active",
        )

        self.assertEqual(metadata["deadline"], "")

    def test_problem_table_snapshot_parses_rows(self) -> None:
        parser = PTAPageParser()
        snapshot = ProblemTableSnapshot(
            target_url="https://pintia.cn/problem-sets/pset-1001",
            final_url="https://pintia.cn/problem-sets/pset-1001",
            title="Problems",
            html=read_fixture("problem_table_page.html"),
            body_text=read_fixture("problem_table_page.txt"),
        )
        rows = parser.parse_problem_rows(snapshot)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].label, "L1-001")
        self.assertTrue(rows[0].accepted)
        self.assertEqual(rows[1].status_text, "2 | L1-002 | Maximum Subsequence | Wrong Answer")

    def test_submission_result_snapshot_normalizes_verdict(self) -> None:
        parser = PTAPageParser()
        snapshot = SubmissionResultSnapshot(
            target_url="https://pintia.cn/problems/1001",
            final_url="https://pintia.cn/problems/1001",
            title="Judge Result",
            html=read_fixture("submission_result_page.html"),
            body_text=read_fixture("submission_result_page.txt"),
        )
        snapshot.result_regions = parser.extract_submission_result_regions(snapshot)
        verdict = SubmissionResultNormalizer().normalize(snapshot)
        self.assertEqual(verdict.kind, "wrong_answer")
        self.assertIn("Wrong Answer", verdict.raw_text)


class ProblemMaterialBuilderTests(unittest.TestCase):
    def test_builder_uses_structured_sections_from_sample(self) -> None:
        snapshot = ProblemStatementSnapshot(
            target_url="https://pintia.cn/problems/1001",
            final_url="https://pintia.cn/problems/1001",
            title="A + B",
            html=read_fixture("problem_statement_page.html"),
            body_text=read_fixture("problem_statement_page.txt"),
        )
        content = PTAPageParser().parse_problem_content(snapshot)

        builder = ProblemMaterialBuilder()
        material = builder.build(
            title=content.title,
            content=content.content,
            raw_text=content.raw_text,
        )

        self.assertEqual(material.title, "A + B")
        self.assertIn("Read two integers A and B", material.statement)
        self.assertIn("Input Specification", material.statement)
        self.assertIn("0 <= A, B <= 1000", material.constraints[0])
        self.assertTrue(any("Sample Input" in example for example in material.examples))
        self.assertTrue(any("No extra spaces." in note for note in material.notes))
        self.assertNotIn("Collect", material.statement)

    def test_builder_falls_back_to_raw_text_when_content_missing(self) -> None:
        builder = ProblemMaterialBuilder()
        material = builder.build(title="Demo", content="", raw_text="Raw statement only")
        self.assertEqual(material.statement, "Raw statement only")
        self.assertEqual(material.raw_text, "Raw statement only")


if __name__ == "__main__":
    unittest.main()
