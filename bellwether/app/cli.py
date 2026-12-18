"""Command line helper:  python -m app.cli <command>

  init-db        create tables and default data
  sync           download real data now (news, economic calendar, earnings)
  check-sources  test every external data source and report OK / FAIL
  seed-demo      add clearly-labelled FICTIONAL demo rows (offline presentations only)
  create-admin   (re)create the administrator from the .env settings
"""
import datetime as dt
import sys

from .bootstrap import seed_defaults
from .config import get_settings
from .container import build_container
from .deps import build_ingestion_service
from .logging_conf import setup_logging
from .repositories import NewsSourceRepository


def _next_weekday() -> dt.date:
    day = dt.date.today()
    while day.weekday() >= 5:
        day += dt.timedelta(days=1)
    return day


def check_sources(container) -> int:
    failures = 0

    def run(label, func):
        nonlocal failures
        try:
            count = len(func())
            print(f"  OK    {label}: {count} items")
        except Exception as exc:
            failures += 1
            print(f"  FAIL  {label}: {exc}")

    with container.session_factory() as db:
        print("News feeds")
        for source in NewsSourceRepository(db).active():
            run(source.name, lambda s=source: container.news_provider.fetch(s.feed_url))
    print("Economic calendar")
    run("faireconomy weekly feed", container.economic_provider.fetch)
    print("Earnings calendar")
    run(f"Nasdaq {_next_weekday()}", lambda: container.nasdaq_provider.fetch_day(_next_weekday()))
    if container.finnhub_provider:
        today = dt.date.today()
        run("Finnhub", lambda: container.finnhub_provider.fetch_range(today - dt.timedelta(days=3), today))
    else:
        print("  --    Finnhub: no FINNHUB_API_KEY set (optional, adds ACTUAL EPS)")
    return failures


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else "help"
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_dir)
    container = build_container(settings)
    container.create_schema()
    seed_defaults(container)

    if command == "init-db":
        print("Database ready:", settings.database_url)
    elif command == "sync":
        with container.session_factory() as db:
            for result in build_ingestion_service(db, container).sync_all():
                print(" ", result.summary())
    elif command == "check-sources":
        return 1 if check_sources(container) else 0
    elif command == "seed-demo":
        from .demo import seed_demo
        print("Demo rows created:", seed_demo(container))
    elif command == "create-admin":
        print("Administrator:", settings.admin_email)
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
