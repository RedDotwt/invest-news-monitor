# Bellwether - investor calendar and market news

University project for **"Paradigme de proiectare a aplicațiilor web" (PPAW)**.
A website for investors: an **economic calendar** (releases with actual / forecast / previous),
**earnings reports** (EPS and revenue vs forecast, beat / miss), and **market news** from real public feeds -
modelled on the Libertex economic calendar.

Python 3.10+ · FastAPI · SQLAlchemy 2 (ORM, Code First) · Jinja2 · SQLite (PostgreSQL optional)

## Quick start on Windows 11

1. Install Python 3.10 or newer from python.org (tick **Add python.exe to PATH**). `setup.bat` uses the newest installed Python through the `py` launcher.
2. Double-click `setup.bat` (creates `.venv`, installs packages, creates `.env`).
3. Double-click `check-sources.bat` - tests every real data source and prints OK / FAIL.
4. Double-click `start.bat`, open <http://127.0.0.1:8000>.
5. Sign in as administrator (`admin@bellwether.local` / `Admin12345!`, change it in `.env`) and press
   **Sync everything now** on the admin dashboard. The server also refreshes the data every 30 minutes.

Manual commands: `python -m app.cli sync | check-sources | seed-demo | init-db`, `python run.py`, `python -m pytest`.

## Real data sources

| Data | Source | Key needed |
|---|---|---|
| Economic calendar (time, impact, forecast, previous) | Forex Factory weekly JSON feed | no |
| Earnings calendar (EPS forecast, analysts, last-year EPS, market cap) | Nasdaq public JSON | no |
| **Actual** EPS and revenue after a company reports | Finnhub earnings calendar | free key in `.env` (`FINNHUB_API_KEY`) |
| News | RSS: CNBC, MarketWatch, BBC Business, NYT Economy, Federal Reserve, Nasdaq (editable in Admin > News sources) | no |

The economic feed does not always include the *actual* figure. The administrator can type it in
(Admin > Economic events > Edit); a value delivered by the feed later always wins, and a sync never erases a value.
If `nasdaq.com` stalls the Python client, the app automatically retries through the system `curl.exe` (included in Windows 11). If the Nasdaq calendar is unreachable anyway, a free Finnhub key makes earnings still work (Finnhub then supplies the company list). A host that cannot be reached at all is paused for 15 minutes, so a sync never waits for the same timeout repeatedly. Only one synchronisation runs at a time.
If you have no internet during a presentation: `python -m app.cli seed-demo` adds clearly labelled **fictional** demo rows.

## Project map

```
app/
  routers/      api.py (user REST API) · admin.py (MVC admin) · pages.py (public pages, login)
  services/     business layer: calendar, earnings, news, ingestion, plans, auth, crud, metrics
  repositories.py   all database access (ORM)        models.py   entities
  providers/    external data: rss, nasdaq, finnhub, faireconomy
  events.py + consumers.py   domain events and their 3 independent consumers
  cache.py · deps.py (dependency injection) · container.py · logging_conf.py
  templates/ static/   views (Jinja2) and JavaScript that calls the API
docs/Documentation.md   project documentation (also docs/Documentation.docx)
tests/                  37 automated tests
```
