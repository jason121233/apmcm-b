#!/usr/bin/env python3
"""B4 时序题求解骨架（纯标准库核心；有 matplotlib 时顺手出图）。

用法：
  1) 复制为 求解/问题1/问题1_求解.py
  2) 只改下面 CONFIG 四行：数据文件、时间列、目标列、折数
  3) 任意目录运行：python 求解/问题1/问题1_求解.py（产物路径按脚本位置定位，不依赖 cwd）
产物：结果/方案对比.csv、结果/指标.csv、求解/验证/回测.csv、求解/验证/模型对比.csv、图片/时序图.png（可选）

写的模型只是基线档（naive / 均值 / 线性趋势 / 移动平均）。
正式赛题请在此基础上换成 ARIMA / 随机森林 / LSTM，但回测与指标口径照抄本文件。
时间列请用 ISO 格式（YYYY-MM-DD）；非 ISO 格式先在 read_series 里加解析，否则按字符串排序会错。
"""
import csv
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # 求解/问题X/
RESULT_DIR = HERE / "结果"                       # 每问一份结果
VAL_DIR = HERE.parent / "验证"                    # SKILL §0 契约：回测/模型对比放 求解/验证/
FIG_DIR = HERE / "图片"

# ---------------------------------------------------------------- CONFIG
DATA_PATH = HERE.parent.parent / "附件" / "data.csv"   # 赛题附件（只读）
TIME_COL = "date"                    # 时间列名
TARGET_COL = "value"                 # 目标列名
FOLDS = 3                            # 滚动折数 >= 3
MA_WINDOW = 3                        # 移动平均窗口

try:                                 # 出图是加分项，缺 matplotlib 不影响产物表
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except ImportError:                  # pragma: no cover
    plt = None


def read_series(path, time_col, target_col):
    rows = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            t, y = (r.get(time_col) or "").strip(), (r.get(target_col) or "").strip()
            if not t or not y:
                continue
            try:
                rows.append((t, float(y)))
            except ValueError:
                continue
    rows.sort(key=lambda x: x[0])
    return rows


def expanding_folds(n, folds):
    """扩展窗：训练段逐折加长，测试段为紧随其后的一段。"""
    test_len = max(1, n // (folds + 1))
    out = []
    for k in range(folds):
        test_end = n - (folds - k - 1) * test_len
        test_start = test_end - test_len
        train_end = test_start
        if train_end < 5:
            continue
        out.append((0, train_end, test_start, test_end))
    return out


def linear_trend(train):
    """最小二乘斜率与截距（纯标准库）。"""
    xs = list(range(len(train)))
    ys = [v for _, v in train]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx if sxx else 0.0
    return my - slope * mx, slope


def predict_naive(train, _test):
    return [train[-1][1]] * len(_test)


def predict_mean(train, _test):
    m = sum(v for _, v in train) / len(train)
    return [m] * len(_test)


def predict_trend(train, test):
    a, b = linear_trend(train)
    start = len(train)
    return [a + b * (start + i) for i in range(len(test))]


def predict_ma(train, test, window=MA_WINDOW):
    hist = [v for _, v in train]
    out = []
    for _ in test:
        window_vals = hist[-window:]
        out.append(sum(window_vals) / len(window_vals))
        hist.append(out[-1])
    return out


MODELS = {
    "naive": predict_naive,
    "mean": predict_mean,
    "linear_trend": predict_trend,
    "moving_average": predict_ma,
}


def metrics(y, yhat):
    n = len(y)
    rmse = math.sqrt(sum((a - b) ** 2 for a, b in zip(y, yhat)) / n)
    mae = sum(abs(a - b) for a, b in zip(y, yhat)) / n
    # MAPE 只在非零真实值上算；含 0 序列请改报 MASE
    nz = [(a, b) for a, b in zip(y, yhat) if a]
    mape = 100 * sum(abs(a - b) / abs(a) for a, b in nz) / len(nz) if nz else float("nan")
    mean_y = sum(y) / n
    denom = sum((a - mean_y) ** 2 for a in y)
    nse = 1 - sum((a - b) ** 2 for a, b in zip(y, yhat)) / denom if denom else float("nan")
    return {"RMSE": rmse, "MAE": mae, "MAPE(%)": mape, "NSE": nse}


def save_plot(data, folds):
    """时序 + 回测切分示意图；300 dpi、宽 >= 1800 px，满足门禁 DPI 规则。"""
    if plt is None:
        print("matplotlib 未安装：跳过 图片/时序图.png（pip install matplotlib 后重跑）")
        return
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(6.4, 4.0), dpi=300)
    ax.plot(range(len(data)), [v for _, v in data], lw=0.8, label="series")
    for tr_s, tr_e, te_s, te_e in folds:
        ax.axvspan(te_s, te_e - 1, alpha=0.2, label="test" if te_s == folds[0][2] else None)
    ax.set_xlabel("t (index)")
    ax.set_ylabel(TARGET_COL)
    ax.legend(loc="best", fontsize=6)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "时序图.png", dpi=300)
    plt.close(fig)


