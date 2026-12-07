import io
import os
import time
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from scipy.optimize import brentq

# 监控标的：(代码, 名称匹配正则, 默认固定票息, 默认利差相对票息方向: +1高于票息, -1低于票息)
WATCHLIST = [
    ("ORCL",  "ORACLE",                   0.01, +1),
    ("CRWV",  "COREWEAVE",                0.05, +1),
    ("AAPL",  "APPLE",                    0.01, -1),
    ("MSFT",  "MICROSOFT",                0.01, -1),
    ("NVDA",  "NVIDIA",                   0.01, +1),
    ("GOOGL", "ALPHABET|GOOGLE",          0.01, -1),
    ("AMZN",  "AMAZON",                   0.01, -1),
    ("META",  "META PLATFORMS",           0.01, +1),
    ("AVGO",  "BROADCOM",                 0.01, +1),
    ("BRK.B", "BERKSHIRE",                0.01, -1),
    ("AMD",   "ADVANCED MICRO",           0.01, +1),
    ("SPCX",  "SPACE EXPLORATION|SPACEX", 0.01, +1),
]

BASE_URL = "https://pddata.dtcc.com/ppd/api/report/cumulative/sec/SEC_CUMULATIVE_CREDITS_{dt}.zip"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; CDSMonitor/1.0)"}
DATA_FILE = Path("data/cds_history.csv")
SUMMARY_FILE = Path("README.md")


def get_5y_imm_maturity(d: date) -> date:
    """按 ISDA 半年滚息规则 (3/20, 9/20) 动态计算当日对应的 5Y 主力合约到期日"""
    if d < date(d.year, 3, 20):
        return date(d.year + 4, 12, 20)
    elif d < date(d.year, 9, 20):
        return date(d.year + 5, 6, 20)
    else:
        return date(d.year + 5, 12, 20)


def get_prev_imm(d: date) -> date:
    """获取交易日之前的最近一个 IMM 付息日"""
    candidates = []
    for y in [d.year - 1, d.year]:
        for m in [3, 6, 9, 12]:
            dt = date(y, m, 20)
            if dt.weekday() == 5:
                dt = date(y, m, 22)
            elif dt.weekday() == 6:
                dt = date(y, m, 21)
            if dt <= d:
                candidates.append(dt)
    return max(candidates)


