"""Starts BidSmart and opens it in the web browser: python app.py"""
import os
import sys
import threading
import webbrowser

import httpx

from bidsmart import run
from bidsmart.gcal import GoogleCalendar
from bidsmart.web import App, Listeners

PORT = 8765
PAGE = f"http://127.0.0.1:{PORT}"


def already_running() -> bool:
    try:
        return httpx.get(f"{PAGE}/api/ping", timeout=2, trust_env=False).json() == {"bidsmart": True}
    except (httpx.HTTPError, ValueError):
        return False


def main() -> None:
    if already_running():
        webbrowser.open(PAGE)
        return
    calendar = GoogleCalendar(run.ROOT / "credentials.json", run.ROOT / "output" / "google_token.json")
    app = App(run.ROOT, calendar)
    try:
        listeners = Listeners(app, PORT)
    except OSError:
        sys.exit(f"Another program is using port {PORT}. Restart the computer and try again.")
    print(f"BidSmart is running at {PAGE}", flush=True)
    # In the background, so a slow Google does not delay the page.
    threading.Thread(target=app.picks.sync, daemon=True).start()
    if not os.environ.get("BIDSMART_NO_BROWSER"):
        webbrowser.open(PAGE)
    try:
        listeners.serve()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
