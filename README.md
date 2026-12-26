# US Single-Name 5Y CDS & Credit-Equity Divergence Monitor

Last Updated (UTC): `2026-12-26 06:52` | History Coverage: `2025-12-11` to `2026-12-23` | 5Y RF Rate (`^FVX`): `4.86%`

> **Metric Note:** Percentiles and signals use smoothed **`med_bp`** (notional-weighted spread of uncapped institutional trades when available, else clean median). `close_bp` (last clean trade) is retained in `data/cds_history.csv` and shown for reference. Rolling 1Y percentile covers the trailing 365 calendar days and requires ≥20 observations before triggering alerts. `🔴 Divergence` requires `1Y Pct ≥ 85%`, `1M CDS Chg ≥ +15bp` or `≥ +10%`, and `1M Stock Chg ≥ -5.0%`.

## AI Data-Center CDS Basket
| Basket | Active | Last Date | EW Mean (bp) | Median (bp) | 1D Chg (Mean) | 1W Chg (Mean) | 1Y Pct (Mean) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **AI Data-Center CDS Basket** | 9/9 | 2026-12-23 | **255.3** | 127.0 | +8.7bp | -18.1bp | 92% |
| **Core AI Infra Subset** | 5/5 | 2026-12-23 | **395.3** | 167.5 | +13.8bp | -27.3bp | 92% |

## Single-Name Monitor
| Ticker | Last Trade Date | CDS Med (bp) | Close (bp) | Chg vs Prev | Chg 1M (CDS) | 1Y Percentile | Stock Price ($) | 1M Stock Chg | Signal |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **ORCL** | 2026-12-23 | **403.5** | 403.5 | +58.0bp | +63.5bp (+18.7%) | 100% | 117.82 | +3.6% | 🔴 Divergence |
| **CRWV** | 2026-12-23 | **1148.3** | 1148.3 | +11.0bp | +15.0bp (+1.3%) | 87% | 55.74 | +15.3% | 🔴 Divergence |
| **AAPL** | 2026-12-10 | **44.5** | 44.5 | +2.5bp | -1.0bp (-2.2%) | 94% | 341.43 | -2.0% | 🟢 Normal |
| **MSFT** | 2026-12-23 | **46.6** | 46.6 | +3.6bp | -2.4bp (-4.9%) | 61% | 460.21 | -6.6% | 🟢 Normal |
| **NVDA** | 2026-12-22 | **130.2** | 130.2 | +3.8bp | -26.6bp (-17.0%) | 82% | 134.93 | +7.7% | 🟢 Normal |
| **GOOGL** | 2026-12-22 | **82.3** | 82.3 | -1.8bp | -8.8bp (-9.7%) | 80% | 289.92 | +9.4% | 🟢 Normal |
| **AMZN** | 2026-12-22 | **82.1** | 82.9 | -1.4bp | -17.9bp (-17.9%) | 82% | 272.83 | +10.5% | 🟢 Normal |
| **META** | 2026-12-23 | **110.1** | 110.1 | +6.0bp | -4.4bp (-3.8%) | 84% | 730.22 | +22.3% | 🟢 Normal |
| **AVGO** | 2026-12-22 | **167.5** | 170.5 | +2.7bp | -22.2bp (-11.7%) | 71% | 388.94 | +28.0% | 🟢 Normal |
| **BRK.B** | 2026-05-19 | **17.9** | 17.9 | +3.4bp | +3.4bp (+23.4%) | Building (3/20) | 480.46 | -2.4% | ⏳ Insufficient |
| **AMD** | 2026-12-22 | **127.0** | 127.0 | -0.4bp | -16.8bp (-11.7%) | 81% | 475.64 | +12.1% | 🟢 Normal |
| **SPCX** | 2026-12-23 | **287.4** | 287.4 | -0.9bp | +2.4bp (+0.8%) | 91% | - | - | Private |
