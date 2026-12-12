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

# 监控标的：(代码, 名称/ISIN/RED/UPI 匹配正则, 默认固定票息, 当前参考利差bp, 符号先验)
# 符号先验: "+" = 利差显著高于票息(买方付前端); "-" = 利差显著低于票息(卖方付前端); "auto" = 在票息中轴附近波动
WATCHLIST = [
    ("ORCL",  r"ORACLE|6EC42L|US68389XBN49",                        0.01, 394.0,  "+"),
    ("CRWV",  r"COREWEAVE|US21873SAC26|QZ9FPF3STZ7Q|QZ88G512R79S",  0.05, 1264.0, "+"),
    ("AAPL",  r"APPLE",                                             0.01, 42.0,   "-"),
    ("MSFT",  r"MICROSOFT|5EDDA9|US594918BC73",                     0.01, 48.0,   "-"),
    ("NVDA",  r"NVIDIA|6D76CM|US67066GAN43",                        0.01, 137.0,  "auto"),
    ("GOOGL", r"ALPHABET|GOOGLE|0C27GT",                            0.01, 92.5,   "auto"),
    ("AMZN",  r"AMAZON|0C5448|US023135BY17",                        0.01, 91.5,   "auto"),
    ("META",  r"META PLATFORMS|UZEAAG",                             0.01, 117.0,  "auto"),
    ("AVGO",  r"BROADCOM|1C248K|US11135FCL31",                      0.01, 180.6,  "+"),
    ("BRK.B", r"BERKSHIRE",                                         0.01, 18.0,   "-"),
    ("AMD",   r"ADVANCED MICRO|US007903BD80",                       0.01, 144.0,  "auto"),
    ("SPCX",  r"SPACE EXPLORATION|SPACEX|8CA76V|US84615QAC78",      0.01, 280.0,  "+"),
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


def normalize_coupon(raw_cpn, default_cpn: float) -> float:
    if pd.isna(raw_cpn):
        return default_cpn
    cpn = float(raw_cpn)
    if cpn >= 10.0:
        cpn /= 10000.0
    elif cpn > 0.5:
        cpn /= 100.0
    return cpn if 0.001 <= cpn <= 0.15 else default_cpn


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

    text = (
        df["Underlying Asset Name"].fillna("") + " | "
        + df["UPI Underlier Name"].fillna("") + " | "
        + df["Underlier ID-Leg 1"].fillna("") + " | "
        + df["Unique Product Identifier"].fillna("")
    ).str.upper()
    is_sn_cds = df["UPI FISN"].fillna("").str.contains("CDS Corp SN", case=False)

    results = []
    for ticker, kw, default_cpn, seed_bp, sign_hint in WATCHLIST:
        sub = df[
            is_sn_cds
            & text.str.contains(kw, regex=True)
            & (df["Action type"] == "NEWT")
            & (df["Event type"] == "TRAD")
            & (df["Expiration Date"] == mat_str)
            & (df["Execution Timestamp"].astype(str).str.startswith(date_str))
        ]
        if sub.empty:
            continue

        ref_bp = ref_map.get(ticker, seed_bp)

        # 用合理区间内的直接报利差校准当日参考点，屏蔽错报脏值
        direct_sps = pd.to_numeric(sub["Spread-Leg 1"], errors="coerce").dropna()
        if not direct_sps.empty:
            norm_sps = [v * 10000.0 if v < 1 else v for v in direct_sps]
            valid_sps = [v for v in norm_sps if 5.0 <= v <= 5000.0]
            if valid_sps:
                med_sp = float(np.median(valid_sps))
                if 0.3 * ref_bp <= med_sp <= 3.0 * ref_bp:
                    ref_bp = med_sp

        signs = (+1,) if sign_hint == "+" else ((-1,) if sign_hint == "-" else (+1, -1))
        # 每条记录: (timestamp, spread_bp, is_capped, notional)
        trades = []
        for _, row in sub.iterrows():
            sp = pd.to_numeric(row["Spread-Leg 1"], errors="coerce")
            notional_raw = row.get("Notional amount-Leg 1")
            notional_str = str(notional_raw).strip() if pd.notna(notional_raw) else ""
            is_capped = notional_str.endswith("+")
            try:
                notional = float(notional_str.replace(",", "").rstrip("+")) if notional_str else 0.0
            except ValueError:
                notional = 0.0

            if pd.notna(sp):
                bp = float(sp) * 10000.0 if float(sp) < 1 else float(sp)
                if 5.0 <= bp <= 5000.0 and 0.3 * ref_bp <= bp <= 3.0 * ref_bp:
                    trades.append((str(row["Execution Timestamp"]), bp, False, notional))
            elif pd.notna(row["Other payment amount"]) and notional > 0:
                pay_type = row.get("Other payment type")
                if pd.notna(pay_type) and str(pay_type).strip().upper() != "UFRO":
                    continue
                try:
                    uf_pct = abs(float(row["Other payment amount"]) / notional)
                    cpn = normalize_coupon(row["Fixed rate-Leg 1"], default_cpn)

                    # 若实盘票息与预期不符，放开双符号求解以免漏解
                    row_signs = signs if abs(cpn - default_cpn) < 1e-4 else (+1, -1)
                    cands = [
                        v for sgn in row_signs
                        if (v := solve_spread_bp(sgn * uf_pct, cpn, target_date, mat_date)) is not None
                    ]
                    if not cands:
                        continue

                    bp = min(cands, key=lambda x: abs(x - ref_bp))
                    # 封顶大单(5,000,000+)实际名义本金可能远大于 500 万，导致 uf_pct 虚高畸变
                    if is_capped and abs(bp - ref_bp) > max(ref_bp * 0.45, 40.0):
                        continue
                    trades.append((str(row["Execution Timestamp"]), bp, is_capped, notional))
                except Exception:
                    continue

        if not trades:
            continue

        # 当日若有 >=$100 万未封顶机构单，用其中位数校验并剔除畸变的封顶单
        inst_uncapped = [x[1] for x in trades if (not x[2]) and x[3] >= 1_000_000]
        if inst_uncapped:
            u_med = float(np.median(inst_uncapped))
            filtered_cap = [
                x for x in trades
                if (not x[2]) or abs(x[1] - u_med) / max(u_med, 1.0) <= 0.20
            ]
            if filtered_cap:
                trades = filtered_cap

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

        # 防污染更新 ref_map：限制单日跳变幅度并遵守 sign_hint 边界
        if 0.5 * ref_bp <= close_bp <= 2.0 * ref_bp:
            if sign_hint == "+" and close_bp > default_cpn * 10000.0:
                ref_map[ticker] = close_bp
            elif sign_hint == "-" and close_bp < default_cpn * 10000.0:
                ref_map[ticker] = close_bp
            elif sign_hint == "auto":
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


def _normalize_close_series(s: pd.Series) -> pd.Series:
    s = pd.to_numeric(s, errors="coerce").dropna()
    if s.empty:
        return s
    idx = pd.to_datetime(s.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    s.index = idx.normalize()
    return s[~s.index.duplicated(keep="last")]


def attach_stock_prices(hist: pd.DataFrame) -> pd.DataFrame:
    """拉取历史区间内所有上市标的的每日收盘价，对批量接口漏抓的标的自动单只重试补拉"""
    if hist.empty:
        return hist

    min_dt = pd.to_datetime(hist["date"]).min().date() - timedelta(days=7)
    max_dt = pd.to_datetime(hist["date"]).max().date() + timedelta(days=2)
    full_idx = pd.date_range(min_dt, max_dt, freq="D")
    yf_list = list(YF_TICKER_MAP.values())
    series_map: dict[str, pd.Series] = {}

    # 1. 优先批量拉取
    try:
        raw = yf.download(
            yf_list,
            start=min_dt.isoformat(),
            end=max_dt.isoformat(),
            auto_adjust=True,
            progress=False,
            threads=True,
        )
        if not raw.empty:
            if isinstance(raw.columns, pd.MultiIndex):
                close_raw = raw["Close"]
            else:
                close_raw = raw[["Close"]].rename(columns={"Close": yf_list[0]})
            for sym in yf_list:
                if sym in close_raw.columns:
                    s = _normalize_close_series(close_raw[sym])
                    if not s.empty:
                        series_map[sym] = s
    except Exception as e:
        print(f"[WARN] 批量股价拉取异常，将转入单只重试: {e}")

    # 2. 对批量缺失或全 NaN 的标的（例如偶发超时的 MSFT）逐只重试补拉
    missing_syms = [sym for sym in yf_list if sym not in series_map]
    for sym in missing_syms:
        for attempt in range(1, 4):
            try:
                sub = yf.Ticker(sym).history(
                    start=min_dt.isoformat(),
                    end=max_dt.isoformat(),
                    auto_adjust=True,
                )
                if not sub.empty and "Close" in sub.columns:
                    s = _normalize_close_series(sub["Close"])
                    if not s.empty:
                        series_map[sym] = s
                        print(f"[INFO] 补拉股价成功: {sym} (第 {attempt} 次尝试)")
                        break
            except Exception as e:
                print(f"[WARN] 补拉 {sym} 失败 ({attempt}/3): {e}")
            time.sleep(1.0 * attempt)

    if not series_map:
        print("[WARN] 本次未能拉取到任何股价，保留原数据。")
        return hist

    close_df = pd.DataFrame(series_map).reindex(full_idx).ffill()
    close_df.index = close_df.index.strftime("%Y-%m-%d")

    melted = (
        close_df.reset_index()
        .rename(columns={"index": "date"})
        .melt(id_vars="date", var_name="yf_ticker", value_name="stock_close_new")
    )
    melted["ticker"] = melted["yf_ticker"].map(REV_YF_MAP)
    melted["stock_close_new"] = melted["stock_close_new"].round(2)
    melted = melted.dropna(subset=["ticker", "stock_close_new"])[["date", "ticker", "stock_close_new"]]

    old_col = hist["stock_close"] if "stock_close" in hist.columns else pd.Series(np.nan, index=hist.index)
    merged = hist.drop(columns=["stock_close"], errors="ignore").merge(melted, on=["date", "ticker"], how="left")
    # 优先使用新拉取的价格，若单只仍短暂失败则回退保留历史已有价格
    merged["stock_close"] = merged["stock_close_new"].combine_first(old_col)
    merged = merged.drop(columns=["stock_close_new"])

    still_missing = [REV_YF_MAP[s] for s in yf_list if s not in series_map]
    if still_missing:
        print(f"[WARN] 以下标的本次仍未取到股价: {', '.join(still_missing)}")
    print(f"股价对齐完成，共匹配 {merged['stock_close'].notna().sum()}/{len(merged)} 行。")
    return merged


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

    ref_map = {t: seed for t, _, _, seed, _ in WATCHLIST}
    is_incremental = not hist.empty
    if is_incremental:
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

    # 全量重建从最新 seed_bp 倒序回溯；日常增量从已有最新历史正序推进
    if is_incremental:
        all_days.sort()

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

    listed_tickers = set(YF_TICKER_MAP.keys())
    has_missing_price = (
        "stock_close" not in hist.columns
        or hist.loc[hist["ticker"].isin(listed_tickers), "stock_close"].isna().any()
    )
    if new_rows or force_rebuild or has_missing_price:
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
