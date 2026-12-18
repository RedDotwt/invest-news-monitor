---
title: "Bellwether - Investor calendar and market news"
subtitle: "Project documentation - Paradigme de proiectare a aplicațiilor web (PPAW) 2026-2027"
---

# 1. Overview

Bellwether is a web application for investors. It shows:

- an **economic calendar** (macro releases with time, country, impact, *actual*, *forecast*, *previous*),
- **earnings reports** (EPS and revenue against analyst forecasts, classified as beat / miss / in line),
- **market news** collected from real public financial feeds.

The layout and idea follow the Libertex economic calendar. All data comes from real external sources and is stored in a relational database.
Visitors can register and choose a (simulated) subscription plan that limits history depth and unlocks CSV export and result alerts.

**Where each point of the evaluation grid is implemented**

| Grid item | Points | Where |
|---|---|---|
| Admin section (MVC) with full CRUD on 2+ entities, one with a foreign key | 2.0 | `app/routers/admin.py`, `app/admin_resources.py`, `app/templates/admin/`. Five entities are managed; `NewsArticle` has a foreign key to `NewsSource`. |
| User section with plans and controls (API) | 1.0 | `app/routers/api.py` (REST, JSON, visible at `/docs`); pages `calendar.html`, `earnings.html`, `news.html`, `plans.html` with `static/js/*.js`. |
| ORM | 1.0 | SQLAlchemy 2.0, Code First: `app/models.py`, `app/database.py`, `app/repositories.py`. |
| Services layer | 1.0 | `app/services/` - controllers never touch the database directly. |
| Business logic + main page logic | 2.0 | `services/metrics.py`, `calendar.py`, `earnings.py`, `ingestion.py`; used by the main page `/` through `/api/v1/calendar/events`. |
| Complexity: cache, logs, dependency injection, logical delete | 1.0 | `cache.py`, `logging_conf.py` + request logging, `deps.py` + `container.py`, `deleted_at` soft delete. |
| Documentation | 1.0 | this document. |
| Bonus: events with at least 2 independent consumers | 1.0 | `events.py`, `consumers.py` - three consumers. |

# 2. Design

## 2.1 Paradigms used and why

| Paradigm | Where | Why it was chosen |
|---|---|---|
| **MVC** | Administration and the public HTML pages. Model = `models.py`; View = Jinja2 templates; Controller = routers. | Server-rendered forms are the simplest and most reliable way to build CRUD screens; no JavaScript is needed for administration. |
| **REST API** | User section (`/api/v1/...`) consumed by JavaScript. | The calendar is interactive (week navigation, filters, search, auto refresh). An API returns only data, the browser draws it, and the same API can be reused by other clients. FastAPI also publishes the contract at `/docs`. |
| **ORM, Code First** | SQLAlchemy 2.0 declarative models; tables are created from the classes at start-up. | One Python model describes tables, relations and constraints; the same code runs on SQLite and PostgreSQL. |
| **Layered architecture** (Controller → Service → Repository) | `routers/` → `services/` → `repositories.py` | Business rules are testable without HTTP or SQL; controllers stay thin. |
| **Repository pattern** | `repositories.py` | All queries are in one place; soft delete is applied centrally. |
| **Dependency injection** | `deps.py` (FastAPI `Depends`) + `container.py` (composition root). | Services receive repositories, cache, event bus and providers through constructors. Tests replace providers with fakes without changing any code. |
| **Event-driven (publish / subscribe)** | `events.py`, `consumers.py` | Business operations announce what happened; independent consumers react (audit log, cache, alerts) without the publisher knowing them. |
| **Provider (adapter) pattern** | `providers/` | Each external source (RSS, Nasdaq, Finnhub, economic feed) hides its format behind a small class that returns plain data objects. A source can be replaced without touching business code. |

## 2.2 Architecture

```
 Browser ── HTML pages (Jinja2) ─┐          ┌── Admin (MVC)  /admin/...
        └─ JavaScript ── JSON ───┤ Routers ─┤── Public API   /api/v1/...
                                 │          └── Pages/Login  /, /login
                                 ▼
                        Services (business layer)
      calendar · earnings · news · plans · auth · crud · ingestion · metrics
              │                       │                      │
              ▼                       ▼                      ▼
        Repositories ──► ORM ──► DB   TTL Cache         Event bus ──► consumers
        (SQLAlchemy)   (SQLite/PG)                      (publish)     1 activity log (DB)
                                                                      2 cache invalidation
   Providers ──► real internet data ──► IngestionService               3 alerts (DB)
   (RSS, Nasdaq, Finnhub, economic feed)
```

