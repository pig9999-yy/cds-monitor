# US Single-Name 5Y CDS & Credit-Equity Divergence Monitor

Last Updated (UTC): `2026-12-22 07:09` | History Coverage: `2025-12-11` to `2026-12-21` | 5Y RF Rate (`^FVX`): `4.85%`

> **Metric Note:** Percentiles and signals use smoothed **`med_bp`** (notional-weighted spread of uncapped institutional trades when available, else clean median). `close_bp` (last clean trade) is retained in `data/cds_history.csv` and shown for reference. Rolling 1Y percentile covers the trailing 365 calendar days and requires ≥20 observations before triggering alerts. `🔴 Divergence` requires `1Y Pct ≥ 85%`, `1M CDS Chg ≥ +15bp` or `≥ +10%`, and `1M Stock Chg ≥ -5.0%`.

## AI Data-Center CDS Basket
| Basket | Active | Last Date | EW Mean (bp) | Median (bp) | 1D Chg (Mean) | 1W Chg (Mean) | 1Y Pct (Mean) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **AI Data-Center CDS Basket** | 9/9 | 2026-12-21 | **249.2** | 126.4 | -4.3bp | -23.3bp | 89% |
| **Core AI Infra Subset** | 5/5 | 2026-12-21 | **385.6** | 164.7 | -4.9bp | -38.0bp | 90% |

## Single-Name Monitor
| Ticker | Last Trade Date | CDS Med (bp) | Close (bp) | Chg vs Prev | Chg 1M (CDS) | 1Y Percentile | Stock Price ($) | 1M Stock Chg | Signal |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **ORCL** | 2026-12-21 | **345.4** | 343.9 | -14.3bp | +11.2bp (+3.4%) | 93% | 120.98 | +19.6% | 🟢 Normal |
| **CRWV** | 2026-12-21 | **1164.2** | 1164.2 | -10.3bp | -114.0bp (-8.9%) | 89% | 54.86 | +38.9% | 🟢 Normal |
| **AAPL** | 2026-12-10 | **44.5** | 44.5 | +2.5bp | -1.0bp (-2.2%) | 94% | 341.43 | -2.0% | 🟢 Normal |
| **MSFT** | 2026-12-21 | **43.0** | 40.5 | -0.4bp | -8.1bp (-15.9%) | 41% | 458.76 | -5.3% | 🟢 Normal |
| **NVDA** | 2026-12-21 | **126.4** | 128.2 | -3.9bp | -30.4bp (-19.4%) | 79% | 141.44 | +12.9% | 🟢 Normal |
| **GOOGL** | 2026-12-21 | **84.1** | 82.9 | -1.8bp | -7.0bp (-7.7%) | 81% | 290.16 | +9.5% | 🟢 Normal |
| **AMZN** | 2026-12-21 | **83.5** | 81.0 | -5.4bp | -16.5bp (-16.5%) | 83% | 269.62 | +9.2% | 🟢 Normal |
| **META** | 2026-12-21 | **104.1** | 102.2 | -6.0bp | -15.9bp (-13.3%) | 77% | 722.49 | +28.9% | 🟢 Normal |
| **AVGO** | 2026-12-21 | **164.7** | 165.5 | +2.4bp | -25.0bp (-13.2%) | 70% | 399.79 | +31.6% | 🟢 Normal |
| **BRK.B** | 2026-05-19 | **17.9** | 17.9 | +3.4bp | +3.4bp (+23.4%) | Building (3/20) | 480.46 | -2.4% | ⏳ Insufficient |
| **AMD** | 2026-12-21 | **127.4** | 127.4 | +1.4bp | -16.4bp (-11.4%) | 82% | 504.94 | +19.0% | 🟢 Normal |
| **SPCX** | 2026-12-18 | **287.6** | 286.6 | +139.4bp | +23.3bp (+8.8%) | 92% | - | - | Private |