def cds_dirty_upfront(spread, coupon, trade_date: date, mat_date: date, r=0.044, R=0.40):
    prev_imm = get_prev_imm(trade_date)
    dates = []
    y, m = trade_date.year, ((trade_date.month - 1) // 3 + 1) * 3
    while True:
        dt = date(y, m, 20)
        if dt > trade_date:
            dates.append(dt)
        if dt >= mat_date:
            break
        m += 3
        if m > 12:
            m, y = 3, y + 1

    lam = spread / (1.0 - R)
    pv_prem_unit = 0.0
    prev_d = prev_imm
    for dt in dates:
        dcf = (dt - prev_d).days / 360.0
        ti = (dt - trade_date).days / 365.0
        t_start = max(0.0, (prev_d - trade_date).days / 365.0)
        s_i, s_start = np.exp(-lam * ti), np.exp(-lam * t_start)
        pv_prem_unit += dcf * np.exp(-r * ti) * s_i
        t_mid = 0.5 * (t_start + ti)
        acc_frac = ((trade_date.toordinal() + t_mid * 365.0) - prev_d.toordinal()) / 360.0
        pv_prem_unit += acc_frac * np.exp(-r * t_mid) * (s_start - s_i)
        prev_d = dt

    accrued_unit = ((trade_date - prev_imm).days + 1) / 360.0
    clean_rpv01 = pv_prem_unit - accrued_unit
    return (spread - coupon) * clean_rpv01 - coupon * accrued_unit


def fetch_and_parse_day(target_date: date) -> list[dict]:
    url = BASE_URL.format(dt=target_date.strftime("%Y_%m_%d"))
    resp = requests.get(url, headers=HEADERS, timeout=30)
    if resp.status_code == 404:
        return []
    resp.raise_for_status()

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        with zf.open(zf.namelist()[0]) as f:
            df = pd.read_csv(f, low_memory=False)

    if df.empty:
        return []

    date_str = target_date.strftime("%Y-%m-%d")
    mat_date = get_5y_imm_maturity(target_date)
    mat_str = mat_date.strftime("%Y-%m-%d")
    text = (df["Underlying Asset Name"].fillna("") + " | " + df["UPI Underlier Name"].fillna("")).str.upper()

    results = []
    for ticker, kw, default_cpn, default_sign in WATCHLIST:
        sub = df[
            text.str.contains(kw, regex=True)
            & (df["Action type"] == "NEWT")
            & (df["Event type"] == "TRAD")
            & (df["Expiration Date"] == mat_str)
            & (df["Execution Timestamp"].astype(str).str.startswith(date_str))
        ]
        if sub.empty:
            continue

        # 如果当天有直接报 Spread 的成交，用它自动校准方向，防止标的跨过 100bp 票息线时符号出错
        sign = default_sign
        direct_sps = sub["Spread-Leg 1"].dropna().astype(float)
        if not direct_sps.empty:
            ref_sp = direct_sps.iloc[-1]
            ref_sp = ref_sp if ref_sp < 1 else ref_sp / 10000.0
            sign = +1 if ref_sp >= default_cpn else -1

        trades = []
        for _, row in sub.iterrows():
            sp = row["Spread-Leg 1"]
            if pd.notna(sp):
                sp_val = float(sp)
                bp = sp_val * 10000.0 if sp_val < 1 else sp_val
                trades.append((str(row["Execution Timestamp"]), bp))
            elif pd.notna(row["Other payment amount"]) and pd.notna(row["Notional amount-Leg 1"]):
                try:
                    notional = float(str(row["Notional amount-Leg 1"]).replace(",", "").rstrip("+"))
                    uf_pct = float(row["Other payment amount"]) / notional
                    cpn = float(row["Fixed rate-Leg 1"]) if pd.notna(row["Fixed rate-Leg 1"]) else default_cpn
                    if cpn > 0.5:
                        cpn /= 100.0
                    target_uf = sign * abs(uf_pct)
                    sp_imp = brentq(lambda s: cds_dirty_upfront(s, cpn, target_date, mat_date) - target_uf, 1e-5, 0.8)
                    trades.append((str(row["Execution Timestamp"]), sp_imp * 10000.0))
                except Exception:
                    continue

        if trades:
            trades.sort(key=lambda x: x[0])
            vals = [x[1] for x in trades]
            close_bp = round(vals[-1], 1)
            pd_5y = round((1 - np.exp(-5 * (close_bp / 10000.0) / 0.6)) * 100, 1)
            results.append({
                "date": date_str,
                "ticker": ticker,
                "close_bp": close_bp,
                "min_bp": round(min(vals), 1),
                "max_bp": round(max(vals), 1),
                "trades": len(vals),
                "pd_5y_pct": pd_5y,
            })
    return results


def update_readme(hist: pd.DataFrame):
    """把各标的最近一个成交日的汇总表直接写进 README.md，打开仓库就能看"""
    lines = [
        "# 美股单名 5Y CDS 自动监控",
        f"\n最后更新（UTC）：`{datetime.utcnow().strftime('%Y-%m-%d %H:%M')}`\n",
        "| 标的 | 最近成交日 | 收盘 (bp) | 较上次变动 | 成交笔数 | 5年隐含违约 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for ticker, *_ in WATCHLIST:
        sub = hist[hist["ticker"] == ticker].sort_values("date")
        if sub.empty:
            lines.append(f"| **{ticker}** | - | - | - | 0 | - |")
            continue
        last = sub.iloc[-1]
        if len(sub) >= 2:
            diff = round(last["close_bp"] - sub.iloc[-2]["close_bp"], 1)
            diff_str = f"{diff:+.1f}bp"
        else:
            diff_str = "-"
        lines.append(
            f"| **{ticker}** | {last['date']} | **{last['close_bp']}** | {diff_str} | {int(last['trades'])} | {last['pd_5y_pct']}% |"
        )
    SUMMARY_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    if DATA_FILE.exists():
        hist = pd.read_csv(DATA_FILE)
        existing_dates = set(hist["date"].astype(str))
    else:
        hist = pd.DataFrame(columns=["date", "ticker", "close_bp", "min_bp", "max_bp", "trades", "pd_5y_pct"])
        existing_dates = set()

    # 回补天数：首次运行默认拉过去 30 天，平时定时跑只检查最近 3 天
    lookback_days = int(os.getenv("LOOKBACK_DAYS", "30" if hist.empty else "3"))
    end_dt = date.today() - timedelta(days=1)
    start_dt = end_dt - timedelta(days=lookback_days)

    new_rows = []
    cur = start_dt
    while cur <= end_dt:
        d_str = cur.strftime("%Y-%m-%d")
        if cur.weekday() < 5 and d_str not in existing_dates:
            try:
                day_rows = fetch_and_parse_day(cur)
                if day_rows:
                    print(f"[OK] {d_str}: 提取到 {len(day_rows)} 家公司")
                    new_rows.extend(day_rows)
                else:
                    print(f"[SKIP] {d_str}: 无有效数据")
            except Exception as e:
                print(f"[ERR] {d_str}: {e}")
            time.sleep(0.5)
        cur += timedelta(days=1)

    if new_rows:
        hist = pd.concat([hist, pd.DataFrame(new_rows)], ignore_index=True)
        hist = hist.drop_duplicates(subset=["date", "ticker"], keep="last").sort_values(["date", "ticker"])
        hist.to_csv(DATA_FILE, index=False)
        update_readme(hist)
        print(f"已保存，累计 {len(hist)} 条记录。")
    else:
        print("没有需要新增的数据。")


if __name__ == "__main__":
    main()
