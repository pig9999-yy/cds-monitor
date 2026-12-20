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

# AI 数据中心 CDS 篮子成分（等权均值与中位数）
AI_BASKET_TICKERS = ["ORCL", "CRWV", "AVGO", "NVDA", "AMD", "META", "AMZN", "GOOGL", "MSFT"]
# Core AI Infra 子篮子（算力/云/基础设施核心标的）
CORE_AI_INFRA_TICKERS = ["ORCL", "CRWV", "AVGO", "NVDA", "AMD"]

# Yahoo Finance 代码映射（SPCX 未上市跳过，BRK.B 映射为 BRK-B）
YF_TICKER_MAP = {t: ("BRK-B" if t == "BRK.B" else t) for t, *_ in WATCHLIST if t != "SPCX"}
REV_YF_MAP = {v: k for k, v in YF_TICKER_MAP.items()}

BASE_URL = "https://pddata.dtcc.com/ppd/api/report/cumulative/sec/SEC_CUMULATIVE_CREDITS_{dt}.zip"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; CDSMonitor/1.0)"}
DATA_FILE = Path("data/cds_history.csv")
SUMMARY_FILE = Path("README.md")

# 默认/回退无风险利率与合理边界
DEFAULT_RISK_FREE_RATE = 0.044
RF_RATE_MIN = 0.005
RF_RATE_MAX = 0.15

# 增量重抓最近交易日数量（捕获 DTCC 当日延迟披露）
REFETCH_RECENT_WEEKDAYS = 3

# 信号与样本阈值
MIN_PCT_SAMPLES = 20
ROLLING_WINDOW_DAYS = 365
DIVERGENCE_PCT_THRESHOLD = 85
DIVERGENCE_1M_BP_MIN = 15.0
DIVERGENCE_1M_PCT_MIN = 10.0
STOCK_1M_HOLD_THRESHOLD = -5.0

HISTORY_COLUMNS = [
    "date",
    "ticker",
    "close_bp",
    "med_bp",
    "min_bp",
    "max_bp",
    "trades",
    "pd_5y_pct",
    "stock_close",
]

_CACHED_RF_RATE: float | None = None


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


def fetch_5y_treasury_rate(force_refresh: bool = False) -> float:
    """获取当前 5 年期美债收益率（Yahoo `^FVX` / 100），进程内缓存一次。"""
    global _CACHED_RF_RATE
    if _CACHED_RF_RATE is not None and not force_refresh:
        return _CACHED_RF_RATE

    rate = DEFAULT_RISK_FREE_RATE
    try:
        hist = yf.Ticker("^FVX").history(period="5d", auto_adjust=False)
        if hist is not None and not hist.empty and "Close" in hist.columns:
            vals = pd.to_numeric(hist["Close"], errors="coerce").dropna()
            if not vals.empty:
                candidate = float(vals.iloc[-1]) / 100.0
                if RF_RATE_MIN <= candidate <= RF_RATE_MAX:
                    rate = candidate
                else:
                    print(
                        f"[WARN] ^FVX 收益率越界 ({candidate:.4%})，"
                        f"回退至默认无风险利率 {DEFAULT_RISK_FREE_RATE:.4%}"
                    )
            else:
                print(
                    f"[WARN] ^FVX Close 数据为空，"
                    f"回退至默认无风险利率 {DEFAULT_RISK_FREE_RATE:.4%}"
                )
        else:
            print(
                f"[WARN] 未获取到 ^FVX 历史数据，"
                f"回退至默认无风险利率 {DEFAULT_RISK_FREE_RATE:.4%}"
            )
    except Exception as e:
        print(
            f"[WARN] 获取 5Y 美债收益率 (^FVX) 失败: {e}，"
            f"回退至默认无风险利率 {DEFAULT_RISK_FREE_RATE:.4%}"
        )

    _CACHED_RF_RATE = rate
    return rate


def cds_dirty_upfront(
    spread: float,
    coupon: float,
    trade_date: date,
    mat_date: date,
    r: float = DEFAULT_RISK_FREE_RATE,
    R: float = 0.40,
) -> float:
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


