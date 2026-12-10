from dataclasses import replace

import pytest

from bidsmart.money import default_settings
from bidsmart.ranking import load_money_rules
from bidsmart.settings import load_options, load_settings, save_settings

SAVED = replace(default_settings(load_money_rules()), transport=250, postcode="BA1 1AA")


def test_saved_settings_come_back_the_same(tmp_path):
    path = tmp_path / "output" / "settings.json"

    save_settings(path, SAVED)

    assert load_settings(path) == SAVED


@pytest.mark.parametrize("content", [None, "", "not json", "{}", "[1, 2]",
                                     '{"settings": {"transport": 1}}'])
def test_missing_or_damaged_file_means_no_saved_settings(tmp_path, content):
    path = tmp_path / "settings.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")

    assert load_settings(path) is None


def test_file_from_an_earlier_version_keeps_the_customers_costs(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(
        '{"settings": {"transport": 250, "preparation": 300, "discount": 0.05, '
        '"max_selling_price": 10000, "postcode": "SL4 4QF"}, "repairs": {"3": 350}}',
        encoding="utf-8")

    saved = load_settings(path)

    assert (saved.transport, saved.max_bid_limit) == (250, 20000)


def test_file_saved_before_the_minimum_bid_keeps_the_customers_costs(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(
        '{"settings": {"transport": 250, "preparation": 300, "discount": 0.05, '
        '"max_bid_limit": 15000, "postcode": "SL4 4QF"}}', encoding="utf-8")

    saved = load_settings(path)

    assert (saved.transport, saved.max_bid_limit, saved.min_bid) == (250, 15000, 1000)


def test_options_start_with_the_usual_filters_and_no_phone_access(tmp_path):
    options = load_options(tmp_path / "settings.json")

    assert (options["min_age"], options["max_miles"], options["email"], options["passcode"]) == (
        6, None, True, None)
    assert (options["risk_notes"], options["advert_check"]) == (True, "compare")


def test_options_are_kept_when_only_the_money_is_saved(tmp_path):
    path = tmp_path / "settings.json"
    save_settings(path, SAVED, {**load_options(path), "max_miles": 90000})

    save_settings(path, SAVED)

    assert (load_options(path)["max_miles"], load_settings(path)) == (90000, SAVED)
