#!/usr/bin/env python3
"""门禁回归：评分卡七维契约、每问求解脚本、claim 搜索边界。

跑法：python -m unittest discover -s scripts/tests -p "test_*.py"
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import consistency  # noqa: E402
import verify_b  # noqa: E402

DIMS = verify_b.REVIEW_DIMENSIONS


def make_card(seat: str, scores: dict[str, float] | None = None,
              evidence: str = "论文/论文.tex §3 第 2 段原文", seat_field: str | None = None,
              **over) -> dict:
    scores = scores or {k: 90.0 for k in DIMS}
    dims = {k: {"weight": DIMS[k], "score": float(scores.get(k, 90.0)), "evidence": evidence}
            for k in DIMS}
    total = sum(dims[k]["weight"] * dims[k]["score"] for k in dims)
    card = {"seat": seat if seat_field is None else seat_field, "dimensions": dims,
            "blocking": [], "verdict": "pass", "weighted_total": round(total, 1)}
    card.update(over)
    return card


class ReviewContractTest(unittest.TestCase):
    def run_review(self, cards: list[dict]) -> verify_b.Report:
        rep = verify_b.Report()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "审稿").mkdir()
            for c in cards:
                (root / "审稿" / f"seat-{c['seat']}.json").write_text(
                    json.dumps(c, ensure_ascii=False), encoding="utf-8")
            verify_b.check_review(root, rep, verify_b.DEFAULT_CFG)
        return rep

    def test_canonical_seven_dims_pass(self):
        rep = self.run_review([make_card(s) for s in "abc"])
        self.assertEqual(rep.fails(), [])

    def test_missing_dimension_fails(self):
        bad = make_card("a")
        del bad["dimensions"]["writing"]
        rep = self.run_review([bad, make_card("b"), make_card("c")])
        self.assertTrue(any("维度必须恰为" in f["message"] for f in rep.fails()))

    def test_weight_drift_fails(self):
        bad = make_card("a")
        bad["dimensions"]["model"]["weight"] = 0.30
        bad["dimensions"]["writing"]["weight"] = 0.05
        rep = self.run_review([bad, make_card("b"), make_card("c")])
        self.assertTrue(any("weight" in f["message"] and "契约" in f["message"] for f in rep.fails()))

    def test_missing_evidence_fails(self):
        rep = self.run_review([make_card("a", evidence=""), make_card("b"), make_card("c")])
        self.assertTrue(any("证据" in f["message"] for f in rep.fails()))

    def test_bool_score_rejected(self):
        bad = make_card("a")
        bad["dimensions"]["summary"]["score"] = True
        rep = self.run_review([bad, make_card("b"), make_card("c")])
        self.assertTrue(any("not numeric" in f["message"] for f in rep.fails()))

    def test_handwritten_total_mismatch_fails(self):
        bad = make_card("a")
        bad["weighted_total"] = 99.0
        rep = self.run_review([bad, make_card("b"), make_card("c")])
        self.assertTrue(any("weighted_total" in f["message"] for f in rep.fails()))

    def test_seat_mismatch_fails(self):
        bad = make_card("a", seat_field="b")
        rep = self.run_review([bad, make_card("b"), make_card("c")])
        self.assertTrue(any("seat" in f["message"] for f in rep.fails()))

    def test_award_needs_no_dim_below_floor(self):
        scores = {k: 95.0 for k in DIMS}
        scores["validation"] = 68.0
        card = make_card("a", scores=scores)
        self.assertGreaterEqual(card["weighted_total"], 85)
        rep = self.run_review([card, make_card("b"), make_card("c")])
        self.assertEqual(rep.fails(), [])
        self.assertTrue(any("award 档" in w["message"] for w in rep.warns()))
        self.assertFalse(any("award band" in i["message"] and "seat a" in i["message"]
                             for i in rep.items))

    def test_identical_seats_warn_independence(self):
        rep = self.run_review([make_card(s) for s in "abc"])
        self.assertTrue(any("独立性存疑" in w["message"] for w in rep.warns()))


class PerProblemSolverTest(unittest.TestCase):
    def test_each_problem_dir_needs_solver(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fw = root / "求解" / "模型推导" / "框架设计.md"
            fw.parent.mkdir(parents=True)
            fw.write_text("题型: B1\n核心量: 3 个\n## 递进\n## 命题树\n", encoding="utf-8")
            (root / "求解" / "符号与单位表.md").write_text("# 符号与单位\n", encoding="utf-8")
            (root / "求解" / "参数来源表.csv").write_text("参数,值\n", encoding="utf-8")
            (root / "求解" / "冻结数字.json").write_text('{"cd": 0.281}', encoding="utf-8")
            p1 = root / "求解" / "问题1"
            p1.mkdir()
            (p1 / "问题1_求解.py").write_text("print(1)\n", encoding="utf-8")
            (p1 / "结果").mkdir()
            (p1 / "结果" / "表1.csv").write_text("a,b\n1,2\n", encoding="utf-8")
            (p1 / "图片").mkdir()
            (root / "求解" / "问题2").mkdir()          # 只有目录，没有脚本
            rep = verify_b.Report()
            verify_b.check_artifacts(root, "solve", [], rep)
            self.assertTrue(any("问题2" in f["message"] and "求解脚本" in f["message"]
                                for f in rep.fails()))
            self.assertTrue(any("运行说明" in w["message"] for w in rep.warns()))


class ClaimScopeTest(unittest.TestCase):
    def test_sibling_leftovers_are_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            ws = tmp / "ws"
            paper = ws / "论文"
            paper.mkdir(parents=True)
            (paper / "论文.tex").write_text("关键值 0.281。\n", encoding="utf-8")
            (ws / "求解").mkdir()
            other = tmp / "other"
            other.mkdir()
            (other / "letter_claims.csv").write_text(
                "文中位置,文中数字,冻结键\n第3段,0.281,cd_opt\n", encoding="utf-8")
            (other / "冻结数字.json").write_text('{"cd_opt": 0.999}', encoding="utf-8")
            self.assertEqual(consistency._check_claims(paper, None, ws), [])

    def test_in_project_claims_still_checked(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            paper = ws / "论文"
            paper.mkdir()
            (paper / "论文.tex").write_text("关键值 0.281。\n", encoding="utf-8")
            solve = ws / "求解"
            solve.mkdir()
            (solve / "冻结数字.json").write_text('{"cd_opt": 0.281}', encoding="utf-8")
            (solve / "claim映射表.csv").write_text(
                "文中位置,文中数字,冻结键\n第3段,0.281,cd_opt\n", encoding="utf-8")
            self.assertEqual(consistency._check_claims(paper, None, ws), [])
            (solve / "claim映射表.csv").write_text(
                "文中位置,文中数字,冻结键\n第3段,0.999,cd_opt\n", encoding="utf-8")
            self.assertTrue(consistency._check_claims(paper, None, ws))


class PaperTexTest(unittest.TestCase):
    def test_dotted_input_name_keeps_stem(self):
        """`\\input{5.1.问题1建模}` 不能变成 5.1.问题1.tex（with_suffix 会把 .问题1建模 当后缀）。"""
        with tempfile.TemporaryDirectory() as td:
            paper = Path(td)
            (paper / "论文.tex").write_text("\\input{5.1.问题1建模}\n", encoding="utf-8")
            (paper / "5.1.问题1建模.tex").write_text("结果 0.281\n", encoding="utf-8")
            names = [p.name for p in verify_b.collect_paper_tex(paper)]
            self.assertIn("5.1.问题1建模.tex", names)

    def test_input_with_explicit_tex_suffix(self):
        with tempfile.TemporaryDirectory() as td:
            paper = Path(td)
            (paper / "main.tex").write_text("\\include{chap2.tex}\n", encoding="utf-8")
            (paper / "chap2.tex").write_text("结果 0.281\n", encoding="utf-8")
            names = [p.name for p in verify_b.collect_paper_tex(paper)]
            self.assertEqual(names, ["main.tex", "chap2.tex"])


class RootResolveTest(unittest.TestCase):
    def test_marker_at_root(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "求解").mkdir()
            got, note = verify_b.resolve_root(root)
            self.assertEqual(got, root.resolve())
            self.assertEqual(note, "")

    def test_single_child_with_marker_auto_descends(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "2026B" / "求解").mkdir(parents=True)
            got, note = verify_b.resolve_root(root)
            self.assertIsNotNone(got)
            self.assertEqual(got.name, "2026B")
            self.assertIn("auto-selected", note)

    def test_two_children_need_explicit_root(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "A" / "求解").mkdir(parents=True)
            (root / "B" / "论文").mkdir(parents=True)
            got, note = verify_b.resolve_root(root)
            self.assertIsNone(got)
            self.assertIn("候选", note)


if __name__ == "__main__":
    unittest.main()
