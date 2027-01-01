# US Single-Name 5Y CDS & Credit-Equity Divergence Monitor

Last Updated (UTC): `2027-01-01 07:45` | History Coverage: `2025-12-11` to `2026-12-31` | 5Y RF Rate (`^FVX`): `5.03%`

> **Metric Note:** Percentiles and signals use smoothed **`med_bp`** (notional-weighted spread of uncapped institutional trades when available, else clean median). `close_bp` (last clean trade) is retained in `data/cds_history.csv` and shown for reference. Rolling 1Y percentile covers the trailing 365 calendar days and requires ≥20 observations before triggering alerts. `🔴 Divergence` requires `1Y Pct ≥ 85%`, `1M CDS Chg ≥ +15bp` or `≥ +10%`, and `1M Stock Chg ≥ -5.0%`.

## AI Data-Center CDS Basket
| Basket | Active | Last Date | EW Mean (bp) | Median (bp) | 1D Chg (Mean) | 1W Chg (Mean) | 1Y Pct (Mean) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **AI Data-Center CDS Basket** | 9/9 | 2026-12-31 | **253.0** | 129.4 | +1.0bp | -2.3bp | 90% |
| **Core AI Infra Subset** | 5/5 | 2026-12-31 | **390.4** | 170.9 | +1.2bp | -4.9bp | 90% |

## Single-Name Monitor
| Ticker | Last Trade Date | CDS Med (bp) | Close (bp) | Chg vs Prev | Chg 1M (CDS) | 1Y Percentile | Stock Price ($) | 1M Stock Chg | Signal |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **ORCL** | 2026-12-31 | **371.1** | 371.1 | +1.1bp | +11.7bp (+3.3%) | 95% | 111.04 | +1.7% | 🟢 Normal |
| **CRWV** | 2026-12-23 | **1148.3** | 1148.3 | +11.0bp | +15.0bp (+1.3%) | 87% | 55.74 | +15.3% | 🔴 Divergence |
| **AAPL** | 2026-12-10 | **44.5** | 44.5 | +2.5bp | -1.0bp (-2.2%) | 94% | 341.43 | -2.0% | 🟢 Normal |
| **MSFT** | 2026-12-23 | **46.6** | 46.6 | +3.6bp | -2.4bp (-4.9%) | 61% | 460.21 | -6.6% | 🟢 Normal |
| **NVDA** | 2026-12-31 | **132.4** | 133.4 | +1.6bp | +3.4bp (+2.6%) | 83% | 134.85 | -13.8% | 🟢 Normal |
| **GOOGL** | 2026-12-31 | **84.9** | 86.9 | +2.6bp | -11.1bp (-11.6%) | 81% | 281.25 | -6.2% | 🟢 Normal |
| **AMZN** | 2026-12-31 | **83.9** | 85.8 | -0.9bp | -7.1bp (-7.8%) | 83% | 270.02 | +2.9% | 🟢 Normal |
| **META** | 2026-12-31 | **109.2** | 112.1 | +1.1bp | -1.8bp (-1.6%) | 82% | 703.13 | +8.6% | 🟢 Normal |
| **AVGO** | 2026-12-31 | **170.9** | 173.8 | -0.9bp | -7.2bp (-4.0%) | 77% | 386.85 | +13.4% | 🟢 Normal |
| **BRK.B** | 2026-05-19 | **17.9** | 17.9 | +3.4bp | +3.4bp (+23.4%) | Building (3/20) | 480.46 | -2.4% | ⏳ Insufficient |
| **AMD** | 2026-12-31 | **129.4** | 132.4 | +4.0bp | -18.1bp (-12.3%) | 83% | 466.37 | +0.6% | 🟢 Normal |
| **SPCX** | 2026-12-30 | **298.2** | 296.2 | +7.0bp | +17.4bp (+6.2%) | 96% | - | - | Private |
