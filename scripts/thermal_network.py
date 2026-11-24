#!/usr/bin/env python3
"""apmcm-b :: thermal_network.py

1D 稳态热阻网络求解器（纯标准库）。用于 2021 热辐射器、2023 温室、2024 空调等
"没有 CFD 时的降级建模"：把器件拆成节点 + 热阻 + 热源，解线性方程组。

用法：
  python thermal_network.py --nodes nodes.csv --links links.csv --out-dir 结果

nodes.csv：name,heat_W,fixed_C
  heat_W  该节点净热源（W，可为负）；fixed_C 给定温度（°C），留空表示待求节点
  （至少一个 fixed_C，否则方程奇异）
links.csv：a,b,R_K_per_W
  a/b 为节点名；R 为两节点间导热/对流/辐射线性化热阻（K/W）

输出：
  <out-dir>/节点温度.csv   name,T_C,type
  <out-dir>/热流.csv       a,b,dT_K,R_K_per_W,q_W
  <out-dir>/能量残差.csv   node,residual_W
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path


def read_nodes(path: Path):
    nodes, fixed, q = [], {}, {}
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            name = (row.get("name") or "").strip()
            if not name:
                continue
            nodes.append(name)
            q[name] = float(row.get("heat_W") or 0)
            fx = (row.get("fixed_C") or "").strip()
            if fx:
                fixed[name] = float(fx)
    return nodes, fixed, q


def read_links(path: Path):
    links = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            a = (row.get("a") or "").strip()
            b = (row.get("b") or "").strip()
            r = float(row.get("R_K_per_W") or 0)
            if not a or not b or r <= 0:
                raise ValueError(f"bad link: {row}")
            links.append((a, b, r))
    return links


def solve_linear(A: list[list[float]], b: list[float]) -> list[float]:
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[pivot][col]) < 1e-12:
            raise ValueError("singular matrix: check at least one fixed temperature and connectivity")
        M[col], M[pivot] = M[pivot], M[col]
        pv = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= pv
        for r in range(n):
            if r == col:
                continue
            fac = M[r][col]
            if fac:
                for j in range(col, n + 1):
                    M[r][j] -= fac * M[col][j]
    return [M[i][n] for i in range(n)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="1D steady thermal resistance network")
    ap.add_argument("--nodes", required=True)
    ap.add_argument("--links", required=True)
    ap.add_argument("--out-dir", default="结果")
    args = ap.parse_args(argv)

    try:
        nodes, fixed, q = read_nodes(Path(args.nodes))
        links = read_links(Path(args.links))
    except (OSError, ValueError, KeyError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    if not fixed:
        print("[ERROR] no fixed temperature node", file=sys.stderr)
        return 2

    idx = {name: i for i, name in enumerate(nodes)}
    free = [name for name in nodes if name not in fixed]
    nf = len(free)
    A = [[0.0] * nf for _ in range(nf)]
    rhs = [q.get(name, 0.0) for name in free]
    for a, b, r in links:
        if a not in idx or b not in idx:
            print(f"[ERROR] link references unknown node: {a}/{b}", file=sys.stderr)
            return 2
        g = 1.0 / r
        if a in fixed and b in fixed:
            continue
        if a in fixed:
            j = free.index(b)
            A[j][j] += g
            rhs[j] += g * fixed[a]
        elif b in fixed:
            j = free.index(a)
            A[j][j] += g
            rhs[j] += g * fixed[b]
        else:
            i, j = free.index(a), free.index(b)
            A[i][i] += g
            A[j][j] += g
            A[i][j] -= g
            A[j][i] -= g

    try:
        t_free = solve_linear(A, rhs)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    temps = dict(fixed)
    temps.update({name: t_free[i] for i, name in enumerate(free)})

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "节点温度.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["name", "T_C", "type"])
        for name in nodes:
            w.writerow([name, f"{temps[name]:.4f}", "fixed" if name in fixed else "free"])

    flows = []
    for a, b, r in links:
        dT = temps[a] - temps[b]
        flows.append((a, b, dT, r, dT / r))
    with (out / "热流.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["a", "b", "dT_K", "R_K_per_W", "q_W"])
        for a, b, dT, r, qv in flows:
            w.writerow([a, b, f"{dT:.4f}", f"{r:.6g}", f"{qv:.4f}"])

    residual = {}
    for name in nodes:
        bal = q.get(name, 0.0)
        for a, b, dT, r, qv in flows:
            if a == name:
                bal -= qv
            elif b == name:
                bal += qv
        residual[name] = bal
    with (out / "能量残差.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["node", "residual_W", "type"])
        for name in nodes:
            w.writerow([name, f"{residual[name]:.6f}",
                        "fixed" if name in fixed else "free"])

    # 只有自由节点的能量残差才是方程误差；固定节点的残差是边界需要补的热量
    max_res = max((abs(residual[name]) for name in nodes if name not in fixed), default=0.0)
    print(f"[OK] nodes={len(nodes)} links={len(links)} max_residual={max_res:.3e} W -> {out}")
    return 0 if max_res <= 1e-6 else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
