#!/usr/bin/env python3
"""B4 时序题求解骨架（纯标准库，无 numpy/sklearn 也能跑）。

用法：
  1) 复制为 求解/问题1/问题1_求解.py
  2) 只改下面 CONFIG 三行：数据文件、时间列、目标列
  3) 在 求解/问题1 目录下运行：python 问题1_求解.py
产物：结果/指标.csv、验证/回测.csv、验证/模型对比.csv

写的模型只是基线档（naive / 均值 / 线性趋势 / 移动平均）。
正式赛题请在此基础上换成 ARIMA / 随机森林 / LSTM，但回测与指标口径照抄本文件。
"""
import csv
import math
import os
import statistics as st

# ---------------------------------------------------------------- CONFIG
DATA_PATH = r"../../附件/data.csv"   # 赛题附件（只读）
TIME_COL = "date"                    # 时间列名
TARGET_COL = "value"                 # 目标列名
FOLDS = 3                            # 滚动折数 >= 3
MA_WINDOW = 3                        # 移动平均窗口

OUT_DIR = "结果"
VAL_DIR = "验证"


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
    mape = 100 * sum(abs(a - b) / abs(a) for a, b in zip(y, yhat) if a) / n
    nse = 1 - sum((a - b) ** 2 for a, b in zip(y, yhat)) / \
        sum((a - sum(y) / n) ** 2 for a in y) if len(set(y)) > 1 else float("nan")
    return {"RMSE": rmse, "MAE": mae, "MAPE(%)": mape, "NSE": nse}


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(VAL_DIR, exist_ok=True)
    data = read_series(DATA_PATH, TIME_COL, TARGET_COL)
    if len(data) < 12:
        raise SystemExit(f"样本太少（{len(data)} 条），请检查 DATA_PATH / 列名")

    folds = expanding_folds(len(data), FOLDS)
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

    with open(os.path.join(VAL_DIR, "回测.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["折", "训练起", "训练止", "测试起", "测试止", "模型",
                    "RMSE", "MAE", "MAPE(%)", "MASE", "NSE"])
        w.writerows(backtest_rows)

    with open(os.path.join(VAL_DIR, "模型对比.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["模型", "类型", "RMSE", "MAE", "MAPE(%)", "MASE", "NSE", "折数"])
        for name, vals in agg.items():
            mean = [sum(v[i] for v in vals) / len(vals) for i in range(5)]
            w.writerow([name, "基线" if name in ("naive", "mean") else "经典",
                        f"{mean[0]:.3f}", f"{mean[1]:.3f}", f"{mean[2]:.2f}",
                        f"{mean[3]:.3f}", f"{mean[4]:.3f}", len(vals)])

    last_train = data[:-1]
    next_x = len(last_train)
    a, b = linear_trend(last_train)
    forecast = a + b * next_x
    with open(os.path.join(OUT_DIR, "指标.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["方案", "对象", "预测值", "备注"])
        w.writerow(["linear_trend", TARGET_COL, f"{forecast:.3f}", "下一期点预测（示例）"])
    print(f"rows={len(data)} folds={len(folds)} forecast={forecast:.3f}")


if __name__ == "__main__":
    main()
