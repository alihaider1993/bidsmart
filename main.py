"""Command-line run of the checks: python main.py <export.xlsx> [--limit N]"""
import argparse
import os
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

import httpx
from dotenv import load_dotenv

from bidsmart.dvla import DvlaAuthError, lookup_dvla
from bidsmart.dvsa import DvsaAuthError, DvsaClient
from bidsmart.filters import Filters
from bidsmart.graph import run_pipeline
from bidsmart.loader import NotAManheimExport

ROOT = Path(__file__).resolve().parent
KEYS = ("DVLA_API_KEY", "DVSA_CLIENT_ID", "DVSA_CLIENT_SECRET", "DVSA_API_KEY",
        "DVSA_TOKEN_URL", "DVSA_SCOPE")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("--limit", type=int, help="only the first N cars")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    missing = [name for name in KEYS if not os.getenv(name)]
    if missing:
        sys.exit("Missing from .env: " + ", ".join(missing))

    started = time.monotonic()
    cache = ROOT / "cache"
    with httpx.Client(timeout=30) as http:
        dvsa = DvsaClient(
            http, os.environ["DVSA_CLIENT_ID"], os.environ["DVSA_CLIENT_SECRET"],
            os.environ["DVSA_API_KEY"], os.environ["DVSA_TOKEN_URL"],
            os.environ["DVSA_SCOPE"], cache)
        try:
            results = run_pipeline(
                args.export, Filters(), date.today(),
                lambda reg: lookup_dvla(reg, http, os.environ["DVLA_API_KEY"], cache),
                dvsa.lookup, limit=args.limit)
        except (NotAManheimExport, DvlaAuthError, DvsaAuthError) as error:
            sys.exit(str(error))

    counts = Counter(result.status for result in results)
    print(f"{len(results)} cars in {time.monotonic() - started:.0f}s: "
          + ", ".join(f"{status} {number}" for status, number in sorted(counts.items())))
    for status in ("dropped", "unverified"):
        for result in (r for r in results if r.status == status):
            print(f"  {status:10} {result.car.reg:8} {'; '.join(result.reasons)}")
    scored = sorted((r for r in results if r.status == "scored"), key=lambda r: -r.score)
    print("Top scored:")
    for result in scored[:10]:
        car = result.car
        print(f"  {result.score:3} {car.reg:8} {car.make} {car.model}: "
              f"{'; '.join(result.reasons + result.flags) or 'no issues'}")


if __name__ == "__main__":
    main()