def solve_spread_bp(
    target_uf: float,
    coupon: float,
    trade_date: date,
    mat_date: date,
    r: float = DEFAULT_RISK_FREE_RATE,
) -> float | None:
    lo, hi = 1e-5, 0.90
    f_lo = cds_dirty_upfront(lo, coupon, trade_date, mat_date, r=r) - target_uf
    f_hi = cds_dirty_upfront(hi, coupon, trade_date, mat_date, r=r) - target_uf
    if f_lo * f_hi > 0:
        return None
    try:
        return (
            brentq(
                lambda s: cds_dirty_upfront(s, coupon, trade_date, mat_date, r=r) - target_uf,
                lo,
                hi,
            )
            * 10000.0
        )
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


def compute_robust_spread_bp(trades: list[tuple[str, float, bool, float]]) -> float:
    """
    计算稳健日度利差 `med_bp`：
    - 若存在未封顶机构成交 (not is_capped and notional >= 1_000_000)，优先采用名义本金加权均值；
    - 否则回退至全部清洗成交的中位数。
    """
    inst_uncapped = [(bp, notional) for _, bp, is_capped, notional in trades if (not is_capped) and notional >= 1_000_000]
    if inst_uncapped:
        total_notional = sum(n for _, n in inst_uncapped)
        if total_notional > 0:
            return round(sum(bp * n for bp, n in inst_uncapped) / total_notional, 1)
    return round(float(np.median([x[1] for x in trades])), 1)


def _get_primary_spread_series(df: pd.DataFrame) -> pd.Series:
    """
    返回主平滑利差序列：优先使用 `med_bp`，缺失时回退至 `close_bp`（兼容旧版 CSV）。
    """
    close_s = pd.to_numeric(df["close_bp"], errors="coerce") if "close_bp" in df.columns else pd.Series(np.nan, index=df.index)
    if "med_bp" in df.columns:
        med_s = pd.to_numeric(df["med_bp"], errors="coerce")
        return med_s.combine_first(close_s)
    return close_s


def get_recent_weekdays(end_dt: date, count: int = REFETCH_RECENT_WEEKDAYS) -> set[str]:
    """返回截至 end_dt（含）的最近 count 个工作日 YYYY-MM-DD 集合。"""
    recent = set()
    cur = end_dt
    while len(recent) < count:
        if cur.weekday() < 5:
            recent.add(cur.strftime("%Y-%m-%d"))
        cur -= timedelta(days=1)
    return recent


def build_fetch_dates(
    start_dt: date,
    end_dt: date,
    existing_dates: set[str],
    is_incremental: bool,
    refetch_recent: int = REFETCH_RECENT_WEEKDAYS,
) -> list[date]:
    """
    生成待抓取工作日列表：
    - 始终允许重抓截至 end_dt 的最近 refetch_recent 个工作日，避免错过 DTCC 延迟披露；
    - 其余日期跳过 existing_dates 中已存在的记录。
    """
    recent_set = get_recent_weekdays(end_dt, refetch_recent) if refetch_recent > 0 else set()
    all_days = []
    cur = end_dt
    while cur >= start_dt:
        if cur.weekday() < 5:
            d_str = cur.strftime("%Y-%m-%d")
            if d_str in recent_set or d_str not in existing_dates:
                all_days.append(cur)
        cur -= timedelta(days=1)
    if is_incremental:
        all_days.sort()
    return all_days


