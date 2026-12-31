# US Single-Name 5Y CDS & Credit-Equity Divergence Monitor

Last Updated (UTC): `2026-12-31 07:32` | History Coverage: `2025-12-11` to `2026-12-30` | 5Y RF Rate (`^FVX`): `4.87%`

> **Metric Note:** Percentiles and signals use smoothed **`med_bp`** (notional-weighted spread of uncapped institutional trades when available, else clean median). `close_bp` (last clean trade) is retained in `data/cds_history.csv` and shown for reference. Rolling 1Y percentile covers the trailing 365 calendar days and requires ≥20 observations before triggering alerts. `🔴 Divergence` requires `1Y Pct ≥ 85%`, `1M CDS Chg ≥ +15bp` or `≥ +10%`, and `1M Stock Chg ≥ -5.0%`.

## AI Data-Center CDS Basket
| Basket | Active | Last Date | EW Mean (bp) | Median (bp) | 1D Chg (Mean) | 1W Chg (Mean) | 1Y Pct (Mean) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **AI Data-Center CDS Basket** | 9/9 | 2026-12-30 | **252.0** | 126.7 | -3.0bp | -3.3bp | 89% |
| **Core AI Infra Subset** | 5/5 | 2026-12-30 | **389.2** | 171.5 | -6.2bp | -6.1bp | 90% |

## Single-Name Monitor
| Ticker | Last Trade Date | CDS Med (bp) | Close (bp) | Chg vs Prev | Chg 1M (CDS) | 1Y Percentile | Stock Price ($) | 1M Stock Chg | Signal |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **ORCL** | 2026-12-30 | **368.8** | 368.8 | -34.7bp | +10.2bp (+2.8%) | 95% | 113.42 | +2.7% | 🟢 Normal |
| **CRWV** | 2026-12-23 | **1148.3** | 1148.3 | +11.0bp | +15.0bp (+1.3%) | 87% | 55.74 | +15.3% | 🔴 Divergence |
| **AAPL** | 2026-12-10 | **44.5** | 44.5 | +2.5bp | -1.0bp (-2.2%) | 94% | 341.43 | -2.0% | 🟢 Normal |
| **MSFT** | 2026-12-23 | **46.6** | 46.6 | +3.6bp | -2.4bp (-4.9%) | 61% | 460.21 | -6.6% | 🟢 Normal |
| **NVDA** | 2026-12-30 | **130.7** | 130.2 | +1.5bp | -4.3bp (-3.2%) | 83% | 136.67 | -10.3% | 🟢 Normal |
| **GOOGL** | 2026-12-22 | **82.3** | 82.3 | -1.8bp | -8.8bp (-9.7%) | 80% | 289.92 | +9.4% | 🟢 Normal |
| **AMZN** | 2026-12-30 | **84.9** | 84.9 | +2.8bp | -5.1bp (-5.7%) | 83% | 271.84 | +5.1% | 🟢 Normal |
| **META** | 2026-12-30 | **108.1** | 108.1 | +1.1bp | -5.9bp (-5.2%) | 82% | 705.19 | +11.4% | 🟢 Normal |
| **AVGO** | 2026-12-30 | **171.5** | 171.5 | +4.0bp | -12.4bp (-6.7%) | 77% | 393.69 | +21.6% | 🟢 Normal |
| **BRK.B** | 2026-05-19 | **17.9** | 17.9 | +3.4bp | +3.4bp (+23.4%) | Building (3/20) | 480.46 | -2.4% | ⏳ Insufficient |
| **AMD** | 2026-12-30 | **126.7** | 126.7 | -1.8bp | -36.4bp (-22.3%) | 80% | 473.05 | +16.5% | 🟢 Normal |
| **SPCX** | 2026-12-30 | **297.4** | 295.3 | +7.0bp | +16.6bp (+5.9%) | 96% | - | - | Private |