Data flow of the main page: the browser asks `/api/v1/calendar/events?from=…&to=…`; the controller injects the viewer's plan and `CalendarService`; the service applies the plan's rules, reads through the cache and the repository, computes *above / below / in line* and *good / bad* for every released figure, and returns DTOs; JavaScript draws the day ruler and the table.

Data flow of synchronisation: a timer in the application (every 30 minutes) or the administrator's button calls `IngestionService`; it downloads data through the providers, stores new rows, and publishes events; the consumers write the audit log, clear stale cache entries and create alerts.

## 2.3 Data model

| Entity (table) | Main fields | Notes |
|---|---|---|
| `SubscriptionPlan` | code, name, price_eur, history_days, all_impacts, can_export, has_alerts | seeded: Free, Pro, Premium |
| `User` | email, password_hash (scrypt), is_admin, **plan_id → SubscriptionPlan** | |
| `NewsSource` | name, feed_url, is_active | RSS / Atom feeds |
| `NewsArticle` | **source_id → NewsSource**, title, summary, url (unique), published_at, tags | |
| `EconomicEvent` | event_time (UTC), country, title, impact 1-3, actual, forecast, previous, source | |
| `EarningsReport` | report_date, symbol, company, time_of_day, EPS and revenue (forecast / actual), eps_prev_year, market_cap | |
| `ActivityLog`, `Alert` | written only by event consumers | |

All business entities have `deleted_at` (logical delete).

# 3. Implementation

## 3.1 Business layer (`app/services/`)

| Service | Responsibility and business rules |
|---|---|
| `metrics.py` (pure functions) | `parse_value` reads figures such as `0.2%`, `215K`, `$3.5B`. `compare_actual` compares *actual* with *forecast* (with *previous* when no forecast exists) and returns direction and sentiment. For indicators where a lower value is better (unemployment, jobless claims) the colour logic is inverted. `surprise_pct` = (actual − forecast) / \|forecast\| × 100; a result is *beat* above +1 %, *miss* below −1 %, otherwise *in line*. `derive_tags` assigns topics (fed, inflation, jobs, oil, …) to news. |
| `CalendarService` | Returns events for a period. **Plan rules:** history limited to the plan's `history_days`; plans without `all_impacts` see only medium and high impact; ranges are capped at 62 days; CSV export only when `can_export`. Results are cached. |
| `EarningsService` | Returns reports with computed EPS / revenue surprise and result label; same history rule; cached. |
| `NewsService`, `AlertService` | Search by text, tag and source with pagination; popular tags; alerts visible only on plans with `has_alerts`. |
| `IngestionService` | Downloads real data and stores it **idempotently** (unique `external_key` / URL). Rules: a failing feed never stops the others; an *actual* value is never erased by an empty one; an administrator's soft-deleted row is not recreated; only the largest N companies per day are kept; weekends are skipped. When an *actual* appears for the first time it publishes `ResultPublished`. |
| `PlanService`, `AuthService` | Subscription switching; registration with validation (e-mail format, password length, unique e-mail); authentication; creation of the administrator account. |
| `CrudService` | Generic create / update / logical delete / restore used by the administration; converts database integrity errors into friendly messages and publishes `EntityChanged`. |

## 3.2 Events and consumers (bonus)

`IngestionService`, `CrudService` and `PlanService` publish events to the `EventBus`:
`NewsIngested`, `EconomicEventsSynced`, `EarningsSynced`, `ResultPublished`, `EntityChanged`.

Three consumers are registered independently in `consumers.py`; none of them knows the others or the publisher, and an exception in one consumer is logged and does not affect the rest:

1. **ActivityLogConsumer** - stores every event in `activity_log` (shown on the admin dashboard).
2. **CacheInvalidationConsumer** - removes the cache entries (`calendar:`, `earnings:`, `news:`) affected by the event, so the user immediately sees new data.
3. **AlertConsumer** - for `ResultPublished` with high importance or a surprise of 10 % or more, creates an `Alert` for Premium subscribers.

## 3.3 Cache, logging, DI, logical delete

- **Cache** (`cache.py`): thread-safe in-memory TTL cache (60 s by default) with prefix invalidation and hit-rate statistics (shown in the admin dashboard). Used by the calendar, earnings and news services.
- **Logging** (`logging_conf.py`, middleware in `factory.py`): console plus rotating file `logs/app.log`; every HTTP request (method, path, status, duration), every synchronisation, failed sign-in and event is logged.
- **Dependency injection**: `deps.py` provides the database session and every service per request; `container.py` builds the long-lived objects once (engine, cache, event bus, providers).
- **Logical delete**: `deleted_at` column; repositories hide deleted rows; the admin has a *Trash* view with *Restore*.

## 3.4 Additional libraries