def fetch_and_parse_day(
    target_date: date,
    ref_map: dict[str, float],
    rf_rate: float | None = None,
) -> list[dict]:
    if rf_rate is None:
        rf_rate = fetch_5y_treasury_rate()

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

        direct_sps = pd.to_numeric(sub["Spread-Leg 1"], errors="coerce").dropna()
        if not direct_sps.empty:
            norm_sps = [v * 10000.0 if v < 1 else v for v in direct_sps]
            valid_sps = [v for v in norm_sps if 5.0 <= v <= 5000.0]
            if valid_sps:
                med_sp = float(np.median(valid_sps))
                if 0.3 * ref_bp <= med_sp <= 3.0 * ref_bp:
                    ref_bp = med_sp

        signs = (+1,) if sign_hint == "+" else ((-1,) if sign_hint == "-" else (+1, -1))
        trades: list[tuple[str, float, bool, float]] = []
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
                    row_signs = signs if abs(cpn - default_cpn) < 1e-4 else (+1, -1)
                    cands = [
                        v
                        for sgn in row_signs
                        if (v := solve_spread_bp(sgn * uf_pct, cpn, target_date, mat_date, r=rf_rate)) is not None
                    ]
                    if not cands:
                        continue
                    bp = min(cands, key=lambda x: abs(x - ref_bp))
                    if is_capped and abs(bp - ref_bp) > max(ref_bp * 0.45, 40.0):
                        continue
                    trades.append((str(row["Execution Timestamp"]), bp, is_capped, notional))
                except Exception:
                    continue

        if not trades:
            continue

        inst_uncapped = [x[1] for x in trades if (not x[2]) and x[3] >= 1_000_000]
        if inst_uncapped:
            u_med = float(np.median(inst_uncapped))
            filtered_cap = [
                x
                for x in trades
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
        med_bp = compute_robust_spread_bp(trades)
        pd_5y = round((1 - np.exp(-5 * (med_bp / 10000.0) / 0.6)) * 100, 1)

        # 使用平滑利差 med_bp 安全更新参考锚点 ref_map
        if 0.5 * ref_bp <= med_bp <= 2.0 * ref_bp:
            if sign_hint == "+" and med_bp > default_cpn * 10000.0:
                ref_map[ticker] = med_bp
            elif sign_hint == "-" and med_bp < default_cpn * 10000.0:
                ref_map[ticker] = med_bp
            elif sign_hint == "auto":
                ref_map[ticker] = med_bp

        results.append({
            "date": date_str,
            "ticker": ticker,
            "close_bp": close_bp,
            "med_bp": med_bp,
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
    if hist.empty:
        return hist
    min_dt = pd.to_datetime(hist["date"]).min().date() - timedelta(days=7)
    max_dt = pd.to_datetime(hist["date"]).max().date() + timedelta(days=2)
    full_idx = pd.date_range(min_dt, max_dt, freq="D")
    yf_list = list(YF_TICKER_MAP.values())
    series_map: dict[str, pd.Series] = {}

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
                        break
            except Exception as e:
                print(f"[WARN] 补拉 {sym} 失败 ({attempt}/3): {e}")
            time.sleep(1.0 * attempt)

    if not series_map:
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

    # 修复索引错位：将旧值作为左表列参与 merge，再执行 combine_first
    left = hist.copy()
    if "stock_close" in left.columns:
        left["old_stock_close"] = left["stock_close"]
        left = left.drop(columns=["stock_close"])
    else:
        left["old_stock_close"] = np.nan

    merged = left.merge(melted, on=["date", "ticker"], how="left")
    merged["stock_close"] = merged["stock_close_new"].combine_first(merged["old_stock_close"])
    merged = merged.drop(columns=["stock_close_new", "old_stock_close"])
    return merged


def _compute_basket_stats(df: pd.DataFrame, tickers: list[str], label: str) -> dict:
    """
    计算指定成分股篮子的等权均值与中位数统计（使用平滑利差 `med_bp`）。
    基于逐日 forward-fill 后的截面矩阵，确保成分股最新有效成交不被单日缺测扭曲。
    """
    sub = df[df["ticker"].isin(tickers)].copy()
    if sub.empty:
        return {
            "label": label,
            "active": 0,
            "total": len(tickers),
            "last_date": "-",
            "mean_bp": np.nan,
            "median_bp": np.nan,
            "chg_1d_mean": np.nan,
            "chg_1w_mean": np.nan,
            "pct_rank": None,
            "sample_count": 0,
        }

    sub["spread_bp"] = _get_primary_spread_series(sub)
    sub = sub.dropna(subset=["spread_bp"]).sort_values(["date", "ticker"])
    if sub.empty:
        return {
            "label": label,
            "active": 0,
            "total": len(tickers),
            "last_date": "-",
            "mean_bp": np.nan,
            "median_bp": np.nan,
            "chg_1d_mean": np.nan,
            "chg_1w_mean": np.nan,
            "pct_rank": None,
            "sample_count": 0,
        }

    pivot = sub.pivot_table(index="date", columns="ticker", values="spread_bp", aggfunc="last").sort_index()
    pivot_ffill = pivot.ffill()

    daily_mean = pivot_ffill.mean(axis=1, skipna=True)
    daily_median = pivot_ffill.median(axis=1, skipna=True)
    last_date = pivot_ffill.index[-1]
    active = int(pivot_ffill.iloc[-1].notna().sum())

    mean_bp = float(daily_mean.iloc[-1])
    median_bp = float(daily_median.iloc[-1])
    chg_1d = float(mean_bp - daily_mean.iloc[-2]) if len(daily_mean) >= 2 else np.nan

    d_1w = (pd.to_datetime(last_date) - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
    prior_1w = daily_mean[daily_mean.index <= d_1w]
    chg_1w = float(mean_bp - prior_1w.iloc[-1]) if not prior_1w.empty else np.nan

    win_start = (pd.to_datetime(last_date) - pd.Timedelta(days=ROLLING_WINDOW_DAYS)).strftime("%Y-%m-%d")
    win = daily_mean[(daily_mean.index >= win_start) & (daily_mean.index <= last_date)].dropna()
    sample_count = len(win)
    pct_rank = int(round((win <= mean_bp).mean() * 100)) if sample_count >= MIN_PCT_SAMPLES else None

    return {
        "label": label,
        "active": active,
        "total": len(tickers),
        "last_date": last_date,
        "mean_bp": mean_bp,
        "median_bp": median_bp,
        "chg_1d_mean": chg_1d,
        "chg_1w_mean": chg_1w,
        "pct_rank": pct_rank,
        "sample_count": sample_count,
    }


def _evaluate_ticker_row(ticker: str, sub: pd.DataFrame) -> dict:
    """计算单标的 README 展示指标与收紧后的 Divergence 信号。"""
    sub = sub.copy().sort_values("date")
    sub["spread_bp"] = _get_primary_spread_series(sub)
    sub = sub.dropna(subset=["spread_bp"])
    if sub.empty:
        return {
            "ticker": ticker,
            "last_date": "-",
            "spread_str": "-",
            "close_str": "-",
            "diff_str": "-",
            "chg_1m_cds_str": "-",
            "pct_str": "-",
            "px_str": "-",
            "chg_1m_stk_str": "-",
            "sig": "-",
        }

    last = sub.iloc[-1]
    last_date = str(last["date"])
    last_spread = float(last["spread_bp"])
    last_close = float(last["close_bp"]) if pd.notna(last.get("close_bp", np.nan)) else last_spread

    # 严格按截至 last_date 的滚动 365 天窗口计算分位
    win_start = (pd.to_datetime(last_date) - pd.Timedelta(days=ROLLING_WINDOW_DAYS)).strftime("%Y-%m-%d")
    win = sub[(sub["date"] >= win_start) & (sub["date"] <= last_date)]["spread_bp"]
    n_win = len(win)
    has_enough_samples = n_win >= MIN_PCT_SAMPLES
    if has_enough_samples:
        pct_rank = int(round((win <= last_spread).mean() * 100))
        pct_str = f"{pct_rank}%"
    else:
        pct_rank = None
        pct_str = f"Building ({n_win}/{MIN_PCT_SAMPLES})"

    diff_str = f"{last_spread - float(sub.iloc[-2]['spread_bp']):+.1f}bp" if len(sub) >= 2 else "-"

    # 约 30 天前 CDS 变化（bp 与百分比）
    d_1m = (pd.to_datetime(last_date) - pd.Timedelta(days=30)).strftime("%Y-%m-%d")
    sub_1m_cds = sub[sub["date"] <= d_1m]
    if not sub_1m_cds.empty:
        base_cds = float(sub_1m_cds.iloc[-1]["spread_bp"])
        chg_1m_bp = last_spread - base_cds
        chg_1m_pct = (chg_1m_bp / base_cds * 100.0) if base_cds > 0 else np.nan
        if pd.notna(chg_1m_pct):
            chg_1m_cds_str = f"{chg_1m_bp:+.1f}bp ({chg_1m_pct:+.1f}%)"
        else:
            chg_1m_cds_str = f"{chg_1m_bp:+.1f}bp"
    else:
        chg_1m_bp = np.nan
        chg_1m_pct = np.nan
        chg_1m_cds_str = "-"

    has_meaningful_widening = (
        (pd.notna(chg_1m_bp) and chg_1m_bp >= DIVERGENCE_1M_BP_MIN)
        or (pd.notna(chg_1m_pct) and chg_1m_pct >= DIVERGENCE_1M_PCT_MIN)
    )

    px = last.get("stock_close", np.nan)
    if pd.notna(px):
        px_f = float(px)
        px_str = f"{px_f:.2f}"
        sub_1m_stk = sub[(sub["date"] <= d_1m) & sub["stock_close"].notna()]
        if not sub_1m_stk.empty:
            base_px = float(sub_1m_stk.iloc[-1]["stock_close"])
            chg_1m_stk = (px_f - base_px) / base_px * 100.0
            chg_1m_stk_str = f"{chg_1m_stk:+.1f}%"

            if not has_enough_samples:
                sig = "⏳ Insufficient"
            elif pct_rank is not None and pct_rank >= DIVERGENCE_PCT_THRESHOLD and chg_1m_stk >= STOCK_1M_HOLD_THRESHOLD:
                sig = "🔴 Divergence" if has_meaningful_widening else "🟢 Normal"
            elif pct_rank is not None and pct_rank >= DIVERGENCE_PCT_THRESHOLD and chg_1m_stk < STOCK_1M_HOLD_THRESHOLD:
                sig = "🟡 Co-Movement"
            else:
                sig = "🟢 Normal"
        else:
            chg_1m_stk_str = "-"
            sig = "⏳ Insufficient" if not has_enough_samples else "-"
    else:
        px_str = "-"
        chg_1m_stk_str = "-"
        if ticker == "SPCX":
            sig = "Private"
        elif not has_enough_samples:
            sig = "⏳ Insufficient"
        else:
            sig = "-"

    return {
        "ticker": ticker,
        "last_date": last_date,
        "spread_str": f"{last_spread:.1f}",
        "close_str": f"{last_close:.1f}",
        "diff_str": diff_str,
        "chg_1m_cds_str": chg_1m_cds_str,
        "pct_str": pct_str,
        "px_str": px_str,
        "chg_1m_stk_str": chg_1m_stk_str,
        "sig": sig,
    }


def _fmt_bp_diff(val: float) -> str:
    return f"{val:+.1f}bp" if pd.notna(val) else "-"


def update_readme(hist: pd.DataFrame, rf_rate: float | None = None):
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    d_min = hist["date"].min() if not hist.empty else "-"
    d_max = hist["date"].max() if not hist.empty else "-"
    rf_note = f"{rf_rate * 100:.2f}%" if rf_rate is not None else f"{DEFAULT_RISK_FREE_RATE * 100:.2f}% (default)"

    ai_basket = _compute_basket_stats(hist, AI_BASKET_TICKERS, "AI Data-Center CDS Basket")
    core_basket = _compute_basket_stats(hist, CORE_AI_INFRA_TICKERS, "Core AI Infra Subset")

    lines = [
        "# US Single-Name 5Y CDS & Credit-Equity Divergence Monitor",
        (
            f"\nLast Updated (UTC): `{now_utc}` | History Coverage: `{d_min}` to `{d_max}` | "
            f"5Y RF Rate (`^FVX`): `{rf_note}`"
        ),
        (
            "\n> **Metric Note:** Percentiles and signals use smoothed **`med_bp`** "
            "(notional-weighted spread of uncapped institutional trades when available, else clean median). "
            "`close_bp` (last clean trade) is retained in `data/cds_history.csv` and shown for reference. "
            f"Rolling 1Y percentile covers the trailing {ROLLING_WINDOW_DAYS} calendar days and requires "
            f"≥{MIN_PCT_SAMPLES} observations before triggering alerts. "
            f"`🔴 Divergence` requires `1Y Pct ≥ {DIVERGENCE_PCT_THRESHOLD}%`, "
            f"`1M CDS Chg ≥ +{DIVERGENCE_1M_BP_MIN:.0f}bp` or `≥ +{DIVERGENCE_1M_PCT_MIN:.0f}%`, "
            f"and `1M Stock Chg ≥ {STOCK_1M_HOLD_THRESHOLD:.1f}%`."
        ),
        "\n## AI Data-Center CDS Basket",
        "| Basket | Active | Last Date | EW Mean (bp) | Median (bp) | 1D Chg (Mean) | 1W Chg (Mean) | 1Y Pct (Mean) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for b in (ai_basket, core_basket):
        if b["active"] == 0:
            lines.append(f"| **{b['label']}** | 0/{b['total']} | - | - | - | - | - | - |")
            continue
        pct_disp = f"{b['pct_rank']}%" if b["pct_rank"] is not None else f"Building ({b['sample_count']}/{MIN_PCT_SAMPLES})"
        lines.append(
            f"| **{b['label']}** | {b['active']}/{b['total']} | {b['last_date']} | "
            f"**{b['mean_bp']:.1f}** | {b['median_bp']:.1f} | "
            f"{_fmt_bp_diff(b['chg_1d_mean'])} | {_fmt_bp_diff(b['chg_1w_mean'])} | {pct_disp} |"
        )

    lines.extend([
        "\n## Single-Name Monitor",
        (
            "| Ticker | Last Trade Date | CDS Med (bp) | Close (bp) | Chg vs Prev | "
            "Chg 1M (CDS) | 1Y Percentile | Stock Price ($) | 1M Stock Chg | Signal |"
        ),
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])

    for ticker, *_ in WATCHLIST:
        sub = hist[hist["ticker"] == ticker]
        if sub.empty:
            lines.append(f"| **{ticker}** | - | - | - | - | - | - | - | - | - |")
            continue
        row = _evaluate_ticker_row(ticker, sub)
        lines.append(
            f"| **{row['ticker']}** | {row['last_date']} | **{row['spread_str']}** | {row['close_str']} | "
            f"{row['diff_str']} | {row['chg_1m_cds_str']} | {row['pct_str']} | "
            f"{row['px_str']} | {row['chg_1m_stk_str']} | {row['sig']} |"
        )

    SUMMARY_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    force_rebuild = os.getenv("FORCE_REBUILD", "false").lower() == "true"
    if DATA_FILE.exists() and not force_rebuild:
        hist = pd.read_csv(DATA_FILE)
        if "med_bp" not in hist.columns:
            hist["med_bp"] = np.nan
        existing_dates = set(hist["date"].astype(str))
    else:
        hist = pd.DataFrame(columns=HISTORY_COLUMNS)
        existing_dates = set()

    rf_rate = fetch_5y_treasury_rate()

    ref_map = {t: seed for t, _, _, seed, _ in WATCHLIST}
    is_incremental = not hist.empty
    if is_incremental:
        hist_with_primary = hist.copy()
        hist_with_primary["_primary_bp"] = _get_primary_spread_series(hist_with_primary)
        for t, g in hist_with_primary.sort_values("date").groupby("ticker"):
            valid_primary = g["_primary_bp"].dropna()
            if not valid_primary.empty:
                ref_map[t] = float(valid_primary.iloc[-1])

    default_days = "365" if hist.empty else "3"
    lookback_days = int(os.getenv("LOOKBACK_DAYS", default_days))
    end_dt = date.today() - timedelta(days=1)
    start_dt = end_dt - timedelta(days=lookback_days)
    all_days = build_fetch_dates(
        start_dt=start_dt,
        end_dt=end_dt,
        existing_dates=existing_dates,
        is_incremental=is_incremental,
        refetch_recent=REFETCH_RECENT_WEEKDAYS,
    )

    new_rows = []
    for idx, d in enumerate(all_days, 1):
        d_str = d.strftime("%Y-%m-%d")
        try:
            day_rows = fetch_and_parse_day(d, ref_map, rf_rate=rf_rate)
            if day_rows:
                new_rows.extend(day_rows)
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
        # 确保列顺序稳定且兼容旧表
        ordered_cols = [c for c in HISTORY_COLUMNS if c in hist.columns] + [
            c for c in hist.columns if c not in HISTORY_COLUMNS
        ]
        hist = hist[ordered_cols]
        hist.to_csv(DATA_FILE, index=False)
        update_readme(hist, rf_rate=rf_rate)


if __name__ == "__main__":
    main()
