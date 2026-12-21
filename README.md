# US Single-Name 5Y CDS & Credit-Equity Divergence Monitor

Last Updated (UTC): `2026-12-21 15:13` | History Coverage: `2025-12-11` to `2026-12-18` | 5Y RF Rate (`^FVX`): `4.85%`

> **Metric Note:** Percentiles and signals use smoothed **`med_bp`** (notional-weighted spread of uncapped institutional trades when available, else clean median). `close_bp` (last clean trade) is retained in `data/cds_history.csv` and shown for reference. Rolling 1Y percentile covers the trailing 365 calendar days and requires ≥20 observations before triggering alerts. `🔴 Divergence` requires `1Y Pct ≥ 85%`, `1M CDS Chg ≥ +15bp` or `≥ +10%`, and `1M Stock Chg ≥ -5.0%`.

## AI Data-Center CDS Basket
| Basket | Active | Last Date | EW Mean (bp) | Median (bp) | 1D Chg (Mean) | 1W Chg (Mean) | 1Y Pct (Mean) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **AI Data-Center CDS Basket** | 9/9 | 2026-12-18 | **253.5** | 126.0 | -4.6bp | -13.0bp | 91% |
| **Core AI Infra Subset** | 5/5 | 2026-12-18 | **390.6** | 162.3 | -9.7bp | -20.5bp | 91% |

## Single-Name Monitor
| Ticker | Last Trade Date | CDS Med (bp) | Close (bp) | Chg vs Prev | Chg 1M (CDS) | 1Y Percentile | Stock Price ($) | 1M Stock Chg | Signal |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **ORCL** | 2026-12-18 | **359.7** | 354.1 | -6.2bp | +40.7bp (+12.8%) | 94% | 120.46 | +5.8% | 🔴 Divergence |
| **CRWV** | 2026-12-18 | **1174.5** | 1168.9 | -16.5bp | +10.1bp (+0.9%) | 91% | 55.51 | +16.1% | 🟢 Normal |
| **AAPL** | 2026-12-10 | **44.5** | 44.5 | +2.5bp | -1.0bp (-2.2%) | 94% | 341.43 | -2.0% | 🟢 Normal |
| **MSFT** | 2026-12-17 | **43.4** | 43.4 | -0.9bp | -5.8bp (-11.8%) | 44% | 439.20 | -13.1% | 🟢 Normal |
| **NVDA** | 2026-12-18 | **130.3** | 130.3 | -3.0bp | +11.4bp (+9.6%) | 83% | 141.22 | -6.3% | 🟢 Normal |
| **GOOGL** | 2026-12-18 | **85.9** | 83.9 | +21.3bp | -3.6bp (-4.0%) | 83% | 282.49 | +0.1% | 🟢 Normal |
| **AMZN** | 2026-12-18 | **88.9** | 88.9 | +24.3bp | -8.1bp (-8.4%) | 84% | 264.38 | -1.3% | 🟢 Normal |
| **META** | 2026-12-18 | **110.1** | 110.1 | -38.1bp | +0.1bp (+0.1%) | 84% | 712.46 | +15.2% | 🟢 Normal |
| **AVGO** | 2026-12-18 | **162.3** | 161.5 | -0.7bp | -17.4bp (-9.7%) | 69% | 391.05 | +10.5% | 🟢 Normal |
| **BRK.B** | 2026-05-19 | **17.9** | 17.9 | +3.4bp | +3.4bp (+23.4%) | Building (3/20) | 480.46 | -2.4% | ⏳ Insufficient |
| **AMD** | 2026-12-18 | **126.0** | 126.0 | -22.2bp | -5.1bp (-3.9%) | 82% | 512.84 | +1.9% | 🟢 Normal |
| **SPCX** | 2026-12-18 | **287.6** | 286.6 | +139.4bp | +23.3bp (+8.8%) | 92% | - | - | Private |
