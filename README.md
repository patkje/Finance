# Daily price screen

A GitHub Actions job downloads one year of daily prices with yfinance every weekday after the US
close and writes a screening file for the oversold scanner, which reads it from this repo.

**Universe:** about 950 tickers:
- S&P 500, S&P MidCap 400 and Nasdaq 100, refreshed each run.
- About 37 sector and country ETFs, listed in `fetch.py`.
- Large US-listed stocks outside those lists, plus anything you add, in `tickers/extra.csv`.
- Oslo Børs (added Dec 2026): the OBX members in `tickers/oslo.csv` (Yahoo symbols ending `.OL`), plus
  the OSEBX index as their benchmark. The list is kept by hand: OBX rebalances in June and December.

## Files

| Path | Contents |
|---|---|
| `data/latest.csv` | One row per ticker for the latest session |
| `data/history/YYYY-MM-DD.csv` | Same file for each session, kept 120 days |
| `data/estimates.csv` | Latest analyst-estimate, valuation and insider snapshot per stock (see below) |
| `data/estimates_history.csv` | One dated row per estimates fetch, so each stock's own forward P/E history builds up |
| `data/backtest/` | Output of the manual backtest workflow (`summary.md`, `events.csv.gz`) |
| `data/status.json` | Run summary and health flag (see below) |
| `tickers/meta.csv` | Name, share count and Yahoo sector per ticker, refreshed weekly |
| `tickers/*_cached.csv` | Last good constituent list for each index |
| `tickers/extra.csv` | Your extra tickers |

## Columns in `latest.csv`

Changes are fractions: -0.18 means -18%. Prices are adjusted for splits and dividends.

| Column | Meaning |
|---|---|
| ticker, name, type | Yahoo symbol (`BRK.B` → `BRK-B`), name, `Stock` or `ETF` |
| sector | GICS sector for stocks (Yahoo/ICB names are mapped to GICS); `ETF` for ETFs |
| index | Lists the ticker belongs to: `SP500`, `SP400`, `NDX100`, `ETF`, `EXTRA` (joined with `+`) |
| as_of_date, close | Date of the ticker's last bar, and its close ($) |
| chg_1d, chg_5d, chg_20d | Close vs. the close 1, 5 and 20 sessions earlier |
| high_52w, low_52w, from_52w_high | Highest and lowest close over the year, and `close / high_52w − 1` |
| mkt_cap_bn | Close × company-level share count ($bn; all share classes). Blank for ETFs |
| avg_traded_value_20d_m | Average of close × volume over the last 20 sessions ($m) |
| vol_20d | Standard deviation of daily returns over the 20 sessions **before** the latest one, so a crash day does not dampen its own z-score |
| z_1d, z_5d | `chg_1d / vol_20d` and `chg_5d / (vol_20d × √5)` |
| rel_1d_vs_sector_etf, rel_5d_vs_sector_etf | Change minus the same change for `sector_etf` |
| data_ok | `TRUE`, or `FALSE` when prices are missing, the last bar is older than the market date, there are fewer than 25 bars, or `vol_20d` is missing |
| sector_etf | Benchmark used for the `rel_*` columns. For stocks, the SPDR sector ETF (XLK, XLF, XLV, XLY, XLP, XLE, XLI, XLB, XLU, XLRE, XLC). For ETFs, see `ETF_BENCHMARK` in `fetch.py`: SPY by default; none for SPY and TLT |
| data_issue | Why `data_ok` is FALSE: `no_prices`, `stale:<date>`, `short_history`, `no_vol` |

### Columns added in November 2026 (appended after `data_issue`; the columns above are unchanged)

