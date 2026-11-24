"""B 题 consistency 检查回归：六个判据与 B 题冻结数字格式。"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS_DIR))
from consistency import check_consistency  # noqa: E402


def write_paper(root: Path, body: str) -> Path:
    paper = root / "论文"
    paper.mkdir(parents=True, exist_ok=True)
    tex = paper / "论文.tex"
    tex.write_text(body, encoding="utf-8")
    return tex


def status(root: Path, thresholds: dict | None = None) -> tuple[str, str]:
    result = check_consistency(root / "论文", thresholds, root)
    return str(result["status"]), str(result["detail"])


class ConsistencyTests(unittest.TestCase):
    def test_clean_paper_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(root, "\\section*{Summary}\n$C_D$ is 0.281; GCI is 1.3\\%.\n")
            self.assertEqual(status(root)[0], "PASS")

    def test_full_word_on_half_share_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(root, "The design is fully optimized at the 50.07\\% load.\n")
            state, detail = status(root)
            self.assertEqual(state, "FAIL")
            self.assertIn("绝对化", detail)
            self.assertIn("50.07", detail)

    def test_hundred_percent_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(root, "The fan reaches 100\\% speed; the valve is 95\\% open.\n")
            self.assertEqual(status(root)[0], "PASS")

    def test_absolute_word_without_percent_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(root, "The 128.9 MW peak is fully shaved by the storage.\n")
            self.assertEqual(status(root)[0], "PASS")

    def test_technical_term_fully_developed_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(root, "The flow is fully developed at Re=2000, with 5\\% error.\n")
            self.assertEqual(status(root)[0], "PASS")

    def test_full_load_wording_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(
                root,
                "Efficiency is 30.2\\% at full load and 25.1\\% at 50\\% load.\n",
            )
            self.assertEqual(status(root)[0], "PASS")

    def test_negated_complete_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(root, "The mixture is 不完全混合，仅 50.0\\% 反应。\n")
            self.assertEqual(status(root)[0], "PASS")

    def test_code_block_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(root, "\\begin{lstlisting}\nb = np.full(m, 10.0)  % 50\\% placeholder\n\\end{lstlisting}\n")
            self.assertEqual(status(root)[0], "PASS")

    def test_consistent_range_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(
                root,
                "It cuts $C_D$ from 0.342 to 0.281 "
                "(0.061, 17.8\\%, per unit area).\n",
            )
            self.assertEqual(status(root)[0], "PASS")

    def test_consistent_range_in_math_mode_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(
                root,
                "It cuts $C_D$ from $0.342$ to $0.281$ "
                "($0.061$, $17.8\\%$).\n",
            )
            self.assertEqual(status(root)[0], "PASS")

    def test_stale_endpoint_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(
                root,
                "It cuts $C_D$ from 0.342 to 0.291 "
                "(0.061, 17.8\\%).\n",
            )
            state, detail = status(root)
            self.assertEqual(state, "FAIL")
            self.assertIn("区间算术不符", detail)

    def test_percent_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(
                root,
                "It cuts $C_D$ from 0.342 to 0.281 "
                "(0.061, 20.0\\%).\n",
            )
            state, detail = status(root)
            self.assertEqual(state, "FAIL")
            self.assertIn("降幅不符", detail)

    def test_chinese_variant_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(root, "阻力系数从 0.342 降至 0.291（0.061，17.8\\%）。\n")
            state, detail = status(root)
            self.assertEqual(state, "FAIL")
            self.assertIn("区间算术不符", detail)

    def test_matching_hash_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "表5.csv"
            data.write_text("2024,35.37\n", encoding="utf-8")
            digest = hashlib.sha256(data.read_bytes()).hexdigest()
            write_paper(
                root,
                f"% frozen-source: 表5.csv sha256:{digest}\n"
                "\\begin{table}\\begin{tabular}{cc}2024 & 35.37\\\\\\end{tabular}\\end{table}\n",
            )
            self.assertEqual(status(root)[0], "PASS")

    def test_changed_source_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "表5.csv"
            data.write_text("2024,33.12\n", encoding="utf-8")
            digest = hashlib.sha256(data.read_bytes()).hexdigest()
            write_paper(
                root,
                f"% frozen-source: 表5.csv sha256:{digest}\n"
                "\\begin{table}\\begin{tabular}{cc}2024 & 35.37\\\\\\end{tabular}\\end{table}\n",
            )
            data.write_text("2024,35.37\n", encoding="utf-8")
            state, detail = status(root)
            self.assertEqual(state, "FAIL")
            self.assertIn("未重新生成", detail)

    def test_missing_source_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(root, "% frozen-source: 不存在.csv sha256:" + "0" * 64 + "\n正文\n")
            state, detail = status(root)
            self.assertEqual(state, "FAIL")
            self.assertIn("不存在", detail)

    def test_hand_copied_quote_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(
                root,
                "\\begin{quote}\n"
                "The optimized design reaches 0.281; the baseline is 0.342 "
                "and the saving is 17.8\\%.\n"
                "\\end{quote}\n",
            )
            state, detail = status(root)
            self.assertEqual(state, "FAIL")
            self.assertIn("手抄", detail)

    def test_stamped_quote_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            letter = root / "open_letter.md"
            letter.write_text("0.281 vs 0.342, 17.8%.\n", encoding="utf-8")
            digest = hashlib.sha256(letter.read_bytes()).hexdigest()
            write_paper(
                root,
                f"% frozen-source: open_letter.md sha256:{digest}\n"
                "\\begin{quote}\n0.281 vs 0.342, 17.8\\%.\n\\end{quote}\n",
            )
            self.assertEqual(status(root)[0], "PASS")

    def test_big_table_without_stamp_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(
                root,
                "\\begin{table}[H]\n\\centering\n\\begin{tabular}{cccccc}\n"
                "2024 & 35.37 & 26.1 & 47.1 & 1,085.7 & 3,295.2 \\\\\n"
                "2033 & 85.75 & 78.3 & 93.7 & 3,145.7 & 20,519.4 \\\\\n"
                "\\end{tabular}\n\\end{table}\n",
            )
            state, detail = status(root)
            self.assertEqual(state, "FAIL")
            self.assertIn("未声明 frozen-source", detail)

    def test_manual_stamp_is_explicit_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(
                root,
                "% frozen-source: manual（手填，无 CSV）\n"
                "\\begin{table}[H]\n\\centering\n\\begin{tabular}{cccccc}\n"
                "2024 & 35.37 & 26.1 & 47.1 & 1,085.7 & 3,295.2 \\\\\n"
                "2033 & 85.75 & 78.3 & 93.7 & 3,145.7 & 20,519.4 \\\\\n"
                "\\end{tabular}\n\\end{table}\n",
            )
            self.assertEqual(status(root)[0], "PASS")

    def _claim_workspace(self, root: Path, claims: str, frozen: dict) -> None:
        results = root / "求解" / "问题6" / "结果"
        results.mkdir(parents=True, exist_ok=True)
        (root / "求解" / "冻结数字.json").write_text(json.dumps(frozen, ensure_ascii=False), encoding="utf-8")
        (results / "claim映射表.csv").write_text("文中数字,冻结键,说明\n" + claims, encoding="utf-8")
        write_paper(root, "\\section*{Summary}\nThe paper is 18 pages.\n")

    def test_stale_claim_value_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._claim_workspace(
                root,
                '"0.291",cd_opt,摘要\n',
                {"cd_opt": 0.281},
            )
            state, detail = status(root)
            self.assertEqual(state, "FAIL")
            self.assertIn("0.291", detail)
            self.assertIn("0.281", detail)

    def test_matching_claim_value_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._claim_workspace(
                root,
                '"0.281",cd_opt,摘要\n',
                {"cd_opt": 0.281},
            )
            self.assertEqual(status(root)[0], "PASS")

    def test_nested_b_frozen_key_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._claim_workspace(
                root,
                '"86.2%",Q3.area_ok_pct,正文\n',
                {"Q3": {"area_ok_pct": {"value": 86.2, "unit": "%"}}},
            )
            self.assertEqual(status(root)[0], "PASS")

    def test_unknown_frozen_key_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._claim_workspace(
                root,
                '"0.042",Q5.no_such_key,正文\n',
                {"cd_opt": 0.281},
            )
            state, detail = status(root)
            self.assertEqual(state, "FAIL")
            self.assertIn("冻结键不存在", detail)

    def test_sample_claim_row_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._claim_workspace(
                root,
                '"0.281",cd_opt,示例：模板行可删\n',
                {"p_net": 79.5},
            )
            self.assertEqual(status(root)[0], "PASS")

    def test_common_words_not_absolute(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(
                root,
                "The entire domain is meshed and the paper gives a comprehensive review; "
                "fully coupled solves converge with 5\\% error.\n",
            )
            self.assertEqual(status(root)[0], "PASS")

    def test_abbreviation_does_not_split_sentence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(root, "As shown in Fig. 3 the design is fully optimized at 50.07\\% load.\n")
            state, detail = status(root)
            self.assertEqual(state, "FAIL")
            self.assertIn("绝对化", detail)

    def test_negative_delta_interval_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(
                root,
                "The drag changes from 0.342 to 0.281 ($-0.061$, $-17.8\\%$).\n",
            )
            self.assertEqual(status(root)[0], "PASS")

    def test_stamp_inside_table_body_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_paper(
                root,
                "\\begin{table}[H]\n% frozen-source: manual（手填）\n\\begin{tabular}{cccccc}\n"
                "2024 & 35.37 & 26.1 & 47.1 & 1,085.7 & 3,295.2 \\\\\n"
                "2033 & 85.75 & 78.3 & 93.7 & 3,145.7 & 20,519.4 \\\\\n"
                "\\end{tabular}\n\\end{table}\n",
            )
            self.assertEqual(status(root)[0], "PASS")

    def test_stamp_path_outside_workspace_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root.parent / "apmcm_b_outside_probe.txt"
            outside.write_text("x", encoding="utf-8")
            digest = hashlib.sha256(outside.read_bytes()).hexdigest()
            try:
                write_paper(root, f"% frozen-source: ../../apmcm_b_outside_probe.txt sha256:{digest}\n正文\n")
                state, detail = status(root)
                self.assertEqual(state, "FAIL")
                self.assertIn("越出工作区", detail)
            finally:
                outside.unlink(missing_ok=True)

    def test_stamp_path_with_spaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "table 5.csv"
            data.write_text("a,b\n1,2\n", encoding="utf-8")
            digest = hashlib.sha256(data.read_bytes()).hexdigest()
            write_paper(root, f"% frozen-source: table 5.csv sha256:{digest}\n正文\n")
            self.assertEqual(status(root)[0], "PASS")
            data.write_text("a,b\n1,3\n", encoding="utf-8")
            state, detail = status(root)
            self.assertEqual(state, "FAIL")
            self.assertIn("sha256 不匹配", detail)


if __name__ == "__main__":
    unittest.main()
