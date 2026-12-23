# US Single-Name 5Y CDS & Credit-Equity Divergence Monitor

Last Updated (UTC): `2026-12-23 06:44` | History Coverage: `2025-12-11` to `2026-12-22` | 5Y RF Rate (`^FVX`): `4.85%`

> **Metric Note:** Percentiles and signals use smoothed **`med_bp`** (notional-weighted spread of uncapped institutional trades when available, else clean median). `close_bp` (last clean trade) is retained in `data/cds_history.csv` and shown for reference. Rolling 1Y percentile covers the trailing 365 calendar days and requires ≥20 observations before triggering alerts. `🔴 Divergence` requires `1Y Pct ≥ 85%`, `1M CDS Chg ≥ +15bp` or `≥ +10%`, and `1M Stock Chg ≥ -5.0%`.

## AI Data-Center CDS Basket
| Basket | Active | Last Date | EW Mean (bp) | Median (bp) | 1D Chg (Mean) | 1W Chg (Mean) | 1Y Pct (Mean) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **AI Data-Center CDS Basket** | 9/9 | 2026-12-22 | **246.5** | 127.0 | -2.7bp | -27.6bp | 87% |
| **Core AI Infra Subset** | 5/5 | 2026-12-22 | **381.4** | 167.5 | -4.2bp | -44.7bp | 89% |

## Single-Name Monitor
| Ticker | Last Trade Date | CDS Med (bp) | Close (bp) | Chg vs Prev | Chg 1M (CDS) | 1Y Percentile | Stock Price ($) | 1M Stock Chg | Signal |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **ORCL** | 2026-12-21 | **345.4** | 343.9 | -14.3bp | +11.2bp (+3.4%) | 93% | 120.98 | +19.6% | 🟢 Normal |
| **CRWV** | 2026-12-22 | **1137.1** | 1137.1 | -27.1bp | -141.1bp (-11.0%) | 86% | 54.86 | +38.9% | 🟢 Normal |
| **AAPL** | 2026-12-10 | **44.5** | 44.5 | +2.5bp | -1.0bp (-2.2%) | 94% | 341.43 | -2.0% | 🟢 Normal |
| **MSFT** | 2026-12-21 | **43.0** | 40.5 | -0.4bp | -8.1bp (-15.9%) | 41% | 458.76 | -5.3% | 🟢 Normal |
| **NVDA** | 2026-12-22 | **130.2** | 130.2 | +3.8bp | -26.6bp (-17.0%) | 82% | 141.44 | +12.9% | 🟢 Normal |
| **GOOGL** | 2026-12-22 | **82.3** | 82.3 | -1.8bp | -8.8bp (-9.7%) | 80% | 290.16 | +9.5% | 🟢 Normal |
| **AMZN** | 2026-12-22 | **82.1** | 82.9 | -1.4bp | -17.9bp (-17.9%) | 82% | 269.62 | +9.2% | 🟢 Normal |
| **META** | 2026-12-21 | **104.1** | 102.2 | +2.7bp | -15.9bp (-13.3%) | 78% | 722.49 | +28.9% | 🟢 Normal |
| **AVGO** | 2026-12-22 | **167.5** | 170.5 | +2.8bp | -22.2bp (-11.7%) | 71% | 399.79 | +31.6% | 🟢 Normal |
| **BRK.B** | 2026-05-19 | **17.9** | 17.9 | +3.4bp | +3.4bp (+23.4%) | Building (3/20) | 480.46 | -2.4% | ⏳ Insufficient |
| **AMD** | 2026-12-22 | **127.0** | 127.0 | -0.4bp | -16.8bp (-11.7%) | 81% | 504.94 | +19.0% | 🟢 Normal |
| **SPCX** | 2026-12-22 | **288.3** | 287.3 | +0.7bp | -5.1bp (-1.7%) | 93% | - | - | Private |
