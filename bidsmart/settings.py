"""The money values the customer changed, kept between runs."""
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from bidsmart.money import Settings, default_settings
from bidsmart.ranking import load_money_rules

SETTINGS_PATH = Path(__file__).resolve().parent.parent / "output" / "settings.json"


@dataclass(frozen=True)
class Saved:
    settings: Settings
    repairs: dict[int, int]  # amount by grade


def save_settings(path: Path, saved: Saved) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"settings": asdict(saved.settings), "repairs": saved.repairs}, indent=2),
        encoding="utf-8")


def load_settings(path: Path) -> Saved | None:
    """None if nothing is saved or the file cannot be understood."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        repairs = {int(grade): int(amount) for grade, amount in data["repairs"].items()}
        values = dict(data["settings"])
        # Files saved before the limit moved from selling price to max bid.
        if values.pop("max_selling_price", None) is not None:
            values["max_bid_limit"] = default_settings(load_money_rules()).max_bid_limit
        return Saved(Settings(**values), repairs)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
