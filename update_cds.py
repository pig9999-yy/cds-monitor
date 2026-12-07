import io
import os
import time
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from scipy.optimize import brentq

# 监控标的：(代码, 名称匹配正则, 默认固定票息, 当前参考利差bp用于校准方向)
WATCHLIST = [
    ("ORCL",  "ORACLE",                   0.01, 394.0),
    ("CRWV",  "COREWEAVE",                0.05, 1264.0),
    ("AAPL",  "APPLE",                    0.01, 42.0),
    ("MSFT",  "MICROSOFT",                0.01, 48.0),
    ("NVDA",  "NVIDIA",                   0.01, 137.0),
    ("GOOGL", "ALPHABET|GOOGLE",          0.01, 92.5),
    ("AMZN",  "AMAZON",                   0.01, 91.5),
    ("META",  "META PLATFORMS",           0.01, 117.0),
    ("AVGO",  "BROADCOM",                 0.01, 180.6),
    ("BRK.B", "BERKSHIRE",                0.01, 14.0),
    ("AMD",   "ADVANCED MICRO",           0.01, 145.0),
    ("SPCX",  "SPACE EXPLORATION|SPACEX", 0.01, 280.0),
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


def solve_spread_bp(target_uf: float, coupon: float, trade_date: date, mat_date: date) -> float | None:
    """安全反算等效利差 (bp)，无解时返回 None"""
    lo, hi = 1e-5, 0.90
    f_lo = cds_dirty_upfront(lo, coupon, trade_date, mat_date) - target_uf
    f_hi = cds_dirty_upfront(hi, coupon, trade_date, mat_date) - target_uf
    if f_lo * f_hi > 0:
        return None
    try:
        return brentq(lambda s: cds_dirty_upfront(s, coupon, trade_date, mat_date) - target_uf, lo, hi) * 10000.0
    except Exception:
        return None


def fetch_and_parse_day(target_date: date, ref_map: dict[str, float]) -> list[dict]:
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
    for ticker, kw, default_cpn, seed_bp in WATCHLIST:
        sub = df[
            text.str.contains(kw, regex=True)
            & (df["Action type"] == "NEWT")
            & (df["Event type"] == "TRAD")
            & (df["Expiration Date"] == mat_str)
            & (df["Execution Timestamp"].astype(str).str.startswith(date_str))
        ]
        if sub.empty:
            continue

        # 优先用当天直接报 Spread 的中位数作为锚点，其次用相邻交易日价格
        ref_bp = ref_map.get(ticker, seed_bp)
        direct_sps = sub["Spread-Leg 1"].dropna().astype(float)
        if not direct_sps.empty:
            norm_sps = [v * 10000.0 if v < 1 else v for v in direct_sps]
            ref_bp = float(np.median(norm_sps))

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
                    if notional <= 0:
                        continue
                    uf_pct = abs(float(row["Other payment amount"]) / notional)
                    cpn = float(row["Fixed rate-Leg 1"]) if pd.notna(row["Fixed rate-Leg 1"]) else default_cpn
                    if cpn > 0.5:
                        cpn /= 100.0

                    # 同时试算正/负前期费用两个解，自动选择最贴近锚点的合理解（兼容 100bp/500bp 混报与跨线场景）
                    cands = []
                    for sgn in (+1, -1):
                        val = solve_spread_bp(sgn * uf_pct, cpn, target_date, mat_date)
                        if val is not None:
                            cands.append(val)
                    if cands:
                        bp = min(cands, key=lambda x: abs(x - ref_bp))
                        trades.append((str(row["Execution Timestamp"]), bp))
                except Exception:
                    continue

        if not trades:
            continue

        trades.sort(key=lambda x: x[0])
        vals = [x[1] for x in trades]

        # 异常值过滤：剔除偏离当日中位数超过 25% 的孤立错单
        if len(vals) >= 3:
            med = float(np.median(vals))
            filtered = [x for x in trades if abs(x[1] - med) / max(med, 1.0) <= 0.25]
            if filtered:
                trades = filtered
        elif len(vals) == 2:
            if abs(vals[0] - vals[1]) / max(min(vals), 1.0) > 0.25:
                trades = [min(trades, key=lambda x: abs(x[1] - ref_bp))]

        clean_vals = [x[1] for x in trades]
        close_bp = round(clean_vals[-1], 1)
        pd_5y = round((1 - np.exp(-5 * (close_bp / 10000.0) / 0.6)) * 100, 1)

        # 更新锚点供相邻交易日使用
        ref_map[ticker] = close_bp

        results.append({
            "date": date_str,
            "ticker": ticker,
            "close_bp": close_bp,
            "min_bp": round(min(clean_vals), 1),
            "max_bp": round(max(clean_vals), 1),
            "trades": len(clean_vals),
            "pd_5y_pct": pd_5y,
        })
    return results


def update_readme(hist: pd.DataFrame):
    """把各标的最近一个成交日的汇总表直接写进 README.md"""
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    d_min = hist["date"].min() if not hist.empty else "-"
    d_max = hist["date"].max() if not hist.empty else "-"
    lines = [
        "# 美股单名 5Y CDS 自动监控",
        f"\n最后更新（UTC）：`{now_utc}` | 历史覆盖：`{d_min}` 至 `{d_max}`\n",
        "| 标的 | 最近成交日 | 收盘 (bp) | 较上次变动 | 区间最低 – 最高 | 成交笔数 | 5年隐含违约 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for ticker, *_ in WATCHLIST:
        sub = hist[hist["ticker"] == ticker].sort_values("date")
        if sub.empty:
            lines.append(f"| **{ticker}** | - | - | - | - | 0 | - |")
            continue
        last = sub.iloc[-1]
        if len(sub) >= 2:
            diff = round(last["close_bp"] - sub.iloc[-2]["close_bp"], 1)
            diff_str = f"{diff:+.1f}bp"
        else:
            diff_str = "-"
        rng_str = f"{sub['close_bp'].min():.1f} – {sub['close_bp'].max():.1f}"
        lines.append(
            f"| **{ticker}** | {last['date']} | **{last['close_bp']}** | {diff_str} | {rng_str} | {int(last['trades'])} | {last['pd_5y_pct']}% |"
        )
    SUMMARY_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    force_rebuild = os.getenv("FORCE_REBUILD", "false").lower() == "true"

    if DATA_FILE.exists() and not force_rebuild:
        hist = pd.read_csv(DATA_FILE)
        existing_dates = set(hist["date"].astype(str))
    else:
        hist = pd.DataFrame(columns=["date", "ticker", "close_bp", "min_bp", "max_bp", "trades", "pd_5y_pct"])
        existing_dates = set()

    # 初始化各标的参考利差（有历史库就用最新收盘，否则用预设最新值）
    ref_map = {t: seed for t, _, _, seed in WATCHLIST}
    if not hist.empty:
        for t, g in hist.sort_values("date").groupby("ticker"):
            ref_map[t] = float(g.iloc[-1]["close_bp"])

    # 默认：首次或清空重建拉 365 天（过往一年），日常定时任务检查最近 3 天
    default_days = "365" if hist.empty else "3"
    lookback_days = int(os.getenv("LOOKBACK_DAYS", default_days))

    end_dt = date.today() - timedelta(days=1)
    start_dt = end_dt - timedelta(days=lookback_days)

    # 倒序从最近一天往回拉，确保最新价格锚点平滑向历史传递
    all_days = []
    cur = end_dt
    while cur >= start_dt:
        if cur.weekday() < 5 and cur.strftime("%Y-%m-%d") not in existing_dates:
            all_days.append(cur)
        cur -= timedelta(days=1)

    print(f"准备检查 {len(all_days)} 个交易日 ({start_dt} ~ {end_dt})...")
    new_rows = []
    for idx, d in enumerate(all_days, 1):
        d_str = d.strftime("%Y-%m-%d")
        try:
            day_rows = fetch_and_parse_day(d, ref_map)
            if day_rows:
                print(f"[{idx}/{len(all_days)}] [OK] {d_str}: {len(day_rows)} 家")
                new_rows.extend(day_rows)
            else:
                print(f"[{idx}/{len(all_days)}] [SKIP] {d_str}: 无数据")
        except Exception as e:
            print(f"[{idx}/{len(all_days)}] [ERR] {d_str}: {e}")
        time.sleep(0.3)

    if new_rows or force_rebuild:
        hist = pd.concat([hist, pd.DataFrame(new_rows)], ignore_index=True)
        hist = hist.drop_duplicates(subset=["date", "ticker"], keep="last").sort_values(["date", "ticker"])
        hist.to_csv(DATA_FILE, index=False)
        update_readme(hist)
        print(f"完成！已保存累计 {len(hist)} 条记录。")
    else:
        print("没有需要新增的数据。")


if __name__ == "__main__":
    main()
