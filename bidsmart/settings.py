"""The values the customer changed, kept between runs."""
import json
from dataclasses import asdict
from pathlib import Path

from bidsmart.money import Settings, default_settings
from bidsmart.ranking import load_money_rules

SETTINGS_PATH = Path(__file__).resolve().parent.parent / "output" / "settings.json"


def save_settings(path: Path, settings: Settings, options: dict | None = None) -> None:
    """Without options, the ones already saved are kept."""
    options = options if options is not None else load_options(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"settings": asdict(settings), "options": options}, indent=2),
                    encoding="utf-8")


def load_options(path: Path) -> dict:
    """Which cars to look at, email reminders, the phone passcode (None: no phone access)
    and what Claude does: write risk notes, and check adverts (off, compare or use).
    """
    options = {"min_age": load_money_rules()["shortlist_defaults"]["min_age"], "max_age": None,
               "max_miles": None, "include": "", "exclude": "", "email": True, "passcode": None,
               "risk_notes": True, "advert_check": "compare"}
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))["options"]
        options.update({key: value for key, value in saved.items() if key in options})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return options


def load_settings(path: Path) -> Settings | None:
    """None if nothing is saved or the file cannot be understood."""
    try:
        values = dict(json.loads(path.read_text(encoding="utf-8"))["settings"])
        # Files saved before the limit moved from selling price to max bid.
        if values.pop("max_selling_price", None) is not None:
            values["max_bid_limit"] = default_settings(load_money_rules()).max_bid_limit
        # Files saved before there was a minimum bid.
        values.setdefault("min_bid", default_settings(load_money_rules()).min_bid)
        return Settings(**values)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
