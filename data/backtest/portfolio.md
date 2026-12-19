# Portfolio simulation (2026-12-18)

60 current index members, 2017-12-20 to 2026-12-18. Costs 0.25% per side. 60 stocks have earnings dates.

**Survivorship bias flatters every stock-picking row.** The scan's 0-10 score is not simulated. The stress threshold was picked after looking at all years, so the 2023+ check of it is not clean.

## 1. Account results, idle money in T-bills (63-session hold)
| strategy | CAGR | vol | Sharpe | max drawdown | beta | alpha/yr | t | invested | trades | win rate | trade mean / median | vs SPY same days |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Both triggers (closest to today's scan) | +4.7% | 4.6% | 0.47 | -5.7% | 0.16 | +0.3% | 0.3 | 16% | 231 | 57% | +5.2% / +3.6% | +0.6% |
| Main residual-z trigger, all | +3.7% | 4.5% | 0.26 | -5.4% | 0.18 | -0.9% | -1.0 | 21% | 277 | 56% | +3.3% / +2.8% | -0.6% |
| Main residual-z trigger, no earnings | +3.5% | 3.3% | 0.28 | -3.2% | 0.09 | -0.2% | -0.2 | 12% | 158 | 56% | +4.4% / +3.0% | -0.1% |
| Deep drawdown, always | +4.5% | 3.4% | 0.57 | -5.4% | 0.11 | +0.6% | 0.7 | 7% | 118 | 64% | +10.1% / +7.8% | +2.7% |
| Deep drawdown, stress >= 6 | +3.6% | 1.7% | 0.60 | -3.1% | 0.02 | +0.7% | 1.5 | 1% | 21 | 100% | +35.5% / +29.6% | +10.5% |
| Deep drawdown, stress < 6 | +4.4% | 3.2% | 0.56 | -5.0% | 0.12 | +0.5% | 0.5 | 7% | 112 | 62% | +10.3% / +6.7% | +4.4% |
| Deep drawdown, VIX >= 20 | +4.8% | 3.2% | 0.67 | -5.4% | 0.11 | +0.9% | 1.1 | 6% | 99 | 68% | +12.4% / +9.7% | +4.4% |
| SPY (buy and hold) | +13.5% | 19.1% | 0.63 | -33.7% | 1.00 | -0.0% | nan |  |  |  |  |  |
| RSP (equal-weight S&P 500 ETF) | +10.7% | 19.2% | 0.49 | -39.0% | 1.00 | -2.3% | -1.0 |  |  |  |  |  |
| MDY (S&P 400 ETF) | +8.6% | 22.2% | 0.37 | -42.2% | 1.08 | -4.7% | -1.7 |  |  |  |  |  |
| All today's members, equal weight (shows the bias) | +16.0% | 19.4% | 0.73 | -35.8% | 0.97 | +2.6% | 1.2 |  |  |  |  |  |

## 2. Same, idle money in SPY (is it better than just holding SPY?)
| strategy | CAGR | vol | Sharpe | max drawdown | beta | alpha/yr | t | invested | trades | win rate | trade mean / median | vs SPY same days |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Both triggers (closest to today's scan) | +13.2% | 19.6% | 0.60 | -34.4% | 1.00 | -0.2% | -0.3 | 16% | 231 | 57% | +5.2% / +3.6% | +0.6% | gap to SPY -1.5% to +0.8% a year (90%)
| Main residual-z trigger, all | +12.0% | 19.0% | 0.56 | -33.5% | 0.98 | -1.1% | -1.2 | 21% | 277 | 56% | +3.3% / +2.8% | -0.6% | gap to SPY -2.4% to -0.3% a year (90%)
| Main residual-z trigger, no earnings | +12.8% | 19.2% | 0.59 | -33.9% | 0.98 | -0.4% | -0.7 | 12% | 158 | 56% | +4.4% / +3.0% | -0.1% | gap to SPY -1.6% to +0.4% a year (90%)
| Deep drawdown, always | +13.7% | 19.6% | 0.63 | -34.3% | 1.03 | -0.1% | -0.1 | 6% | 118 | 64% | +10.1% / +7.8% | +2.7% | gap to SPY -0.8% to +1.0% a year (90%)
| Deep drawdown, stress >= 6 | +13.7% | 19.3% | 0.63 | -34.0% | 1.01 | +0.1% | 0.3 | 1% | 21 | 100% | +35.5% / +29.6% | +10.5% | gap to SPY -0.0% to +0.5% a year (90%)
| Deep drawdown, stress < 6 | +13.9% | 19.6% | 0.63 | -34.1% | 1.04 | +0.0% | 0.1 | 6% | 112 | 62% | +10.3% / +6.7% | +4.4% | gap to SPY -0.7% to +1.2% a year (90%)
| Deep drawdown, VIX >= 20 | +14.3% | 19.6% | 0.65 | -34.3% | 1.03 | +0.4% | 0.8 | 5% | 99 | 68% | +12.4% / +9.7% | +4.4% | gap to SPY -0.4% to +1.4% a year (90%)

## 3. Before and after 2023-01-01 (fresh account in each period, T-bills)
| strategy | CAGR | vol | Sharpe | max drawdown | beta | alpha/yr | t | invested | trades | win rate | trade mean / median | vs SPY same days |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Both triggers (closest to today's scan): before | +2.5% | 4.9% | 0.32 | -5.7% | 0.17 | -0.1% | -0.1 | 14% | 127 | 60% | +4.5% / +4.8% | -0.4% |
| Both triggers (closest to today's scan): after | +6.6% | 4.1% | 0.50 | -3.5% | 0.11 | +0.4% | 0.3 | 18% | 107 | 52% | +4.4% / +0.9% | +0.6% |
| Main residual-z trigger, no earnings: before | +2.3% | 3.6% | 0.36 | -3.2% | 0.09 | +0.4% | 0.4 | 10% | 84 | 64% | +6.7% / +5.3% | +1.0% |
| Main residual-z trigger, no earnings: after | +4.8% | 2.9% | 0.11 | -2.8% | 0.09 | -1.0% | -0.8 | 14% | 75 | 47% | +1.5% / -1.0% | -1.3% |
| Deep drawdown, always: before | +2.4% | 3.6% | 0.38 | -5.4% | 0.13 | +0.2% | 0.1 | 6% | 68 | 62% | +9.3% / +7.6% | +1.4% |
| Deep drawdown, always: after | +6.4% | 2.9% | 0.65 | -3.1% | 0.06 | +1.0% | 0.8 | 7% | 51 | 65% | +8.4% / +5.9% | +2.3% |
| Deep drawdown, stress >= 6: before | +2.5% | 2.2% | 0.64 | -3.1% | 0.03 | +1.1% | 1.3 | 1% | 17 | 100% | +37.0% / +29.6% | +11.5% |
| Deep drawdown, stress >= 6: after | +5.1% | 0.8% | 0.74 | -0.6% | 0.00 | +0.5% | 1.6 | 1% | 4 | 100% | +29.2% / +27.9% | +5.8% |
| SPY: before | +9.2% | 21.5% | 0.47 | -33.7% | 1.00 | +0.0% | nan |  |  |  |  |  |
| SPY: after | +19.3% | 15.5% | 0.93 | -18.8% | 1.00 | +0.0% | nan |  |  |  |  |  |

## 4. Placebo: random stocks, same days, same rules (200 runs)
| strategy | real CAGR | random CAGR median (5-95%) | share of random runs beaten | real trade mean | random trade mean |
|---|---|---|---|---|---|
| Both triggers (closest to today's scan) | +4.7% | +6.8% (+5.1% to +8.8%) | 2% | +5.2% | +4.0% |
| Main residual-z trigger, no earnings | +3.5% | +5.3% (+4.1% to +6.8%) | 1% | +4.4% | +4.4% |
| Deep drawdown, always | +4.5% | +6.2% (+4.7% to +8.0%) | 2% | +10.1% | +4.9% |
| Deep drawdown, stress >= 6 | +3.6% | +3.8% (+3.6% to +4.1%) | 14% | +35.5% | +27.8% |

## 5. Sensitivity (T-bills)
| strategy | CAGR | vol | Sharpe | max drawdown | beta | alpha/yr | t | invested | trades | win rate | trade mean / median | vs SPY same days |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Deep drawdown, always: hold 23 sessions (just past the lock) | +3.7% | 2.0% | 0.57 | -2.4% | 0.06 | +0.5% | 0.9 | 3% | 124 | 66% | +5.2% / +4.8% | +1.3% |
| Deep drawdown, always: hold 126 sessions | +4.9% | 4.1% | 0.57 | -5.6% | 0.16 | +0.6% | 0.5 | 10% | 96 | 61% | +15.4% / +13.6% | +4.2% |
| Deep drawdown, always: costs 0.50% per side | +4.3% | 3.4% | 0.52 | -5.7% | 0.11 | +0.4% | 0.5 | 7% | 118 | 64% | +9.6% / +7.3% | +2.1% |
| Deep drawdown, always: 4 names / 30% per sector | +4.8% | 3.7% | 0.60 | -5.6% | 0.12 | +0.9% | 0.9 | 7% | 128 | 66% | +11.3% / +7.9% | +2.9% |
| Deep drawdown, always: double size (1% risk, 10% cap), 30% sector | +6.3% | 6.6% | 0.57 | -10.8% | 0.22 | +1.2% | 0.7 | 13% | 118 | 64% | +10.1% / +7.8% | +2.7% |
| Deep drawdown, always: 3% of trades end at -60% | +4.0% | 3.5% | 0.41 | -5.4% | 0.11 | +0.1% | 0.1 | 7% | 118 | 64% | +8.7% / +7.6% | +1.3% |
| Deep drawdown, always: 6% of trades end at -60% | +3.4% | 3.6% | 0.24 | -6.6% | 0.12 | -0.5% | -0.5 | 7% | 118 | 61% | +6.5% / +6.7% | -0.9% |
| Deep drawdown, stress >= 6: hold 23 sessions (just past the lock) | +3.3% | 1.1% | 0.61 | -1.7% | 0.01 | +0.5% | 1.6 | 0% | 21 | 100% | +20.6% / +15.9% | +4.6% |
| Deep drawdown, stress >= 6: hold 126 sessions | +3.6% | 2.0% | 0.48 | -3.1% | 0.03 | +0.6% | 1.1 | 2% | 21 | 86% | +36.9% / +31.8% | +3.5% |
| Deep drawdown, stress >= 6: costs 0.50% per side | +3.6% | 1.7% | 0.59 | -3.1% | 0.03 | +0.7% | 1.4 | 1% | 21 | 100% | +34.8% / +29.0% | +9.8% |
| Deep drawdown, stress >= 6: 4 names / 30% per sector | +3.9% | 2.1% | 0.65 | -3.5% | 0.03 | +1.0% | 1.8 | 1% | 26 | 100% | +37.9% / +33.2% | +12.1% |
| Deep drawdown, stress >= 6: double size (1% risk, 10% cap), 30% sector | +4.6% | 3.4% | 0.61 | -5.7% | 0.05 | +1.4% | 1.5 | 2% | 21 | 100% | +35.5% / +29.6% | +10.5% |
| Deep drawdown, stress >= 6: 3% of trades end at -60% | +3.5% | 1.8% | 0.52 | -3.2% | 0.02 | +0.6% | 1.3 | 1% | 21 | 95% | +30.8% / +28.9% | +5.8% |
| Deep drawdown, stress >= 6: 6% of trades end at -60% | +3.4% | 1.8% | 0.45 | -3.1% | 0.02 | +0.5% | 1.0 | 1% | 21 | 95% | +32.0% / +29.6% | +6.9% |

## 6. Calendar years
| year | Both triggers (closest to today's scan) | Deep drawdown, always | Deep drawdown, stress >= 6 | SPY |
|---|---|---|---|---|
| 2017 | +0.0% | +0.0% | +0.0% | -0.1% |
| 2018 | -2.4% | +0.5% | +1.7% | -4.6% |
| 2019 | +10.1% | +7.2% | +2.0% | +31.2% |
| 2020 | +6.3% | +6.1% | +6.8% | +18.3% |
| 2021 | +2.0% | -0.1% | -0.1% | +28.7% |
| 2022 | -2.6% | -1.2% | +2.2% | -18.2% |
| 2023 | +13.9% | +10.6% | +4.9% | +26.2% |
| 2024 | +5.4% | +5.4% | +5.2% | +24.9% |
| 2025 | +6.3% | +6.1% | +6.4% | +17.7% |
| 2026 | +4.5% | +6.3% | +3.6% | +7.9% |

## 7. Stress gauge
Days at 6 or more: 1%. Latest: 0 (VIX 17.4).

| year | average gauge | highest | share of days >= 6 |
|---|---|---|---|
| 2017 | 0.0 | 0 | 0% |
| 2018 | 0.2 | 4 | 0% |
| 2019 | 0.2 | 2 | 0% |
| 2020 | 0.8 | 17 | 5% |
| 2021 | 0.0 | 0 | 0% |
| 2022 | 0.7 | 6 | 0% |
| 2023 | 0.1 | 2 | 0% |
| 2024 | 0.1 | 1 | 0% |
| 2025 | 0.4 | 8 | 1% |
| 2026 | 0.5 | 4 | 0% |
