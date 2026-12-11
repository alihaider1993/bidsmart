"""Google Calendar: sign in once, then add, change and delete bid reminders.

Needs credentials.json (a "Desktop app" OAuth client) in the BidSmart folder.
"""
import base64
import hashlib
import json
import secrets
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

import httpx

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
SCOPE = "https://www.googleapis.com/auth/calendar.events"
TIME_ZONE = "Europe/London"
UNSET_TIME = "08:00"  # where the entry goes when the sale time is not known


class CalendarError(Exception):
    pass


def event_body(card: dict, sale_time: str, email: bool, warning: dict | None = None) -> dict:
    """The calendar entry for a pick. Reminders: 18:00 the day before, 08:00 on the day."""
    start = datetime.fromisoformat(f"{card['sale']}T{sale_time or UNSET_TIME}")
    morning = start.replace(hour=8, minute=0)
    day_before = morning - timedelta(days=1) + timedelta(hours=10)
    minutes = [int((start - at).total_seconds() // 60) for at in (day_before, morning) if at <= start]
    methods = ("popup", "email") if email else ("popup",)
    summary = f"Bid on {card['reg']}: stop at £{card['max_bid']:,}"
    if warning:
        summary = f"Do not bid on {card['reg']}" if warning["stop"] else f"{summary} (not rechecked)"
    # "Not graded" has a line of its own.
    chips = [text for text, tone in card.get("chips", ()) if tone != "good" and text != "Not graded"]
    miles = f"{card['miles']:,} miles" if card["miles"] is not None else "miles unknown"
    where = ", ".join(part for part in (f"Lot {card['lot']}" if card["lot"] else None, card["place"]) if part)
    checks = (card.get("risk") or {}).get("check")
    lines = [warning["text"] if warning else None,
             f"{card['name']}, {card['year']}, {miles}",
             f"Grade {card['grade']}" if card["grade"] else "Not graded: look at it first",
             where,
             f"MOT expires {card['mot_expiry']}" if card["mot_expiry"] else None,
             f"Warnings: {'; '.join(chips)}" if chips else None,
             f"Check: {'; '.join(checks)}" if checks else None,
             "The price to stop at is an estimate. Check the car before bidding."]
    return {
        "summary": summary if sale_time else f"{summary} (time not set)",
        "description": "\n".join(line for line in lines if line),
        "start": {"dateTime": start.isoformat(), "timeZone": TIME_ZONE},
        "end": {"dateTime": (start + timedelta(minutes=30)).isoformat(), "timeZone": TIME_ZONE},
        "status": "confirmed",
        "reminders": {"useDefault": False, "overrides": [
            {"method": method, "minutes": before} for method in methods for before in minutes]},
    }


class GoogleCalendar:
    def __init__(self, credentials: Path, token: Path, client: httpx.Client | None = None):
        self._credentials, self._token_path = credentials, token
        self._client = client or httpx.Client(timeout=20)
        self._access: tuple[str, float] | None = None
        self._pending: tuple[str, str, str] | None = None  # state, verifier, redirect

    def available(self) -> bool:
        """Whether the supplier's credentials file is there."""
        return self._app() is not None

    def connected(self) -> bool:
        return self.available() and self._refresh_token() is not None

    def sign_in_url(self, redirect_uri: str) -> str:
        app = self._app()
        if app is None:
            raise CalendarError("credentials.json is missing from the BidSmart folder")
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(64)
        self._pending = (state, verifier, redirect_uri)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        return AUTH_URL + "?" + urlencode({
            "client_id": app["client_id"], "redirect_uri": redirect_uri, "response_type": "code",
            "scope": SCOPE, "state": state, "code_challenge": challenge.decode().rstrip("="),
            "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent"})

    def finish_sign_in(self, code: str, state: str) -> None:
        if self._pending is None or not secrets.compare_digest(state, self._pending[0]):
            raise CalendarError("This sign-in was not started here. Try Connect again.")
        _, verifier, redirect_uri = self._pending
        self._pending = None
        reply = self._token_request(
            grant_type="authorization_code", code=code, code_verifier=verifier,
            redirect_uri=redirect_uri)
        if "refresh_token" not in reply:
            raise CalendarError("Google did not give lasting access. Try Connect again.")
        self._token_path.parent.mkdir(parents=True, exist_ok=True)
        self._token_path.write_text(
            json.dumps({"refresh_token": reply["refresh_token"]}), encoding="utf-8")
        self._keep_access(reply)

    def disconnect(self) -> None:
        self._token_path.unlink(missing_ok=True)
        self._access = None

    def save(self, event_id: str | None, body: dict) -> str:
        """Add the entry, or change the one given. Returns its id."""
        if event_id:
            reply = self._call("PUT", f"{EVENTS_URL}/{event_id}", body)
            if reply.status_code not in (404, 410):
                return self._checked(reply).json()["id"]
        return self._checked(self._call("POST", EVENTS_URL, body)).json()["id"]

    def delete(self, event_id: str) -> None:
        reply = self._call("DELETE", f"{EVENTS_URL}/{event_id}")
        if reply.status_code not in (404, 410):  # already gone is fine
            self._checked(reply)

    def _app(self) -> dict | None:
        try:
            app = json.loads(self._credentials.read_text(encoding="utf-8"))["installed"]
            return app if app["client_id"] else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _refresh_token(self) -> str | None:
        try:
            return json.loads(self._token_path.read_text(encoding="utf-8"))["refresh_token"]
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _token_request(self, **fields: str) -> dict:
        app = self._app()
        try:
            reply = self._client.post(TOKEN_URL, data={
                "client_id": app["client_id"], "client_secret": app.get("client_secret", ""),
                **fields})
        except httpx.HTTPError as error:
            raise CalendarError("Google could not be reached") from error
        if reply.status_code == 400 and reply.json().get("error") == "invalid_grant":
            self.disconnect()
            raise CalendarError("Sign in to Google again: the permission has ended")
        return self._checked(reply).json()

    def _keep_access(self, reply: dict) -> None:
        self._access = (reply["access_token"], time.monotonic() + reply["expires_in"] - 60)

    def _call(self, method: str, url: str, body: dict | None = None) -> httpx.Response:
        if self._access is None or time.monotonic() >= self._access[1]:
            refresh = self._refresh_token()
            if refresh is None:
                raise CalendarError("Sign in to Google first")
            self._keep_access(self._token_request(grant_type="refresh_token", refresh_token=refresh))
        try:
            return self._client.request(
                method, url, json=body, headers={"Authorization": f"Bearer {self._access[0]}"})
        except httpx.HTTPError as error:
            raise CalendarError("Google could not be reached") from error

    def _checked(self, reply: httpx.Response) -> httpx.Response:
        if reply.is_success:
            return reply
        raise CalendarError(f"Google refused the request (HTTP {reply.status_code})")