| Column | Meaning |
|---|---|
| vol_60d | Robust std of daily returns over the 60 sessions before the latest one, with jump days (more than 5 robust sigmas from the median, e.g. earnings gaps) removed |
| z_1d_60, z_5d_60 | `chg_1d / vol_60d` and `chg_5d / (vol_60d × √5)` |
| beta_sector, idio_vol | Beta vs `sector_etf` over 120 sessions ending 5 sessions before the latest (so a crash doesn't drag its own beta; clipped to 0–3), and the robust std of the residual |
| resid_1d, resid_5d | Change minus `beta_sector ×` the sector ETF's change: the stock-specific part of the move |
| resid_z_1d, resid_z_5d | `resid_1d / idio_vol` and `resid_5d / (idio_vol × √5)` |
| atr_14_pct | 14-session average true range as a fraction of the close |
| from_200d_ma | Close vs its 200-session average |
| high_52w_date, runup_into_high, spike_high | Date of the 52-week closing high; the largest 10-session run-up in the 20 sessions up to it; `TRUE` when that run-up was 40% or more (a squeeze or spike high, which makes `from_52w_high` misleading) |
| mom_12_1 | 12-1 month momentum: close 21 sessions ago / close 252 sessions ago − 1 (the year before the latest month). Blank with under 253 sessions of history. The job downloads 2 years for this; all other price metrics use the last 252 sessions |
| vol_ratio5 | Average volume of the last 5 sessions / average volume of the 60 sessions before them (as in the backtest's volume filter) |
| from_sma20, from_sma50 | Close vs its 20 / 50-session average |
| sma50_vs_200 | 50-day average vs the 200-day average (positive = golden-cross side) |
| macd_hist_pct, macd_below_zero, macd_up_days | MACD (12/26/9) histogram as a fraction of the close (positive = MACD above its signal line); `TRUE` when the MACD line is below zero; sessions since the histogram turned positive (0 = today, blank while negative). For entry timing, see backtest section 13 |
| est_date … insider_buy_value_30d_m | Merged from `data/estimates.csv` (below). Blank when the stock has not been fetched yet |
| est_gap_5d | `chg_5d − eps_rev_7d_fy1`: price change minus the change in next-year consensus EPS over the same week. Only filled when the estimates were fetched today. Strongly negative = price fell far more than estimates |

### `data/estimates.csv`

| Column | Meaning |
|---|---|
| est_date | Date of the snapshot |
| eps_fy0, eps_fy1 | Consensus EPS for the current and next fiscal year |
| eps_rev_7d_fy0, eps_rev_30d_fy0, eps_rev_7d_fy1, eps_rev_30d_fy1, eps_rev_90d_fy1 | Change in that consensus vs 7, 30 or 90 days earlier (Yahoo `eps_trend`), as a fraction of `|earlier|` |
| rev_fy1, rev_growth_fy1, n_analysts | Next-year consensus revenue, its growth, analyst count |
| forward_pe, trailing_pe, ev_ebitda, ev_sales | Yahoo valuation fields |
| net_debt_ebitda | (total debt − total cash) / EBITDA, when EBITDA > 0 |
| earnings_date | Yahoo's earnings timestamp (latest or next report) |
| insider_buys_30d, insider_buy_value_30d_m | Insider purchase filings in the last 30 days and their value ($m) |

Each run fetches every stock that tripped a loose pre-screen today (`PRE_SCREEN` in `fetch.py`, up to 150),
then the rest of the stocks oldest-first for up to `ESTIMATES_BUDGET_SEC` (default 300 s). One snapshot is
enough to measure revisions because Yahoo's `eps_trend` carries the 7/30/60/90-day-ago values. Yahoo
refuses many requests at random, so failed names get one slower retry pass after a 20-second pause
(`ESTIMATES_RETRY_PAUSE_SEC`): failed priority names always, the rest while budget remains. A failure
here never fails the run; `status.json` → `estimates` shows what was fetched (`failed_first_pass` vs
`failed` after the retry).

Rows are never dropped: a ticker that fails stays in the file with `data_ok=FALSE`. The *market date* is
the most common last-bar date across all tickers. A few stocks may have a blank `mkt_cap_bn` for a day while
their share count is still being fetched.

## `data/status.json`

| Field | Meaning |
|---|---|
| `ok` / `degraded` | `ok: true` means the run was healthy. `degraded` is the opposite |
| `failure_reason` | Why the run was degraded (null when ok) |
| `as_of_date` | The market date of the data |
| `run_started_utc`, `run_finished_utc` | Run times |
| `tickers_attempted`, `tickers_ok`, `fail_rate` | Coverage |
| `failed`, `failures` | Failed tickers, and each one with its reason |
| `latest_written` | False if `latest.csv` was kept from the previous run (see below) |
| `universe_sources` | Where each list came from (`wikipedia`, `github`, `cache` or `none`) and its size |
| `meta_refresh` | How many metadata entries were refreshed this run |
| `unfinished_bars_dropped` | `{exchange: date}` when today's intraday bar was dropped (empty otherwise) |
| `oslo` | Oslo `as_of_date`, benchmark, tickers OK/attempted; `history_as_of_date` (the last session in Yahoo's daily history before patching), `patched_from_quote` (symbols whose latest session came from the quote) and `quote_failed` |
| `estimates` | Estimates fetch counts, including `failed_first_pass` before the retry |
| `yfinance_version`, `pandas_version` | Library versions |

A run is **degraded**, and the workflow fails so GitHub sends its failure email, when:
- more than 10% of tickers have `data_ok=FALSE` (usually Yahoo rate-limiting GitHub's servers),
- a constituent list could not be loaded from any source, or
- the script crashed.

The data that did arrive is still committed. If fewer than 50% of tickers are OK, `latest.csv` is left as it
was and `latest_written` is false. Check `as_of_date` before using the data.

## How it works

- **Schedule:** two runs (UTC). GitHub can start scheduled runs hours late or skip them, so they overlap
  on purpose:
  - 22:15 Mon–Fri, the main run after the US close (22:15 UK in winter, 23:15 in summer).
  - 02:30 Tue–Sat, a backup for a skipped 22:15 run.
  A commit is made only when the data changed (none on US holidays or when a backup run finds nothing new);
  the commit message is `data: <market date>`. If two runs overlap (a late scheduled run next to a manual
  one), the second one compares `as_of_date` with what is already pushed and only pushes newer data.
- **Unfinished sessions:** a daily bar dated today is dropped until that exchange's session is over
  (16:30 New York time for US rows, 17:00 Oslo time for Oslo rows; `SESSION_DONE` in `fetch.py`), so a late
  or mid-session run never stores intraday prices as a close. `status.json` → `unfinished_bars_dropped`
  shows when this happened.
- **Constituent lists:** Wikipedia first, then a GitHub dataset ([datasets/s-and-p-500-companies](https://github.com/datasets/s-and-p-500-companies)
  for the S&P 500, [yfiua/index-constituents](https://github.com/yfiua/index-constituents) for the Nasdaq 100),
  then the cached copy in `tickers/`. Wikipedia footnote markers (e.g. `TXCP[35]`) are stripped from tickers. Each list must have a plausible size (e.g. 480–520 for the S&P 500).
- **Prices:** `yf.download` in batches of 100. Tickers missing from a batch are retried with backoff, then
  again in batches of 10. Downloading stops after 8 minutes so a throttled run still finishes and commits.
- **Metadata:** `Ticker.info` (name, sector) and `fast_info.shares` (company-level share count) are slow and
  rate-limited. Each run refreshes entries older than 7 days, oldest first, for at most 3 minutes using 3
  parallel requests (more triggers Yahoo "Invalid Crumb" errors). Failed lookups are retried the next day.
- **Estimates:** see above; adds up to about 5–6 minutes.
- **Runtime:** about 6–8 minutes on a normal day, up to about 12 when a lot of metadata is due (timeout 30).

## Backtest

Actions tab → "Oversold trigger backtest" → Run workflow (manual only; about 30–60 minutes). It downloads
10 years of prices and Yahoo earnings dates for today's universe and compares the old fixed triggers with
the volatility-scaled residual triggers. It reports 5–63-session excess returns vs beta × sector ETF, split by
earnings vs no earnings, by severity, by entry now vs 3 sessions later, and by stop type, and writes
`data/backtest/summary.md`. It has survivorship bias (today's members only), so compare rows, not levels.
Try `limit` = 50 first.

### Portfolio simulation

Same workflow with mode = portfolio (about 30 minutes). `portfolio.py` runs an account under the scan's rules (next-close
fills, 31-day lock, ATR stops, sizing, sector caps, costs) and compares it with SPY and with random stocks of similar
volatility bought on the same days. Writes `portfolio.md`, `portfolio_curves.csv.gz` and `portfolio_trades.csv.gz` to
`data/backtest/`. It does not simulate the 0-10 score, and it has the same survivorship bias.

## Running it

- **Manual run:** Actions tab → "Daily price screen" → "Run workflow".
- **Test run:** enter a number in `limit` to run on the first N stocks plus all ETFs. Test output goes to
  `data/test_latest.csv` and `data/test_status.json`, so the scanner's files are not touched.
- **Locally:** `pip install -r requirements.txt`, then `python fetch.py` (or `python fetch.py --limit 20`).
- **Versions:** `requirements.txt` pins exact versions because yfinance changes often. When Yahoo breaks
  something, update `yfinance` first.

## Adding tickers

- **Any stock:** add a row to `tickers/extra.csv` with `ticker,sector,name`, for example
  `PLTR,Information Technology,Palantir`. `sector` (GICS name) and `name` are optional; blanks are filled
  from Yahoo. It already holds large US-listed names outside the S&P lists (ASML, TSM, AZN, …).
  To add an ETF there, add a fourth column `type` with `ETF` (blank = `Stock`).
- **Universe overlap:** a ticker that is already in an index list keeps that list's name and sector.
- **A core ETF:** add it to `ETFS` in `fetch.py`, and optionally to `ETF_BENCHMARK` (default benchmark SPY).
- **Index members** update automatically (US lists only).
- **Oslo:** edit `tickers/oslo.csv` (`ticker,name,sector`, ticker with the `.OL` suffix, GICS sector name).

## Oslo Børs rows

- `exchange` = `OSL`, `currency` = `NOK`: `close`, `high_52w`, `low_52w` are in NOK, `mkt_cap_bn` is NOK
  billions and `avg_traded_value_20d_m` is NOK millions. US rows have `exchange` = `US`, `currency` = `USD`.
- `sector_etf` for every Oslo stock is the OSEBX index (the first of `OSLO_BENCH_CANDIDATES` in `fetch.py`
  that Yahoo returns, normally `OSEBX.OL`); the index itself appears as one row with `type` = `Index`.
  There are no Norwegian sector ETFs, so the `rel_*` and `resid_*` columns are versus the whole market.
- Oslo's session date is worked out separately (Norwegian holidays differ). `status.json` → `oslo` holds
  its `as_of_date`, benchmark and tickers OK/attempted. On a Norwegian holiday Oslo rows are `stale`.
- **Latest Oslo session from the quote:** between about midnight and late morning Oslo time, Yahoo's
  daily history for Oslo symbols is often one session behind, while the quote still shows the last close.
  For each Oslo symbol whose history is behind its quote, the quote's close, high, low and volume are
  added as that session's bar (`patch_oslo_from_quotes` in `fetch.py`). A quote dated today only counts
  after 17:00 Oslo time, so intraday prices are never stored. The patched close is not adjusted for a
  dividend going ex that day; the next run's history replaces it. `status.json` → `oslo.patched_from_quote`
  lists the patched symbols; if many are patched every day, the history delay has got worse.
- Yahoo estimates cover the larger Oslo names only; EPS and multiples are in the reporting currency.
- `--limit N` test runs apply N to US stocks only and always include all Oslo names.
- The backtest is US only.

## Morning scan input (`scan_prep.py`)

The morning oversold scan runs `scan_prep.py` instead of screening `latest.csv` itself, so it reads
one compact JSON document (a few KB) rather than large tables. The script only reads; it writes nothing.

```
python scan_prep.py --rules "cap=2 tv=20 d1=-0.10 d5=-0.15 dd52=-0.35 stop=-0.12 maxsize=0.05 days=60 \
    rz=-2.5 rf=-0.08 d200=-0.25 risk=0.005 atrm=1 ddcap=3" --watchlist watchlist.csv
```

- `--rules`: the tracker's Rules values (fractions). `--watchlist`: CSV `row,date,ticker,price,fall,status,etf,etf_price,x21,x42,x63`
  copied from the sheet (formatted values such as `$46.50`, `-18.8%` and sheet serial dates are accepted).
- Output: `review` (new names on the main or fall triggers, ranked by `resid_z_5d`, with estimates,
  sector median forward P/E, stop, size and earnings reaction), `retriggered` (listed names that
  triggered again), `deep` (deep-drawdown picks up to `ddcap`, with `winner_dip`), `watchlist`
  (latest price, change since flag, suggested Recovered/Broken/Dropped, sessions since flag, the
  sector ETF's price at flag when missing, and 21/42/63-session excess returns now due),
  `sector_candidates`, `market` and `meta`.
- `--market OSL` screens the Oslo stocks instead (vs OSEBX, values in NOK): pass the Oslo `cap`, `tv` and `ddcap`
  and the `.OL` Watchlist rows. The default `--market US` leaves Oslo out.
