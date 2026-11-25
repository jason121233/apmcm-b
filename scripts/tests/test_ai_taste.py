#!/usr/bin/env python3
"""ai_taste 回归：中英文选语言、四类扣分、.tex 换行/分段、CLI 输入互斥。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ai_taste  # noqa: E402

EN_CFG = {"enMinWords": 30}
ZH_CFG = {"zhMinChars": 40}

P1 = ("The drag coefficient of the proposed geometry decreases from 0.312 to 0.281 as "
      "the rear fairing angle grows from 12 degrees to 18 degrees. Wall shear stress "
      "remains below 0.42 Pa along the tail section. The baseline body produces a "
      "larger wake, and its pressure recovery is slower.")
P2 = ("Grid refinement changes the predicted drag by less than 0.8 percent between the "
      "medium and fine meshes. The Richardson extrapolation gives an observed order of "
      "1.94. Residuals fall below 1e-4 within 600 iterations for every case.")


class EnglishRulesTest(unittest.TestCase):
    def test_clean_text_scores_100(self):
        r = ai_taste.analyze(P1 + "\n\n" + P2, EN_CFG)
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["score"], 100)

    def test_ai_phrases_deduct(self):
        text = P1 + "\n\n" + P2 + " " + " ".join([
            "It is important to note that this is a testament to the design.",
            "The film plays a crucial role and delves into the realm of optics.",
            "This ever-evolving landscape holds great promise.",
        ])
        r = ai_taste.analyze(text, EN_CFG)
        self.assertEqual(r["status"], "FAIL")
        self.assertTrue(any("AI 套话" in i for i in r["issues"]))

    def test_connector_pileup_deduct(self):
        sents = [f"However, case {i} keeps the residual below 1e-4 for the fine mesh." for i in range(12)]
        r = ai_taste.analyze(P1 + " " + " ".join(sents), EN_CFG)
        self.assertTrue(any("句首连接词" in i for i in r["issues"]))

    def test_repeated_sentence_deduct(self):
        dup = "The predicted drag coefficient stays inside the declared error band for all cases."
        r = ai_taste.analyze(P1 + " " + " ".join([dup] * 3), EN_CFG)
        self.assertTrue(any("句式重复" in i for i in r["issues"]))

    def test_uniform_paragraphs_deduct(self):
        p = ("The surrogate model reproduces the cavity temperature within 1.6 K of the "
             "reference solution and the error stays inside the declared band for every "
             "operating point we tested in this study.")
        r = ai_taste.analyze("\n\n".join([p, p.replace("cavity", "chamber"), p.replace("1.6", "1.7")]),
                             {**EN_CFG, "minScore": 95})
        self.assertEqual(r["status"], "FAIL")
        self.assertTrue(any("段落过于均匀" in i for i in r["issues"]))

    def test_hard_wrapped_tex_is_one_paragraph(self):
        words = (P1 + " " + P2).split()
        wrapped = "\n".join(" ".join(words[i:i + 10]) for i in range(0, len(words), 10))
        r = ai_taste.analyze(wrapped, EN_CFG)
        self.assertEqual(r["meta"]["paragraphs"], 1)
        self.assertEqual(r["score"], 100)

    def test_abbreviation_does_not_split_sentence(self):
        sents = ai_taste._en_sentences("As shown in Fig. 3, drag rises. The next case is finer.")
        self.assertEqual(len(sents), 2)

    def test_latex_commands_ignored(self):
        text = "\\section{Results}\n\\cite{smith2024} " + P1 + " \\textbf{Note} " + P2
        r = ai_taste.analyze(text, EN_CFG)
        self.assertEqual(r["score"], 100)


class ChineseRulesTest(unittest.TestCase):
    BASE = ("本文建立高速列车气动外形参数化模型，以尾车鼻锥角与转向架罩壳高度为设计变量。"
            "采用稳态雷诺平均方程求解外流场，监测整车阻力与尾车升力。结果表明，鼻锥角增大使"
            "尾涡强度下降，阻力系数由零点三一二降至零点二八一。网格加密后阻力变化小于百分之一，"
            "残差在一千步内收敛。")

    def test_clean_chinese_pass(self):
        r = ai_taste.analyze(self.BASE, ZH_CFG)
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["lang"], "zh")

    def test_buzzwords_deduct(self):
        r = ai_taste.analyze(self.BASE + "本研究赋能产业升级，形成闭环，助力高质量发展，"
                                          "具有重要意义，不可忽视，至关重要，全方位推进，"
                                          "多维度协同，打造顶层设计。", ZH_CFG)
        self.assertTrue(any("AI 套话" in i for i in r["issues"]))


class LanguageSelectTest(unittest.TestCase):
    def test_short_text_skips(self):
        r = ai_taste.analyze("Too short to judge.", {})
        self.assertEqual(r["status"], "SKIP")
        self.assertIn("正文过短", r["detail"])

    def test_chinese_preferred_when_both_present(self):
        text = ChineseRulesTest.BASE + "\n\n" + P1
        r = ai_taste.analyze(text, ZH_CFG)
        self.assertEqual(r["lang"], "zh")

    def test_cli_rejects_dir_plus_files(self):
        self.assertEqual(ai_taste.main(["--dir", "论文", "a.tex"]), 2)

    def test_cli_rejects_empty_input(self):
        self.assertEqual(ai_taste.main([]), 2)


class LanguageDominanceTest(unittest.TestCase):
    EN_LONG = " ".join([P1, P2] * 13)                     # 约 990 词（接近真实 25 页正文量级）
    ZH_CAPTION = "图三给出尾车表面压力分布，颜色由蓝至红表示压力升高，尾涡区出现明显低压带。" * 7  # 约 230 字

    def test_english_dominant_with_chinese_captions(self):
        r = ai_taste.analyze(self.EN_LONG + "\n\n" + self.ZH_CAPTION, {})
        self.assertEqual(r["lang"], "en")
        self.assertIn("按主导语言判为英文", r["detail"])

    def test_chinese_dominant_with_english_terms(self):
        body = ChineseRulesTest.BASE * 4                 # 约 480 字
        r = ai_taste.analyze(body + " " + "drag coefficient and mesh independence", {})
        self.assertEqual(r["lang"], "zh")

    def test_forced_zh_does_not_exempt_floor(self):
        r = ai_taste.analyze(self.EN_LONG, {"language": "zh"})
        self.assertEqual(r["status"], "SKIP")
        self.assertIn("强制中文", r["detail"])

    def test_forced_en_does_not_exempt_floor(self):
        r = ai_taste.analyze(ChineseRulesTest.BASE, {"language": "en"})
        self.assertEqual(r["status"], "SKIP")
        self.assertIn("强制英文", r["detail"])

    def test_forced_en_on_english(self):
        r = ai_taste.analyze(self.EN_LONG, {"language": "en"})
        self.assertEqual(r["lang"], "en")
        self.assertIn("强制英文", r["detail"])


UNI_PARAS = [
    ("The proposed fairing reduces the drag coefficient by seventeen percent relative to the "
     "baseline body under the same frontal area, the same ground clearance, and the same "
     "Reynolds number, while the lift remains inside the declared band."),
    ("Three initial guesses and two optimizers converge to one design within the declared "
     "tolerance, the conservation check keeps the relative residual below two percent for "
     "every operating point, and mesh independence stays below one percent."),
    ("The Pareto front contains six non dominated designs, the weighted ranking keeps the "
     "balanced scheme on top, the manufacturing constraints on the fairing angle and panel "
     "thickness remain satisfied, and the cost estimate stays inside budget."),
    ("A sensitivity sweep over the convective coefficient perturbs the input by twenty "
     "percent, the ranking of candidate designs does not change, the declared error band "
     "still covers every measured value, and the surrogate stays within one point six kelvin."),
    ("The wake survey confirms that the total pressure deficit behind the trailer shrinks by "
     "eleven percent and the turbulent kinetic energy peak moves two hundred millimetres "
     "downstream of the original location."),
    ("The cost model separates material, tooling, and assembly, the quoted price stays "
     "inside the budget envelope, and the payback period remains below three years for "
     "every candidate scheme that survived the constraints."),
]


class RealPathTest(unittest.TestCase):
    """必须走 analyze() 的完整提取路径，防止"直接调检查函数过、CLI 失效"。"""

    def test_hard_wrapped_paragraphs_still_detected(self):
        tex = "\n\n".join(
            "\n".join(" ".join(p.split()[i:i + 8]) for i in range(0, len(p.split()), 8))
            for p in UNI_PARAS)
        r = ai_taste.analyze(tex, {})
        self.assertGreaterEqual(r["meta"]["paragraphs"], 5)
        self.assertTrue(any("段落过于均匀" in i for i in r["issues"]))
        self.assertEqual(r["score"], 90)

    def test_chinese_hard_wrap_keeps_paragraphs(self):
        blocks = [("尾车鼻锥角从十二度增至十八度，整车阻力系数由零点三一二降至零点二八一，"
                   "尾涡强度同步下降，压力恢复更加充分。") * 2 for _ in range(3)]
        tex = "\n\n".join("\n".join(b[i:i + 20] for i in range(0, len(b), 20)) for b in blocks)
        r = ai_taste.analyze(tex, {"zhMinChars": 40})
        self.assertEqual(r["meta"]["paragraphs"], 3)


if __name__ == "__main__":
    unittest.main()