def main():
    for d in (RESULT_DIR, VAL_DIR):
        d.mkdir(parents=True, exist_ok=True)
    data = read_series(DATA_PATH, TIME_COL, TARGET_COL)
    if len(data) < 12:
        raise SystemExit(f"样本太少（{len(data)} 条），请检查 DATA_PATH / 列名")

    folds = expanding_folds(len(data), FOLDS)
    if len(folds) < 3:
        raise SystemExit(f"只能切出 {len(folds)} 折（<3）：样本不足或 FOLDS 设得太小")

    backtest_rows, agg = [], {}
    for fi, (tr_s, tr_e, te_s, te_e) in enumerate(folds, 1):
        train, test = data[tr_s:tr_e], data[te_s:te_e]
        y = [v for _, v in test]
        naive_mae = sum(abs(a - b) for a, b in zip(y, predict_naive(train, test))) / len(y)
        for name, fn in MODELS.items():
            yhat = fn(train, test)
            m = metrics(y, yhat)
            mase = m["MAE"] / naive_mae if naive_mae else float("nan")
            backtest_rows.append([f"F{fi}", data[tr_s][0], data[tr_e - 1][0],
                                  data[te_s][0], data[te_e - 1][0],
                                  name, f"{m['RMSE']:.3f}", f"{m['MAE']:.3f}",
                                  f"{m['MAPE(%)']:.2f}", f"{mase:.3f}", f"{m['NSE']:.3f}"])
            agg.setdefault(name, []).append((m["RMSE"], m["MAE"], m["MAPE(%)"], mase, m["NSE"]))

    with open(VAL_DIR / "回测.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["折", "训练起", "训练止", "测试起", "测试止", "模型",
                    "RMSE", "MAE", "MAPE(%)", "MASE", "NSE"])
        w.writerows(backtest_rows)

    summary = []
    with open(VAL_DIR / "模型对比.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["模型", "类型", "RMSE", "MAE", "MAPE(%)", "MASE", "NSE", "折数"])
        for name, vals in agg.items():
            mean = [sum(v[i] for v in vals) / len(vals) for i in range(5)]
            kind = "基线" if name in ("naive", "mean") else "经典"
            row = [name, kind, f"{mean[0]:.3f}", f"{mean[1]:.3f}", f"{mean[2]:.2f}",
                   f"{mean[3]:.3f}", f"{mean[4]:.3f}", len(vals)]
            w.writerow(row)
            summary.append(row)

    # 门禁 perf 要的是 结果/ 下的方案对比表（表头含『方案』/『模型』，>= 2 行）
    with open(RESULT_DIR / "方案对比.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["方案", "类型", "RMSE", "MAE", "MAPE(%)", "MASE", "NSE", "折数"])
        w.writerows(summary)

    last_train = data[:-1]
    next_x = len(last_train)
    a, b = linear_trend(last_train)
    forecast = a + b * next_x
    with open(RESULT_DIR / "指标.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["指标", "数值", "单位"])
        w.writerow(["next_step_forecast", f"{forecast:.3f}", "-"])
        w.writerow(["rows", len(data), "-"])
        w.writerow(["folds", len(folds), "-"])
    save_plot(data, folds)
    print(f"rows={len(data)} folds={len(folds)} forecast={forecast:.3f}")


if __name__ == "__main__":
    main()
