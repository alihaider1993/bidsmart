from dataclasses import replace

import pytest

from bidsmart.money import default_settings
from bidsmart.ranking import load_money_rules
from bidsmart.settings import Saved, load_settings, save_settings

RULES = load_money_rules()
SAVED = Saved(replace(default_settings(RULES), transport=250, postcode="BA1 1AA"),
              {**RULES["repairs_by_grade"], 3: 350})


def test_saved_settings_come_back_the_same(tmp_path):
    path = tmp_path / "output" / "settings.json"

    save_settings(path, SAVED)

    assert load_settings(path) == SAVED


@pytest.mark.parametrize("content", [None, "", "not json", "{}", "[1, 2]",
                                     '{"settings": {"transport": 1}, "repairs": {}}'])
def test_missing_or_damaged_file_means_no_saved_settings(tmp_path, content):
    path = tmp_path / "settings.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")

    assert load_settings(path) is None
