# Daily price screen

A GitHub Actions job downloads one year of daily prices with yfinance every weekday after the US
close and writes a screening file for the oversold scanner, which reads it from this repo.

**Universe:** about 950 tickers:
- S&P 500, S&P MidCap 400 and Nasdaq 100, refreshed each run.
- About 37 sector and country ETFs, listed in `fetch.py`.
- Large US-listed stocks outside those lists, plus anything you add, in `tickers/extra.csv`.

## Files

| Path | Contents |
|---|---|
| `data/latest.csv` | One row per ticker for the latest session |
| `data/history/YYYY-MM-DD.csv` | Same file for each session, kept 90 days |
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
| `yfinance_version`, `pandas_version` | Library versions |

A run is **degraded**, and the workflow fails so GitHub sends its failure email, when:
- more than 10% of tickers have `data_ok=FALSE` (usually Yahoo rate-limiting GitHub's servers),
- a constituent list could not be loaded from any source, or
- the script crashed.

The data that did arrive is still committed. If fewer than 50% of tickers are OK, `latest.csv` is left as it
was and `latest_written` is false. Check `as_of_date` before using the data.

## How it works

- **Schedule:** 22:15 UTC Monday to Friday, which is 22:15 UK in winter and 23:15 UK in summer, after the
  US close either way. GitHub can start scheduled runs late. A commit is made only when the data changed
  (none on US holidays); the commit message is `data: <market date>`.
- **Constituent lists:** Wikipedia first, then a GitHub dataset ([datasets/s-and-p-500-companies](https://github.com/datasets/s-and-p-500-companies)
  for the S&P 500, [yfiua/index-constituents](https://github.com/yfiua/index-constituents) for the Nasdaq 100),
  then the cached copy in `tickers/`. Each list must have a plausible size (e.g. 480–520 for the S&P 500).
- **Prices:** `yf.download` in batches of 100. Tickers missing from a batch are retried with backoff, then
  again in batches of 10. Downloading stops after 8 minutes so a throttled run still finishes and commits.
- **Metadata:** `Ticker.info` (name, sector) and `fast_info.shares` (company-level share count) are slow and
  rate-limited. Each run refreshes entries older than 7 days, oldest first, for at most 3 minutes using 3
  parallel requests (more triggers Yahoo "Invalid Crumb" errors). Failed lookups are retried the next day.
- **Runtime:** about 1–2 minutes on a normal day, and up to about 5 when a lot of metadata is due.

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
- **Index members** update automatically.
