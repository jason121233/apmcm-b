"""问题 X 求解脚本骨架（apmcm-b）

复制到 求解/问题X/问题X_求解.py，然后：
1. 填 solve() 里的模型（B 题通常要读 参数来源表 或 附件）；
2. 保持 main() 的产物路径不变（结果/*.csv、图片/*.png）；
3. 必须输出一张"方案对比"表（表头含『方案』），否则 verify_b.py 的 perf 检查 FAIL；
4. 实际运行：python 问题X_求解.py，确认退出码为 0 且产物非空。
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

try:
    import numpy as np
    import matplotlib
except ImportError as exc:  # 环境没装时给一句可执行的提示，而不是裸 traceback
    sys.exit(f"缺依赖 {exc.name}：pip install numpy matplotlib（或改用纯标准库写法）")

matplotlib.use("Agg")           # 无界面环境必须；否则 savefig 可能卡住
import matplotlib.pyplot as plt  # noqa: E402

SEED = 42
rng = np.random.default_rng(SEED)
HERE = Path(__file__).resolve().parent            # 求解/问题X/
RESULT_DIR = HERE / "结果"
FIG_DIR = HERE / "图片"


def load_params(path: Path | None = None) -> dict:
    """从 求解/参数来源表.csv 读参数（推荐），返回 {符号: 数值}。"""
    path = path or (HERE.parent / "参数来源表.csv")   # HERE.parent = 求解/
    out: dict[str, float] = {}
    if not path.is_file():
        return out
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            try:
                out[(row.get("符号") or "").strip()] = float(row.get("数值") or "nan")
            except ValueError:
                continue
    return out


def solve(params: dict) -> dict:
    """核心模型：返回 {'metrics': {...}, 'schemes': [...], 'curves': {...}}。

    schemes 每项：{'方案': 名称, '目标1': 数值, '目标2': 数值}
    这是 verify_b.py 的 perf 检查对象，必须至少两行（baseline + 本方案）。
    """
    raise NotImplementedError("在此实现你的模型；不要保留空返回")


def save_outputs(out: dict) -> None:
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)

    metrics = out.get("metrics", {})
    with open(RESULT_DIR / "指标.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["指标", "数值", "单位"])
        for k, v in metrics.items():
            w.writerow([k, v, ""])

    schemes = out.get("schemes", [])
    if schemes:
        keys = list(schemes[0].keys())
        with open(RESULT_DIR / "方案对比.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(keys)
            for s in schemes:
                w.writerow([s.get(k, "") for k in keys])

    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    for name, y in out.get("curves", {}).items():
        ax.plot(np.asarray(y), label=name, linewidth=1.2)
    if not out.get("curves"):
        ax.text(0.5, 0.5, "no curve", ha="center", va="center")
    ax.set_xlabel("x")
    ax.set_ylabel("y")
    ax.legend(frameon=False)
    fig.savefig(FIG_DIR / "曲线.png", dpi=300, bbox_inches="tight")
    plt.close(fig)

    with open(RESULT_DIR / "本次运行.json", "w", encoding="utf-8") as f:
        json.dump({"seed": SEED, "metrics": metrics}, f, ensure_ascii=False, indent=2)


def main() -> int:
    params = load_params()
    out = solve(params)
    save_outputs(out)
    print(f"saved to {RESULT_DIR} and {FIG_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
