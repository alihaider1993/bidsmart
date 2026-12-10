"""Command-line run: python main.py <export.xlsx> [--limit N] [--min-age Y] [--no-prices]"""
import argparse
import sys
import time
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from bidsmart import run
from bidsmart.dvla import DvlaAuthError
from bidsmart.dvsa import DvsaAuthError
from bidsmart.filters import Filters
from bidsmart.loader import NotAManheimExport
from bidsmart.money import default_settings
from bidsmart.output import write_excel
from bidsmart.ranking import load_money_rules, rank


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("--limit", type=int, help="only the first N cars")
    rules = load_money_rules()
    defaults = rules["shortlist_defaults"]
    parser.add_argument("--min-age", type=float, default=defaults["min_age"],
                        help="skip cars newer than this many years (default %(default)s)")
    parser.add_argument("--no-prices", action="store_true", help="checks only, no AutoTrader")
    args = parser.parse_args()

    missing = run.missing_keys()
    if missing:
        sys.exit("Missing from .env: " + ", ".join(missing))

    started = time.monotonic()
    try:
        results = run.check_export(
            args.export, Filters(min_age=args.min_age), date.today(), limit=args.limit)
    except (NotAManheimExport, DvlaAuthError, DvsaAuthError) as error:
        sys.exit(str(error))

    counts = Counter(result.status for result in results)
    print(f"{len(results)} cars in {time.monotonic() - started:.0f}s: "
          + ", ".join(f"{status} {number}" for status, number in sorted(counts.items())))
    for status in ("dropped", "unverified"):
        for result in (r for r in results if r.status == status):
            print(f"  {status:10} {result.car.reg:8} {'; '.join(result.reasons)}")
    ranked = rank(results, date.today(), defaults["older_group_age"])
    if args.no_prices:
        print("First 20 to be priced:")
        for result in ranked[:20]:
            car = result.car
            print(f"  {result.score:3} {car.reg:8} {car.reg_date:%Y} {car.odometer_miles:>7,} mi "
                  f"{car.make} {car.model}: "
                  f"{'; '.join(result.reasons + result.flags) or 'no issues'}")
        return

    settings = default_settings(rules)
    ungraded = rank(results, date.today(), defaults["older_group_age"], "ungraded")
    shortlist, blocked = run.price_cars(ranked, ungraded, settings, rules)
    if blocked:
        print("AutoTrader blocked the searches.")
    path = run.ROOT / "output" / f"shortlist-{datetime.now():%Y-%m-%d-%H%M}.xlsx"
    write_excel(shortlist, [r for r in results if r.status == "unverified"],
                [r for r in results if r.status == "dropped"], path)
    for line in shortlist.cars:
        car, bid = line.result.car, line.bid
        print(f"  {car.reg:8} {car.reg_date:%Y} {car.make} {car.model}: sells £{bid.selling:,}, "
              f"max bid £{bid.max_bid:,} ({car.vat}, {line.price.matches} adverts)")
    print(f"Not graded, to review ({len(shortlist.not_graded)}):")
    for line in shortlist.not_graded:
        car, bid = line.result.car, line.bid
        sells = f"sells £{bid.selling:,}" if bid else "no selling price"
        most = f", max bid £{bid.max_bid:,}" if bid and bid.max_bid else ""
        print(f"  {car.reg:8} {car.reg_date:%Y} {car.make} {car.model}: {sells}{most}"
              + (f" ({line.note})" if line.note else ""))
    print(f"{len(shortlist.cars)} shortlisted, {len(shortlist.left_out)} left out:")
    for note, number in Counter(line.note for line in shortlist.left_out).most_common():
        print(f"  {number:3} {note}")
    print(f"Saved to {path}")


if __name__ == "__main__":
    main()
