# Portfolio simulation (2026-12-18)

924 current index members, 2017-12-20 to 2026-12-18. Costs 0.25% per side. 924 stocks have earnings dates.

**Survivorship bias flatters every stock-picking row.** The scan's 0-10 score is not simulated. The stress threshold was picked after looking at all years, so the 2023+ check of it is not clean.

## 1. Account results, idle money in T-bills (63-session hold)
| strategy | CAGR | vol | Sharpe | max drawdown | beta | alpha/yr | t | invested | trades | win rate | trade mean / median | vs SPY same days |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Both triggers (closest to today's scan) | +10.3% | 12.8% | 0.63 | -19.7% | 0.60 | +1.1% | 0.4 | 54% | 799 | 55% | +5.7% / +2.7% | +2.4% |
| Main residual-z trigger, all | +7.8% | 11.5% | 0.49 | -22.2% | 0.55 | -0.7% | -0.3 | 59% | 790 | 56% | +4.4% / +2.3% | +1.2% |
| Main residual-z trigger, no earnings | +6.2% | 10.8% | 0.38 | -21.5% | 0.49 | -1.6% | -0.8 | 51% | 691 | 53% | +4.1% / +1.5% | +1.1% |
| Deep drawdown, always | +8.6% | 11.3% | 0.56 | -15.6% | 0.50 | +0.5% | 0.2 | 34% | 588 | 56% | +7.4% / +3.4% | +3.8% |
| Deep drawdown, stress >= 6 | +8.0% | 10.1% | 0.56 | -13.6% | 0.42 | +0.8% | 0.4 | 24% | 447 | 54% | +7.9% / +3.3% | +3.8% |
| Deep drawdown, stress < 6 | +6.9% | 9.5% | 0.48 | -12.4% | 0.39 | +0.0% | 0.0 | 28% | 496 | 55% | +7.1% / +3.2% | +3.3% |
| Deep drawdown, VIX >= 20 | +8.1% | 10.0% | 0.57 | -13.1% | 0.40 | +1.1% | 0.5 | 22% | 433 | 58% | +8.2% / +5.2% | +3.5% |
| SPY (buy and hold) | +13.5% | 19.1% | 0.63 | -33.7% | 1.00 | +0.0% | nan |  |  |  |  |  |
| RSP (equal-weight S&P 500 ETF) | +10.7% | 19.2% | 0.49 | -39.0% | 1.00 | -2.3% | -1.0 |  |  |  |  |  |
| MDY (S&P 400 ETF) | +8.6% | 22.2% | 0.37 | -42.2% | 1.08 | -4.7% | -1.7 |  |  |  |  |  |
| All today's members, equal weight (shows the bias) | +15.5% | 21.0% | 0.67 | -40.6% | 1.08 | +1.3% | 0.6 |  |  |  |  |  |

## 2. Same, idle money in SPY (is it better than just holding SPY?)
| strategy | CAGR | vol | Sharpe | max drawdown | beta | alpha/yr | t | invested | trades | win rate | trade mean / median | vs SPY same days |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Both triggers (closest to today's scan) | +15.6% | 20.9% | 0.68 | -35.1% | 1.09 | +1.3% | 0.5 | 53% | 799 | 55% | +5.7% / +2.7% | +2.4% | gap to SPY -2.1% to +5.3% a year (90%)
| Main residual-z trigger, all | +13.1% | 19.2% | 0.61 | -36.2% | 1.00 | -0.1% | -0.1 | 58% | 790 | 56% | +4.4% / +2.3% | +1.2% | gap to SPY -3.6% to +2.4% a year (90%)
| Main residual-z trigger, no earnings | +12.9% | 19.2% | 0.60 | -35.5% | 1.00 | -0.4% | -0.2 | 51% | 691 | 53% | +4.1% / +1.5% | +1.1% | gap to SPY -3.8% to +2.1% a year (90%)
| Deep drawdown, always | +15.1% | 21.9% | 0.64 | -37.9% | 1.17 | +0.2% | 0.1 | 33% | 588 | 56% | +7.4% / +3.4% | +3.8% | gap to SPY -2.0% to +4.8% a year (90%)
| Deep drawdown, stress >= 6 | +15.4% | 21.6% | 0.66 | -37.1% | 1.13 | +0.7% | 0.4 | 24% | 447 | 54% | +7.9% / +3.3% | +3.8% | gap to SPY -1.2% to +4.4% a year (90%)
| Deep drawdown, stress < 6 | +14.1% | 21.3% | 0.61 | -35.2% | 1.14 | -0.5% | -0.3 | 28% | 496 | 55% | +7.1% / +3.2% | +3.3% | gap to SPY -2.5% to +3.6% a year (90%)
| Deep drawdown, VIX >= 20 | +14.8% | 21.6% | 0.63 | -37.1% | 1.13 | +0.2% | 0.1 | 22% | 433 | 58% | +8.2% / +5.2% | +3.5% | gap to SPY -0.9% to +3.7% a year (90%)

## 3. Before and after 2023-01-01 (fresh account in each period, T-bills)
| strategy | CAGR | vol | Sharpe | max drawdown | beta | alpha/yr | t | invested | trades | win rate | trade mean / median | vs SPY same days |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Both triggers (closest to today's scan): before | +6.5% | 13.6% | 0.45 | -19.7% | 0.61 | +0.3% | 0.1 | 50% | 443 | 53% | +4.3% / +2.4% | +1.8% |
| Both triggers (closest to today's scan): after | +14.0% | 11.6% | 0.81 | -13.9% | 0.56 | +1.5% | 0.3 | 59% | 363 | 55% | +7.1% / +2.2% | +3.0% |
| Main residual-z trigger, no earnings: before | +5.3% | 11.7% | 0.41 | -21.5% | 0.51 | -0.1% | -0.1 | 48% | 379 | 55% | +4.9% / +2.6% | +2.7% |
| Main residual-z trigger, no earnings: after | +6.3% | 9.5% | 0.23 | -11.5% | 0.40 | -3.6% | -1.0 | 55% | 316 | 49% | +2.5% / -0.4% | -1.2% |
| Deep drawdown, always: before | +2.6% | 11.6% | 0.19 | -15.6% | 0.49 | -2.6% | -1.1 | 28% | 306 | 52% | +3.5% / +1.3% | +1.1% |
| Deep drawdown, always: after | +16.0% | 10.8% | 1.02 | -10.0% | 0.53 | +3.6% | 0.8 | 40% | 291 | 59% | +10.0% / +4.5% | +5.4% |
| Deep drawdown, stress >= 6: before | +2.3% | 10.7% | 0.16 | -13.6% | 0.41 | -2.3% | -1.0 | 20% | 235 | 48% | +3.8% / -1.4% | +1.1% |
| Deep drawdown, stress >= 6: after | +13.3% | 8.9% | 0.95 | -7.8% | 0.35 | +3.5% | 1.0 | 29% | 212 | 59% | +9.8% / +5.4% | +4.5% |
| Both triggers (closest to today's scan), idle in SPY: before | +11.5% | 23.4% | 0.54 | -35.1% | 1.12 | +1.4% | 0.5 | 50% | 443 | 53% | +4.3% / +2.4% | +1.8% |
| Both triggers (closest to today's scan), idle in SPY: after | +20.0% | 17.0% | 0.90 | -23.0% | 0.97 | +1.2% | 0.3 | 58% | 363 | 55% | +7.1% / +2.2% | +3.0% |
| Deep drawdown, always, idle in SPY: before | +8.1% | 24.6% | 0.40 | -37.9% | 1.19 | -2.0% | -1.0 | 28% | 306 | 52% | +3.5% / +1.3% | +1.1% |
| Deep drawdown, always, idle in SPY: after | +24.6% | 17.8% | 1.08 | -18.0% | 1.12 | +3.3% | 0.7 | 40% | 291 | 59% | +10.0% / +4.5% | +5.4% |
| Deep drawdown, stress >= 6, idle in SPY: before | +8.7% | 24.4% | 0.42 | -37.1% | 1.15 | -1.2% | -0.7 | 19% | 235 | 48% | +3.8% / -1.4% | +1.1% |
| Deep drawdown, stress >= 6, idle in SPY: after | +22.4% | 17.0% | 1.01 | -18.6% | 1.04 | +2.3% | 0.7 | 29% | 212 | 59% | +9.8% / +5.4% | +4.5% |
| SPY: before | +9.2% | 21.5% | 0.47 | -33.7% | 1.00 | +0.0% | nan |  |  |  |  |  |
| SPY: after | +19.3% | 15.5% | 0.93 | -18.8% | 1.00 | -0.0% | nan |  |  |  |  |  |

## 4. Placebo: other stocks, same days, same rules (200 runs each)
| strategy | comparison | real CAGR | placebo CAGR median (5-95%) | share of placebo runs beaten | real trade mean | placebo trade mean |
|---|---|---|---|---|---|---|
| Both triggers (closest to today's scan) | any random stock | +10.3% | +8.0% (+5.2% to +10.7%) | 90% | +5.7% | +3.3% |
| Both triggers (closest to today's scan) | random stock, similar volatility | +10.3% | +10.2% (+7.3% to +12.6%) | 52% | +5.7% | +5.2% |
| Main residual-z trigger, no earnings | any random stock | +6.2% | +7.2% (+4.4% to +9.5%) | 25% | +4.1% | +3.3% |
| Main residual-z trigger, no earnings | random stock, similar volatility | +6.2% | +9.1% (+6.5% to +11.7%) | 4% | +4.1% | +4.9% |
| Deep drawdown, always | any random stock | +8.6% | +6.6% (+4.2% to +9.1%) | 91% | +7.4% | +3.1% |
| Deep drawdown, always | random stock, similar volatility | +8.6% | +8.8% (+6.2% to +11.2%) | 45% | +7.4% | +5.0% |
| Deep drawdown, stress >= 6 | any random stock | +8.0% | +6.3% (+4.5% to +8.3%) | 92% | +7.9% | +3.9% |
| Deep drawdown, stress >= 6 | random stock, similar volatility | +8.0% | +8.3% (+6.4% to +10.0%) | 40% | +7.9% | +6.1% |

## 5. Sensitivity (T-bills)
| strategy | CAGR | vol | Sharpe | max drawdown | beta | alpha/yr | t | invested | trades | win rate | trade mean / median | vs SPY same days |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Deep drawdown, always: hold 23 sessions (just past the lock) | +6.9% | 9.4% | 0.49 | -14.8% | 0.40 | -0.1% | -0.1 | 23% | 1004 | 56% | +2.7% / +2.4% | +0.9% |
| Deep drawdown, always: hold 126 sessions | +8.3% | 11.8% | 0.52 | -18.2% | 0.56 | -0.3% | -0.1 | 39% | 389 | 48% | +11.2% / -1.1% | +5.1% |
| Deep drawdown, always: costs 0.50% per side | +7.8% | 11.3% | 0.49 | -15.8% | 0.50 | -0.3% | -0.1 | 34% | 588 | 55% | +6.9% / +2.9% | +3.3% |
| Deep drawdown, always: 4 names / 30% per sector | +10.4% | 18.3% | 0.49 | -21.3% | 0.83 | -0.6% | -0.2 | 53% | 954 | 56% | +6.3% / +3.5% | +2.4% |
| Deep drawdown, always: double size (1% risk, 10% cap), 30% sector | +12.9% | 22.1% | 0.54 | -29.8% | 1.00 | +0.4% | 0.1 | 65% | 584 | 56% | +7.2% / +3.4% | +3.7% |
| Deep drawdown, always: 3% of trades end at -60% | +5.8% | 11.5% | 0.33 | -17.2% | 0.51 | -2.1% | -0.8 | 34% | 588 | 54% | +5.7% / +2.6% | +2.1% |
| Deep drawdown, always: 6% of trades end at -60% | +2.5% | 11.8% | 0.05 | -27.6% | 0.50 | -5.2% | -2.0 | 34% | 588 | 53% | +3.7% / +1.6% | +0.1% |
| Deep drawdown, stress >= 6: hold 23 sessions (just past the lock) | +5.9% | 8.4% | 0.42 | -12.4% | 0.28 | +0.2% | 0.1 | 15% | 687 | 58% | +3.1% / +3.2% | +1.5% |
| Deep drawdown, stress >= 6: hold 126 sessions | +8.5% | 11.3% | 0.56 | -15.0% | 0.47 | +0.8% | 0.3 | 31% | 319 | 51% | +13.4% / +0.5% | +6.2% |
| Deep drawdown, stress >= 6: costs 0.50% per side | +7.4% | 10.2% | 0.51 | -14.3% | 0.42 | +0.3% | 0.1 | 24% | 447 | 53% | +7.4% / +2.8% | +3.3% |
| Deep drawdown, stress >= 6: 4 names / 30% per sector | +14.1% | 16.9% | 0.72 | -21.2% | 0.75 | +3.4% | 0.9 | 41% | 749 | 58% | +8.8% / +4.9% | +4.7% |
| Deep drawdown, stress >= 6: double size (1% risk, 10% cap), 30% sector | +12.5% | 20.2% | 0.56 | -28.7% | 0.83 | +1.5% | 0.3 | 48% | 445 | 54% | +8.0% / +3.5% | +3.9% |
| Deep drawdown, stress >= 6: 3% of trades end at -60% | +5.9% | 10.3% | 0.36 | -20.4% | 0.42 | -1.2% | -0.5 | 24% | 447 | 53% | +6.2% / +2.5% | +2.1% |
| Deep drawdown, stress >= 6: 6% of trades end at -60% | +3.7% | 10.5% | 0.16 | -17.8% | 0.42 | -3.3% | -1.5 | 25% | 447 | 51% | +3.6% / +0.4% | -0.5% |

## 6. Calendar years
| year | Both triggers (closest to today's scan) | Deep drawdown, always | Deep drawdown, stress >= 6 | SPY |
|---|---|---|---|---|
| 2017 | +0.0% | +0.0% | +0.0% | -0.1% |
| 2018 | +0.1% | -6.0% | -4.4% | -4.6% |
| 2019 | +14.5% | +9.8% | +5.6% | +31.2% |
| 2020 | +13.2% | +15.6% | +12.6% | +18.3% |
| 2021 | +7.8% | +1.5% | +1.8% | +28.7% |
| 2022 | -1.9% | -6.0% | -3.3% | -18.2% |
| 2023 | +29.2% | +41.4% | +37.5% | +26.2% |
| 2024 | +10.3% | +7.6% | +8.8% | +24.9% |
| 2025 | +10.3% | +16.6% | +18.5% | +17.7% |
| 2026 | +11.4% | +3.6% | +0.8% | +7.9% |

## 7. Stress gauge
Days at 6 or more: 26%. Latest: 10 (VIX 17.4).

| year | average gauge | highest | share of days >= 6 |
|---|---|---|---|
| 2017 | 3.0 | 5 | 0% |
| 2018 | 4.2 | 47 | 18% |
| 2019 | 3.0 | 15 | 15% |
| 2020 | 15.2 | 307 | 28% |
| 2021 | 0.9 | 12 | 3% |
| 2022 | 11.7 | 63 | 67% |
| 2023 | 3.8 | 22 | 22% |
| 2024 | 2.0 | 14 | 7% |
| 2025 | 6.4 | 125 | 26% |
| 2026 | 7.4 | 29 | 47% |
