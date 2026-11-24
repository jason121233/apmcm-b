#!/usr/bin/env python3
"""apmcm-b :: gci.py

网格/时间步无关性：三套网格 Richardson 外推 + GCI（Roache）。
用于 2022 气动、2023 温室、2024 空调这类需要"网格无关性"证据的 B 题。

用法：
  python gci.py --fine 0.2810 --medium 0.2835 --coarse 0.2912 --ratio 2
  python gci.py --fine 0.281 --medium 0.283 --coarse 0.291 --ratio 1.5 --safety 1.25 --out gci.csv

约定：fine/medium/coarse 是同一监测量在三套**逐次加密**网格上的值（网格尺寸比 r）。
输出：p（观测阶）、外推值、fine 网格相对误差、GCI_fine、判定（PASS/WARN/FAIL）。
PASS 条件：单调收敛 + p 在 [0.5, 4] + GCI_fine ≤ 2%。
"""
from __future__ import annotations

import argparse
import csv
import math
import sys


def gci(fine: float, medium: float, coarse: float, ratio: float, safety: float = 1.25):
    d1 = medium - fine
    d2 = coarse - medium
    if abs(d1) < 1e-15 or abs(d2) < 1e-15:
        return None
    sign = 1.0 if d1 * d2 > 0 else -1.0       # 同号 = 单调收敛
    p = math.log(abs(d2 / d1)) / math.log(ratio) if abs(d1) > 0 else float("nan")
    f_ext = fine + (fine - medium) / (ratio ** p - 1.0)
    e_fine = abs((fine - medium) / fine) if fine else float("inf")
    gci_fine = safety * e_fine / (ratio ** p - 1.0) if ratio ** p != 1 else float("inf")
    return {"p": p, "sign": sign, "f_ext": f_ext, "e_fine": e_fine, "gci": gci_fine}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="GCI / grid independence")
    ap.add_argument("--fine", type=float, required=True)
    ap.add_argument("--medium", type=float, required=True)
    ap.add_argument("--coarse", type=float, required=True)
    ap.add_argument("--ratio", type=float, default=2.0, help="grid refinement ratio r")
    ap.add_argument("--safety", type=float, default=1.25)
    ap.add_argument("--limit", type=float, default=2.0, help="GCI_fine pass limit in percent")
    ap.add_argument("--out", default="")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if args.ratio <= 1:
        print("[ERROR] ratio must be > 1", file=sys.stderr)
        return 2
    res = gci(args.fine, args.medium, args.coarse, args.ratio, args.safety)
    if res is None:
        print("[ERROR] zero difference between grids; check inputs", file=sys.stderr)
        return 2

    p, sign, f_ext = res["p"], res["sign"], res["f_ext"]
    gci_pct = res["gci"] * 100
    status = "PASS"
    notes = []
    if sign < 0:
        status, notes = "FAIL", ["not monotonic (differences change sign)"]
    elif not (0.5 <= p <= 4.0):
        status = "WARN"
        notes.append(f"observed order p={p:.2f} outside [0.5, 4]")
    if gci_pct > args.limit:
        status = "FAIL"
        notes.append(f"GCI {gci_pct:.2f}% > {args.limit:.1f}%")

    rows = [
        ["fine", f"{args.fine:.6g}"],
        ["medium", f"{args.medium:.6g}"],
        ["coarse", f"{args.coarse:.6g}"],
        ["ratio", f"{args.ratio:.4g}"],
        ["p_observed", f"{p:.4f}"],
        ["f_extrapolated", f"{f_ext:.6g}"],
        ["rel_error_fine(%)", f"{res['e_fine'] * 100:.4f}"],
        ["GCI_fine(%)", f"{gci_pct:.4f}"],
        ["status", status],
        ["notes", "; ".join(notes)],
    ]
    if args.out:
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["item", "value"])
            w.writerows(rows)
        if not args.quiet:
            print(f"[OK] -> {args.out}")
    if not args.quiet:
        print(f"[{status}] p={p:.3f} GCI_fine={gci_pct:.2f}% "
              f"f_ext={f_ext:.6g}" + (f" ({'; '.join(notes)})" if notes else ""))
    return 0 if status == "PASS" else (1 if status == "FAIL" else 0)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
