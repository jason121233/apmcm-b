#!/usr/bin/env python3
"""apmcm-b :: tmm.py

多层膜传输矩阵法（TMM，正入射，相干多层 + 半无限基底）。
用于 2021/2025 这类"辐射制冷 / 选择性发射器 / 多层膜"B 题：算 R(λ)、T(λ)、A(λ)，
再配合普朗克/大气窗口积分算净冷却功率。纯标准库，无需 numpy。

用法：
  python tmm.py --layers "TiO2,2.35,0.0,140;SiO2,1.46,0.0,260" --n0 1.0 --ns 1.5 \
      --lambda 400:2000:50 --out tmm.csv
  python tmm.py --layers-file layers.csv --lambda 300:2500:10 --out tmm.csv

layers.csv 每行：name,n,k,thickness_nm（k 为消光系数，0 表示透明）
波长与厚度单位均为 nm；输出 CSV 列：lambda_nm,R,T,A,one_minus_R。

注意：T 是"进入基底"的透射通量，A 是膜系自身吸收（1-R-T）。
金属基底不透明时，热发射率应取 one_minus_R（=1-R），不要用 A。
"""
from __future__ import annotations

import argparse
import cmath
import csv
import math
import sys
from pathlib import Path


def parse_layers(text: str) -> list[tuple[str, complex, float]]:
    layers = []
    for part in text.split(";"):
        part = part.strip()
        if not part:
            continue
        fields = [f.strip() for f in part.split(",")]
        if len(fields) != 4:
            raise ValueError(f"layer needs name,n,k,d: {part}")
        name, n, k, d = fields
        layers.append((name, complex(float(n), float(k)), float(d)))
    return layers


def read_layers_csv(path: Path) -> list[tuple[str, complex, float]]:
    out = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            out.append((row.get("name", "layer"),
                        complex(float(row["n"]), float(row.get("k") or 0)),
                        float(row["thickness_nm"])))
    return out


def layer_matrix(n: complex, d: float, lam: float) -> tuple[complex, complex, complex, complex]:
    """单层特征矩阵 [[cosδ, i sinδ/η], [i η sinδ, cosδ]]，正入射 η=n。"""
    delta = 2.0 * math.pi * n * d / lam
    cos_d = cmath.cos(delta)
    sin_d = cmath.sin(delta)
    return cos_d, 1j * sin_d / n, 1j * n * sin_d, cos_d


def stack_response(layers, n0: float, ns: complex, lam: float) -> tuple[float, float, float]:
    m00, m01, m10, m11 = 1 + 0j, 0j, 0j, 1 + 0j
    for _, n, d in layers:
        a, b, c, e = layer_matrix(n, d, lam)
        m00, m01, m10, m11 = (m00 * a + m01 * c, m00 * b + m01 * e,
                             m10 * a + m11 * c, m10 * b + m11 * e)
    # [B; C] = M * [1; ηs]
    B = m00 + m01 * ns
    C = m10 + m11 * ns
    y = C / B
    r = (n0 - y) / (n0 + y)
    R = abs(r) ** 2
    T = 4.0 * n0 * ns.real / abs(n0 * B + C) ** 2
    A = max(0.0, 1.0 - R - T)
    return R, T, A


def parse_range(text: str) -> list[float]:
    parts = [float(x) for x in text.split(":")]
    if len(parts) == 1:
        return parts
    if len(parts) == 2:
        start, stop = parts
        step = 10.0
    elif len(parts) == 3:
        start, stop, step = parts
    else:
        raise ValueError("--lambda expects start:stop[:step]")
    if step <= 0 or stop < start:
        raise ValueError("bad lambda range")
    vals, x = [], start
    while x <= stop + 1e-9:
        vals.append(x)
        x += step
    return vals


def parse_complex(text: str) -> complex:
    parts = [p.strip() for p in str(text).split(",")]
    if len(parts) == 1:
        return complex(float(parts[0]), 0.0)
    return complex(float(parts[0]), float(parts[1]))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="multilayer TMM at normal incidence")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--layers", help='semicolon list: "name,n,k,d_nm;..."')
    g.add_argument("--layers-file", help="CSV with name,n,k,thickness_nm")
    ap.add_argument("--n0", type=float, default=1.0, help="incident medium index (air=1.0)")
    ap.add_argument("--ns", default="1.5", help="substrate index; use 'n,k' for metal, e.g. '1.44,7.6'")
    ap.add_argument("--lambda", dest="lam", default="400:2000:50")
    ap.add_argument("--out", default="")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    layers = parse_layers(args.layers) if args.layers else read_layers_csv(Path(args.layers_file))
    if not layers:
        print("[ERROR] no layers", file=sys.stderr)
        return 2
    ns = parse_complex(args.ns)
    try:
        lams = parse_range(args.lam)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    rows = []
    for lam in lams:
        R, T, A = stack_response(layers, args.n0, ns, lam)
        rows.append([f"{lam:.1f}", f"{R:.6f}", f"{T:.6f}", f"{A:.6f}", f"{1.0 - R:.6f}"])
        if abs(R + T + A - 1.0) > 1e-6:
            print(f"[WARN] energy not conserved at {lam}: R+T+A={R + T + A:.8f}",
                  file=sys.stderr)

    header = ["lambda_nm", "R", "T", "A", "one_minus_R"]
    if args.out:
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)
        if not args.quiet:
            print(f"[OK] {len(rows)} wavelengths -> {args.out}")
    else:
        w = csv.writer(sys.stdout)
        w.writerow(header)
        w.writerows(rows)

    if not args.quiet:
        r_avg = sum(float(r[1]) for r in rows) / len(rows)
        t_avg = sum(float(r[2]) for r in rows) / len(rows)
        a_avg = sum(float(r[3]) for r in rows) / len(rows)
        print(f"[SUMMARY] layers={len(layers)} points={len(rows)} "
              f"<R>={r_avg:.3f} <T>={t_avg:.3f} <A>={a_avg:.3f}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
