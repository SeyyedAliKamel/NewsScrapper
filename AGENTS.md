# AGENTS.md — Agent & Developer Guide for NewsScrapper

This document is the authoritative engineering and operational guide for autonomous AI agents and developers working on the **Iranian Market News Scraper (NewsScrapper)** codebase.

---

## 1. Project Overview & Philosophy

**NewsScrapper** is a Python tool tailored for Iranian financial markets (US Dollar, Gold & Coins, and Cryptocurrencies such as Tether & Bitcoin). It performs four core tasks:
1. **News Collection & Scoring:** Scrapes news from live RSS/Atom feeds and historical Google News archives; scores them based on domain relevance, publisher credibility, and headline buzzwords.
2. **Temporal Event Extraction:** Parses in-text temporal markers (e.g., "ساعت ۱۲ ظهر", "06:36 GMT", "دقایقی پیش") to correct for publication delays.
3. **Price Labeling:** Links articles with historical price candles (from Nobitex UDF and TGJU APIs) to record subsequent price moves (+1h, +6h, +24h).
4. **Non-Parametric Prediction & Backtesting:** Uses TF-IDF cosine similarity and weighted k-NN historical voting to evaluate price direction probability, rigorously backtesting against simple majority baselines without lookahead bias.

### Strict Architectural Principles
- **Standard Library Only:** Zero external pip dependencies required for core functionality. Use standard modules (`urllib`, `sqlite3`, `re`, `html`, `json`, `datetime`, `math`, `collections`, `http.server`, `argparse`, `unittest`).
- **No Black-Box ML:** Predictions rely entirely on explainable token-level similarity, clustering, and historical voting.
- **Strict Lookahead Avoidance:** All candle lookups and backtests must only observe candles that closed strictly prior to the news/event timestamp.
- **Safe Schema Evolution:** Never destroy existing SQLite databases. Always handle database upgrades non-destructively in `common.py:open_db()` using idempotent `ALTER TABLE` or migration scripts.

---

## 2. File & Component Architecture

```text
NewsScrapper/
├── News.py         # Main CLI dispatcher and entry point
├── common.py       # Config loader, SQLite schema/migrations, text/NLP tools, temporal parser, scoring
├── data.py         # Feed fetchers, web scraper (robots.txt), candle APIs (Nobitex/TGJU), labeling, fake prices
├── analysis.py     # TF-IDF Index, story deduplication/clustering, prediction, backtesting, export, doctor
├── ui.py           # Self-contained local web UI server (Python http.server)
├── config.json     # Configuration: feeds, topic terms, markets, weights, dedupe, predictor parameters
├── output/         # Runtime artifacts (auto-generated, git-ignored)
│   ├── news.db             # SQLite database
│   └── news_labeled.csv    # Exported dataset
└── README.md       # User-facing manual and TODO tracker
```

### Module Responsibilities

| File | Key Functions / Classes | Primary Role |
|---|---|---|
| `News.py` | `main()`, `as_date()` | CLI argument parsing (`collect`, `bodies`, `prices`, `label`, `predict`, `backtest`, `top`, `doctor`, `ui`, `update`). |
| `common.py` | `load_config()`, `open_db()`, `normalize()`, `tokens()`, `find_hits()`, `extract_event_time()`, `score_article()`, `rescore()`, `detect_markets()` | Normalizes Persian/English text, handles database connections & column additions, extracts event time clues, computes relevance & buzz scores. |
| `data.py` | `parse_feed()`, `collect()`, `scrape_bodies()`, `fetch_candles()`, `Prices`, `label()`, `import_candles()`, `fake_prices()`, `fetch_live_rates()` | Network requests with headers and rate limits, XML feed parsing, robot-safe article body scraping, candle fetching, and outcome labeling. |
| `analysis.py` | `Index`, `story_groups()`, `story_info()`, `annotate()`, `vote()`, `predict()`, `backtest()`, `doctor()`, `export()` | TF-IDF inverted index, cluster-based deduplication, weighted nearest-neighbor prediction, leak-free historical backtesting, and diagnostic reports. |
| `ui.py` | `serve()`, `AppHandler` | Local dashboard on `127.0.0.1:8765`, WebSocket-free single-file UI, triggers CLI actions asynchronously and reports system health. |

---

## 3. Database Schema (`output/news.db`)

### `articles` Table
- `id` (INTEGER PRIMARY KEY)
- `url` (TEXT UNIQUE)
- `publisher` (TEXT), `title` (TEXT), `title_key` (TEXT)
- `summary` (TEXT), `body` (TEXT), `body_status` (TEXT: `ok`, `short`, `robots`, `gnews_link`, `error:...`)
- `published_utc` (TEXT ISO), `ts` (INTEGER unix epoch)
- `relevant` (INTEGER: 0 or 1), `matched` (TEXT: pipe-separated asset keywords)
- `feed` (TEXT: name of originating feed)
- `score` (REAL), `relevancy` (REAL), `source_score` (REAL), `buzz` (REAL)
- `direction` (TEXT: `up`, `down`, `mixed`, or empty)
- `series_key` (TEXT), `had_date` (INTEGER)
- `iran_local` (INTEGER: 0 or 1)
- `market_tag` (TEXT: e.g. `dollar`, `gold`, `btc`, `dollar|gold`, `macro`)
- `event_ts` (INTEGER: unix timestamp of in-text event time clue)
- `event_utc` (TEXT: ISO string of in-text event time)
- `event_clue` (TEXT: raw snippet matched, e.g. `ساعت ۱۲ ظهر`)
- `event_lag_hours` (REAL: lag between actual event and publishing time)