| Library | Use |
|---|---|
| FastAPI, Uvicorn | web framework and server |
| SQLAlchemy 2 | ORM |
| Jinja2, python-multipart | server-side views and form parsing |
| httpx | HTTP client for the data providers |
| pydantic | API schemas |
| python-dotenv | reads the `.env` configuration file |
| itsdangerous (Starlette sessions) | signed session cookie |
| defusedxml | safe parsing of untrusted RSS / XML |
| pytest | automated tests |

## 3.5 Notable approaches

- **Time zones:** all times are stored in UTC; the API sends ISO 8601 with `Z`; the browser converts to the visitor's local time and builds weeks in local time.
- **Security:** passwords hashed with scrypt; CSRF token on all forms and on the plan-switch API call; redirect target validation after login; external text is inserted into pages with `textContent` (no HTML injection); XML parsed with defusedxml; session cookie `SameSite=Lax`.
- **Resilience:** every external call is isolated and logged; the site keeps working with the last stored data when a source is down. `ResilientClient` retries `nasdaq.com` through the system `curl` when the Python client is stalled, and when the Nasdaq calendar is unreachable the earnings list is built from Finnhub (if a key is configured). A host that cannot be reached is paused for 15 minutes (circuit breaker), the economic calendar feed is cached for 15 minutes because it is rate limited, and a process-wide lock makes sure only one synchronisation writes to the database at a time. Retired news feeds are switched off automatically at start-up.
- **Admin screens are declarative:** `admin_resources.py` describes each entity (fields, types, columns); one controller and three templates serve all five entities.
- **Tests:** 37 automated tests (`tests/`) cover the business rules, providers (parsers on sample payloads), synchronisation, events and consumers, the API with plan restrictions, authentication, CSRF and the complete admin CRUD including logical delete.

# 4. Usage

## 4.1 Installation for the developer (Windows 11)

1. Install Python 3.10 or newer from python.org; tick *Add python.exe to PATH*.
2. Open the project folder and run `setup.bat` (uses the newest installed Python via the `py` launcher; creates the virtual environment `.venv`, installs `requirements.txt`, copies `.env.example` to `.env`).
3. Edit `.env`: set `SECRET_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`; optionally `FINNHUB_API_KEY` (free key from finnhub.io; adds actual EPS and revenue).
4. Run `check-sources.bat` - it contacts every external source and prints OK or FAIL.
5. Run `start.bat` and open <http://127.0.0.1:8000>. Tables and default data (plans, news sources, administrator) are created automatically on first start.
6. Optional: `run-tests.bat` runs the automated tests.

Database: SQLite file `bellwether.db` by default. For PostgreSQL install the driver (`pip install "psycopg[binary]"`), create an empty database and set `DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/bellwether`. The application creates the tables itself.

## 4.2 Installation at the beneficiary

Same steps. Additionally: use a strong `SECRET_KEY` and administrator password in `.env`; keep the server behind HTTPS if it is exposed to the internet (set the session cookie `https_only` in `factory.py`); make sure the server can reach the data sources (outbound HTTPS to nasdaq.com, faireconomy.media, finnhub.io and the news feeds); back up `bellwether.db` (or the PostgreSQL database).

## 4.3 How to use

**Visitor**

- *Economic calendar* (`/`): pick a day on the ruler (the bar shows how many events the day has, the amber part is high impact), move between weeks, filter by impact and country, search by name. The green / red *actual* value shows whether the release beat or missed the forecast. Times are in the visitor's time zone.
- *Earnings* (`/earnings`): companies reporting on each day; EPS and revenue against forecast, result pill (*Beat*, *Miss*, *In line*, *Not reported*); filters by result and search.
- *News* (`/news`): search, topic chips, source filter; links open the publisher's page.
- *Plans* (`/plans`): create an account, then switch between Free, Pro and Premium (simulated billing). Pro unlocks CSV export and low-impact events with 90 days of history; Premium adds one year of history and result alerts.

**Administrator** (`/admin`, sign in with the administrator account)

- Dashboard: counts, last synchronisation times, cache hit rate, recent activity, buttons *Sync everything now* / news / economic calendar / earnings.
- Sections for news sources, news articles, economic events, earnings reports and subscription plans: list, add, edit, delete (to trash), restore.
- To publish a missing *actual* value: Economic events → Edit → fill *Actual* → Save. The public page updates immediately.

**Command line:** `python -m app.cli sync` (download data now), `check-sources`, `seed-demo` (clearly labelled fictional rows for offline presentations), `init-db`.

**API:** interactive documentation at `/docs`.

## 4.4 Limits

The free economic-calendar feed does not always provide *actual* figures; actual EPS and revenue need the optional free Finnhub key. Subscriptions are simulated; no payment is processed. The application provides information only and is not investment advice.
