#!/usr/bin/env python3
"""apmcm-b :: pareto_tools.py

多目标方案的工具箱：非支配筛选、二维超体积、归一化加权评分、两方案支配检查、
拐点（knee）识别。只依赖标准库，CSV 直读直写。

用法：
  # 1) 从前沿候选里筛非支配集，并按归一化加权排序
  python pareto_tools.py --csv 求解/优化/Pareto.csv \
      --objectives "cost:min,eff:max" --weights 0.4,0.6 --out 求解/优化/精选.csv

  # 2) 检查"优化方案"是否真的支配"原始设计"
  python pareto_tools.py --csv 求解/优化/Pareto.csv \
      --objectives "cost:min,eff:max" --check "baseline=原始设计,ours=优化方案"

  # 3) 只看 Pareto 前沿与超体积
  python pareto_tools.py --csv 求解/优化/Pareto.csv --objectives "cost:min,eff:max" --quiet

退出码：0 正常 / 2 输入错误（列缺失、无数值行、参数写错）
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path


def read_text(path: Path) -> str:
    for enc in ("utf-8", "utf-8-sig", "gbk"):
        try:
            return path.read_text(encoding=enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return path.read_text(encoding="utf-8", errors="ignore")


def to_float(raw: str) -> float | None:
    s = (raw or "").strip().replace("%", "").replace("，", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_objectives(spec: str) -> list[tuple[str, str]]:
    out = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if ":" in part:
            name, direction = part.rsplit(":", 1)
            direction = direction.strip().lower()
        else:
            name, direction = part, "min"
        if direction not in ("min", "max"):
            raise ValueError(f"objective direction must be min/max: {part}")
        out.append((name.strip(), direction))
    if not out:
        raise ValueError("no objective given")
    return out


def load_rows(path: Path, objectives: list[tuple[str, str]]) -> tuple[list[str], list[dict]]:
    text = read_text(path)
    reader = csv.DictReader(text.splitlines())
    header = [h.strip() for h in (reader.fieldnames or [])]
    rows = []
    for raw in reader:
        row = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
        vals = [to_float(row.get(name, "")) for name, _ in objectives]
        if any(v is None for v in vals):
            continue
        rows.append({"raw": row, "vals": [float(v) for v in vals]})
    return header, rows


def to_min_space(rows: list[dict], objectives: list[tuple[str, str]]) -> list[list[float]]:
    z = []
    for r in rows:
        z.append([v if d == "min" else -v for v, (_, d) in zip(r["vals"], objectives)])
    return z


def dominates(a: list[float], b: list[float]) -> bool:
    return all(x <= y for x, y in zip(a, b)) and any(x < y for x, y in zip(a, b))


def pareto_front(z: list[list[float]]) -> list[int]:
    front = []
    for i, zi in enumerate(z):
        if not any(dominates(z[j], zi) for j in range(len(z)) if j != i):
            front.append(i)
    return front


def hypervolume_2d(z_front: list[list[float]], ref: list[float] | None = None) -> float:
    """二维超体积（最小化空间）。ref 默认取前沿各维最大值外扩 10%。"""
    if not z_front:
        return 0.0
    if len(z_front[0]) != 2:
        return float("nan")
    pts = sorted((float(p[0]), float(p[1])) for p in z_front)
    clean: list[tuple[float, float]] = []
    best_y = float("inf")
    for x, y in pts:
        if y < best_y - 1e-12:          # 只保留"更靠下"的点，重复/被支配点丢弃
            clean.append((x, y))
            best_y = y
    if not clean:
        return 0.0
    if ref is None:
        m1 = max(x for x, _ in clean)
        m2 = max(y for _, y in clean)
        r1 = m1 - min(x for x, _ in clean)
        r2 = m2 - min(y for _, y in clean)
        ref = [m1 + 0.1 * (r1 or 1.0), m2 + 0.1 * (r2 or 1.0)]
    hv = 0.0
    for i, (x, y) in enumerate(clean):
        next_x = clean[i + 1][0] if i + 1 < len(clean) else ref[0]
        hv += max(0.0, next_x - x) * max(0.0, ref[1] - y)
    return hv


def normalize(z: list[list[float]]) -> list[list[float]]:
    dims = len(z[0])
    lo = [min(p[d] for p in z) for d in range(dims)]
    hi = [max(p[d] for p in z) for d in range(dims)]
    out = []
    for p in z:
        out.append([0.0 if hi[d] - lo[d] < 1e-12 else (p[d] - lo[d]) / (hi[d] - lo[d])
                    for d in range(dims)])
    return out


def weighted_score(zn: list[list[float]], weights: list[float]) -> list[float]:
    return [sum(w * v for w, v in zip(weights, p)) for p in zn]


def knee_index(z_front: list[list[float]]) -> int:
    """拐点：到两端点连线距离最大的前沿点（归一化后计算）。"""
    if len(z_front) < 3:
        return 0
    zn = normalize(z_front)
    pts = sorted(range(len(zn)), key=lambda i: zn[i][0])
    a, b = zn[pts[0]], zn[pts[-1]]
    best_i, best_d = pts[0], -1.0
    for i in pts[1:-1]:
        p = zn[i]
        # 点到直线 ab 的距离
        num = abs((b[0] - a[0]) * (a[1] - p[1]) - (a[0] - p[0]) * (b[1] - a[1]))
        den = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 or 1.0
        d = num / den
        if d > best_d:
            best_d, best_i = d, i
    return best_i


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pareto front / hypervolume / weighted ranking")
    ap.add_argument("--csv", required=True, help="候选方案表（每行一个方案）")
    ap.add_argument("--objectives", required=True,
                    help='逗号分隔，形如 "cost:min,eff:max"；省略方向默认 min')
    ap.add_argument("--weights", default="", help="与 objectives 等长的权重，如 0.4,0.6；给空则等权")
    ap.add_argument("--name-col", default="方案", help="方案名列（默认 方案）")
    ap.add_argument("--out", default="", help="把非支配集写到该 CSV")
    ap.add_argument("--check", default="",
                    help='两方案支配检查，形如 "baseline=原始设计,ours=优化方案"')
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    path = Path(args.csv)
    if not path.is_file():
        print(f"[ERROR] csv not found: {path}", file=sys.stderr)
        return 2
    try:
        objectives = parse_objectives(args.objectives)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    header, rows = load_rows(path, objectives)
    # 先报"列不存在"，再报"无数值行"：列名拼错时前者才是真因
    missing = [o for o, _ in objectives if o not in header]
    if missing:
        print(f"[ERROR] column(s) missing: {missing}; header={header}", file=sys.stderr)
        return 2
    if not rows:
        print(f"[ERROR] no numeric row for objectives {[o[0] for o in objectives]} in {path}",
              file=sys.stderr)
        return 2

    z = to_min_space(rows, objectives)
    front = pareto_front(z)
    zf = [z[i] for i in front]

    weights = None
    if args.weights.strip():
        try:
            weights = [float(w) for w in args.weights.split(",")]
        except ValueError:
            print("[ERROR] --weights must be comma separated numbers", file=sys.stderr)
            return 2
        if len(weights) != len(objectives):
            print("[ERROR] --weights length must equal objectives length", file=sys.stderr)
            return 2
        s = sum(weights)
        if s <= 0:
            print("[ERROR] weights sum must be > 0", file=sys.stderr)
            return 2
        weights = [w / s for w in weights]

    zn_all = normalize(z)
    scores = weighted_score(zn_all, weights) if weights else [float("nan")] * len(z)
    # 超体积在归一化空间计算，跨题/跨量纲才可比
    hv = hypervolume_2d([zn_all[i] for i in front])
    knee = knee_index(zf)

    report = {
        "csv": str(path),
        "objectives": [{"name": n, "direction": d} for n, d in objectives],
        "weights": weights,
        "rows_total": len(rows),
        "pareto_points": len(front),
        "hypervolume_2d": None if hv != hv else round(hv, 6),
        "knee": rows[front[knee]]["raw"].get(args.name_col, f"row{front[knee]}") if front else None,
        "front": [
            {
                "name": rows[i]["raw"].get(args.name_col, f"row{i}"),
                "objectives": {n: rows[i]["vals"][k] for k, (n, _) in enumerate(objectives)},
                "weighted_score": None if scores[i] != scores[i] else round(scores[i], 4),
            }
            for i in front
        ],
        "best_by_weighted": (
            None if not weights or not front else
            rows[min(front, key=lambda i: scores[i])]["raw"].get(args.name_col, "")
        ),
    }

    if args.check.strip():
        pairs = {}
        for part in args.check.split(","):
            if "=" not in part:
                print(f"[ERROR] --check item must be key=方案名: {part}", file=sys.stderr)
                return 2
            k, v = part.split("=", 1)
            pairs[k.strip()] = v.strip()
        idx = {}
        for i, r in enumerate(rows):
            name = r["raw"].get(args.name_col, "")
            if name:
                idx[name] = i
        verdict = {}
        names = list(pairs.values())
        if len(names) != 2:
            print("[ERROR] --check needs exactly two items", file=sys.stderr)
            return 2
        a_name, b_name = names
        if a_name not in idx or b_name not in idx:
            print(f"[ERROR] 方案名未找到: {[n for n in names if n not in idx]}（用 --name-col 指定列）",
                  file=sys.stderr)
            return 2
        ia, ib = idx[a_name], idx[b_name]
        verdict = {
            "a": a_name, "b": b_name,
            "a_dominates_b": dominates(z[ia], z[ib]),
            "b_dominates_a": dominates(z[ib], z[ia]),
            "objective_gap": {
                n: round(rows[ib]["vals"][k] - rows[ia]["vals"][k], 6)
                for k, (n, _) in enumerate(objectives)
            },
        }
        report["check"] = verdict

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_header = header + ["归一化加权分"]
        with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(out_header)
            for i in sorted(front, key=lambda i: (scores[i] if weights else 0.0)):
                w.writerow([rows[i]["raw"].get(h, "") for h in header] +
                           ["" if scores[i] != scores[i] else f"{scores[i]:.4f}"])
        report["out"] = str(out_path)

    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.quiet:
        print(json.dumps({"pareto_points": report["pareto_points"],
                          "hypervolume_2d": report["hypervolume_2d"],
                          "best_by_weighted": report["best_by_weighted"]},
                         ensure_ascii=False))
    else:
        print(payload)
        if report["pareto_points"] == 0:
            print("[WARN] 非支配集为空：请检查目标方向（min/max）是否写反", file=sys.stderr)
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
