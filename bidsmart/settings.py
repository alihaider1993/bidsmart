"""The money values the customer changed, kept between runs."""
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from bidsmart.money import Settings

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
        return Saved(Settings(**data["settings"]), repairs)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
