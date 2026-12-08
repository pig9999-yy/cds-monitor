import io
import os
import time
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yfinance as yf
from scipy.optimize import brentq

# 监控标的：(代码, 名称匹配正则, 默认固定票息, 当前参考利差bp)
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
    ("BRK.B", "BERKSHIRE",                0.01, 18.0),
    ("AMD",   "ADVANCED MICRO",           0.01, 144.0),
    ("SPCX",  "SPACE EXPLORATION|SPACEX", 0.01, 280.0),
]

# Yahoo Finance 代码映射（SPCX 未上市跳过，BRK.B 映射为 BRK-B）
YF_TICKER_MAP = {t: ("BRK-B" if t == "BRK.B" else t) for t, *_ in WATCHLIST if t != "SPCX"}
REV_YF_MAP = {v: k for k, v in YF_TICKER_MAP.items()}

BASE_URL = "https://pddata.dtcc.com/ppd/api/report/cumulative/sec/SEC_CUMULATIVE_CREDITS_{dt}.zip"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; CDSMonitor/1.0)"}
DATA_FILE = Path("data/cds_history.csv")
SUMMARY_FILE = Path("README.md")


def get_5y_imm_maturity(d: date) -> date:
    if d < date(d.year, 3, 20):
        return date(d.year + 4, 12, 20)
    elif d < date(d.year, 9, 20):
        return date(d.year + 5, 6, 20)
    else:
        return date(d.year + 5, 12, 20)


def get_prev_imm(d: date) -> date:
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


def attach_stock_prices(hist: pd.DataFrame) -> pd.DataFrame:
    """拉取历史区间内所有上市标的的每日收盘价，并按日期对齐写入 stock_close 列"""
    if hist.empty:
        return hist
    try:
        min_dt = pd.to_datetime(hist["date"]).min().date() - timedelta(days=7)
        max_dt = pd.to_datetime(hist["date"]).max().date() + timedelta(days=2)
        yf_list = list(YF_TICKER_MAP.values())
        raw = yf.download(yf_list, start=min_dt.isoformat(), end=max_dt.isoformat(), auto_adjust=True, progress=False)
        if raw.empty:
            return hist

        close_df = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]]
        # 补齐日历日（用前一个交易日收盘价填充，防止非美股交易日的欧洲时段 CDS 漏匹配股价）
        full_idx = pd.date_range(min_dt, max_dt, freq="D")
        close_df = close_df.reindex(full_idx).ffill()
        close_df.index = close_df.index.strftime("%Y-%m-%d")

        melted = (
            close_df.reset_index()
            .rename(columns={"index": "date"})
            .melt(id_vars="date", var_name="yf_ticker", value_name="stock_close")
        )
        melted["ticker"] = melted["yf_ticker"].map(REV_YF_MAP)
        melted["stock_close"] = melted["stock_close"].round(2)
        melted = melted.dropna(subset=["ticker", "stock_close"])[["date", "ticker", "stock_close"]]

        if "stock_close" in hist.columns:
            hist = hist.drop(columns=["stock_close"])
        hist = hist.merge(melted, on=["date", "ticker"], how="left")
        print(f"股价对齐完成，共匹配 {hist['stock_close'].notna().sum()}/{len(hist)} 行。")
    except Exception as e:
        print(f"[WARN] 股价拉取失败（不影响 CDS 保存）: {e}")
    return hist


def update_readme(hist: pd.DataFrame):
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    d_min = hist["date"].min() if not hist.empty else "-"
    d_max = hist["date"].max() if not hist.empty else "-"
    lines = [
        "# US Single-Name 5Y CDS & Credit-Equity Divergence Monitor",
        f"\nLast Updated (UTC): `{now_utc}` | History Coverage: `{d_min}` to `{d_max}`\n",
        "| Ticker | Last Trade Date | CDS Close (bp) | Chg vs Prev | 1Y Percentile | Stock Price ($) | 1M Stock Chg | Signal |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for ticker, *_ in WATCHLIST:
        sub = hist[hist["ticker"] == ticker].sort_values("date")
        if sub.empty:
            lines.append(f"| **{ticker}** | - | - | - | - | - | - | - |")
            continue
        last = sub.iloc[-1]
        pct_rank = int(round((sub["close_bp"] <= last["close_bp"]).mean() * 100))
        diff_str = f"{last['close_bp'] - sub.iloc[-2]['close_bp']:+.1f}bp" if len(sub) >= 2 else "-"

        px = last.get("stock_close", np.nan)
        if pd.notna(px):
            px_str = f"{px:.2f}"
            d_1m = (pd.to_datetime(last["date"]) - pd.Timedelta(days=30)).strftime("%Y-%m-%d")
            sub_1m = sub[(sub["date"] <= d_1m) & sub["stock_close"].notna()]
            if not sub_1m.empty:
                chg_1m = (px - sub_1m.iloc[-1]["stock_close"]) / sub_1m.iloc[-1]["stock_close"] * 100
                chg_str = f"{chg_1m:+.1f}%"
                if pct_rank >= 85 and chg_1m >= -5.0:
                    sig = "🔴 Divergence"
                elif pct_rank >= 85 and chg_1m < -5.0:
                    sig = "🟡 Co-Movement"
                else:
                    sig = "🟢 Normal"
            else:
                chg_str, sig = "-", "-"
        else:
            px_str, chg_str, sig = "-", "-", "Private" if ticker == "SPCX" else "-"

        lines.append(
            f"| **{ticker}** | {last['date']} | **{last['close_bp']}** | {diff_str} | {pct_rank}% | {px_str} | {chg_str} | {sig} |"
        )
    SUMMARY_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    force_rebuild = os.getenv("FORCE_REBUILD", "false").lower() == "true"

    if DATA_FILE.exists() and not force_rebuild:
        hist = pd.read_csv(DATA_FILE)
        existing_dates = set(hist["date"].astype(str))
    else:
        hist = pd.DataFrame(columns=["date", "ticker", "close_bp", "min_bp", "max_bp", "trades", "pd_5y_pct", "stock_close"])
        existing_dates = set()

    ref_map = {t: seed for t, _, _, seed in WATCHLIST}
    if not hist.empty:
        for t, g in hist.sort_values("date").groupby("ticker"):
            ref_map[t] = float(g.iloc[-1]["close_bp"])

    default_days = "365" if hist.empty else "3"
    lookback_days = int(os.getenv("LOOKBACK_DAYS", default_days))

    end_dt = date.today() - timedelta(days=1)
    start_dt = end_dt - timedelta(days=lookback_days)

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

    need_price_backfill = "stock_close" not in hist.columns or hist["stock_close"].isna().all()
    if new_rows or force_rebuild or need_price_backfill:
        if new_rows:
            hist = pd.concat([hist, pd.DataFrame(new_rows)], ignore_index=True)
        hist = hist.drop_duplicates(subset=["date", "ticker"], keep="last").sort_values(["date", "ticker"])
        hist = attach_stock_prices(hist)
        hist.to_csv(DATA_FILE, index=False)
        update_readme(hist)
        print(f"完成！已保存累计 {len(hist)} 条记录。")
    else:
        print("没有需要新增的数据。")


if __name__ == "__main__":
    main()
