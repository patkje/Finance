# Daily price screen

A GitHub Actions job downloads one year of daily prices with yfinance every weekday
after the US close and writes a screening file for the oversold scanner.

Universe: S&P 500 and S&P MidCap 400 (lists refreshed each run, with a cached copy
in `tickers/` as fallback), large US-listed stocks outside those indices in
`tickers/extra.csv` (edit by hand), and about 37 sector and country ETFs set in
`fetch.py`. About 955 tickers in total.

## Files

| Path | Contents |
|---|---|
| `data/latest.csv` | One row per ticker for the latest session |
| `data/history/YYYY-MM-DD.csv` | Same file for each session, kept 90 days |
| `data/status.json` | Run time, tickers attempted and OK, failures, whether the run was degraded |
| `tickers/meta.csv` | Name and share count per stock, refreshed weekly |

## Columns in `latest.csv`

Changes are fractions: -0.18 means -18%.

| Column | Meaning |
|---|---|
| ticker, name, type, sector, index | Identity. `index` lists the indices the stock belongs to |
| as_of_date, close | Last session and its adjusted close ($) |
| chg_1d, chg_5d, chg_20d | Price change over 1, 5 and 20 sessions |
| high_52w, low_52w, from_52w_high | 52-week range and distance from the high |
| mkt_cap_bn | Close x shares outstanding ($bn); blank for ETFs |
| avg_traded_value_20d_m | Average daily traded value over 20 sessions ($m) |
| vol_20d | Standard deviation of daily returns over the 20 sessions before the latest |
| z_1d, z_5d | Fall measured in units of the stock's own volatility |
| rel_1d_vs_sector_etf, rel_5d_vs_sector_etf | Change minus the matching SPDR sector ETF's change |
| data_ok | FALSE if the price is missing or stale |

## Running it

- Runs at 22:15 UTC Monday to Friday. GitHub can start scheduled runs late.
- Manual run: Actions tab, "Daily price screen", "Run workflow". Enter a number in
  `limit` to test on a few stocks.
- If more than 10% of tickers fail (usually Yahoo rate-limiting GitHub's servers),
  the data that did arrive is still committed and the run is marked failed, which
  sends GitHub's failure email.

## Adding tickers

Add stocks to `tickers/extra.csv` and ETFs to the `ETFS` list in `fetch.py`. S&P index
members update automatically.