### `candles` Table
- `symbol` (TEXT), `res` (TEXT: e.g. `'15'`, `'D'`), `ts` (INTEGER unix timestamp)
- `o` (REAL: open), `c` (REAL: close)
- `PRIMARY KEY(symbol, res, ts)`

### `outcomes` Table
- `article_id` (INTEGER), `symbol` (TEXT), `horizon` (INTEGER: e.g. 1, 6, 24)
- `price0` (REAL: close price at news time), `price1` (REAL: close price at $t_0 + h$)
- `pct` (REAL: percentage change), `direction` (TEXT: `up`, `down`, `flat`)
- `PRIMARY KEY(article_id, symbol, horizon)`

---

## 4. Current Status of Roadmap & Pending Tasks

### Completed Items
- [x] **Symbol Tagging in Outcomes:** Tagged with `symbol TEXT` (`PRIMARY KEY(article_id, symbol, horizon)`). Real outcomes (`USDTIRT`, `PAXGIRT`, `BTCIRT`) and synthetic test outcomes (`FAKE`) are isolated.
- [x] **Multi-Market Engine:** Real-time candles and indicators for Dollar (`USDTIRT`), Gold (`PAXGIRT`), and Bitcoin (`BTCIRT`).
- [x] **Temporal Event Extraction:** In-text timestamps (Persian, GMT, ET, relative expressions) extract actual event occurrence to align price lookup with `event_ts`.
- [x] **Full Pipeline Integration:** End-to-end `collect` -> `bodies` -> `label` -> `predict` -> `backtest` -> `doctor`.
- [x] **Live Rate Ticker:** `python News.py prices` CLI command providing instant rates for Free Dollar, Tether, Gold Emami, 18K Gold, PAXG, and BTC.

### Pending / In-Progress Tasks (Action Items for Agents)

| # | Task | Status | Implementation Details / Next Steps |
|---|---|---|---|
| 1 | **Unit Tests** | **LEFT** | Create `test_all.py` using Python's standard `unittest`. Test `normalize`, `tokens`, `make_template`, `extract_event_time`, `score_article`, `Index.sim`, and `Prices.at`. |
| 2 | **Price Direction Per Asset** | **LEFT** | In `common.py:score_article()`, headline sentiment currently tags `up`/`down` regardless of quotation context. For instance, "Rial rises" indicates Iranian Rial strengthening, meaning USD/IRT (`USDTIRT`) goes **down**. Agents should parse the specific target asset subject and map direction relative to the quote currency. |
| 3 | **Reactive Fake Prices** | **LEFT** | In `data.py:fake_prices()`, prices currently follow an independent Gaussian random walk. Implement a mode where synthetic news articles with specific positive/negative keywords generate intentional price shifts in synthetic candles, verifying that `backtest` detects the planted signal above chance. |
| 4 | **Fix / Replace Broken Feeds** | **PARTIALLY DONE** | BBC Persian RSS is verified working. Tehran Times (`tehrantimes.com/rss`) times out. Agents should update `config.json` with a responsive mirror or working Iranian English RSS feed (e.g. PressTV section feed, Financial Tribune, or IRNA English). |
| 5 | **Expand Reliable Persian Feeds** | **PARTIALLY DONE** | Tejarat News (`tejaratnews.com/feed`) and Google News Persian are active. Add additional stable feeds such as Donya-e-Eqtesad (`donya-e-eqtesad.com/fa/feeds/`), EcoIran, or Mehr News economy feeds. |
| 6 | **Cross-Lingual Deduplication** | **LEFT** | Currently, English and Persian versions of the same breaking news are separated unless shared canonical synonyms overlap. Expand `SYNONYMS` in `common.py` or implement a lightweight bilingual entity-linking / bilingual dictionary matching step. |
| 7 | **Important Global News Detection** | **LEFT** | Articles currently require explicit Iran mentions or `iran_local=true`. Add a global macro detector for major global triggers (e.g. US Federal Reserve interest rate announcements, global oil shocks, Middle East regional escalation) that influence domestic currency/gold markets. |
| 8 | **Hyperparameter Tuning via Backtest** | **IN PROGRESS** | Build a grid-search or evaluator script to tune `min_similarity` (default 0.25), `cluster_similarity` (default 0.6), `k` (default 8), and `title_weight` (default 3) across the labeled historical dataset. |

---

## 5. Development & Testing Commands

Agents should verify any modifications using the following command sequences:

```bash
# 1. Check system diagnostics and database health
python News.py doctor

# 2. Test live price ticker
python News.py prices

# 3. Test recent predictions for all markets or a specific market
python News.py predict --hours 48 --market all
python News.py predict --hours 24 --market dollar

# 4. Run historical backtest across all horizons
python News.py backtest --market all

# 5. Rescore articles if topic keywords, weights, or extract_event_time were changed
python News.py rescore

# 6. Scrape a small batch of article bodies
python News.py bodies --limit 5

# 7. Start the local UI server for visual inspection
python News.py ui --port 8765
```

---

## 6. Guidelines for Agent Contributions

1. **Preserve Comments & Docstrings:** Do not remove existing explanatory comments or docstrings when modifying files.
2. **Path Separators:** Always handle filesystem paths platform-agnostically (`os.path.join` or forward slashes).
3. **Database Integrity:**
   - Commit SQLite transactions after batch operations (`db.commit()`).
   - Use parameterized queries (`?`) for all SQL statements to prevent syntax errors and injections.
4. **Persian Text Considerations:**
   - Persian letters have variants (e.g., `ي` vs `ی`, `ك` vs `ک`, zero-width non-joiner `\u200c`).
   - Always run text through `common.py:normalize()` or `PERSIAN_FIX` before regex or token matching.
   - Match asset and country terms with word boundaries (`whole=True`) to avoid false positives (e.g. `طلا` matching `طلاق`).
