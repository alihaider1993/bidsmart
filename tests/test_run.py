import threading

from bidsmart import run
from bidsmart.autotrader import Price
from bidsmart.graph import Result
from bidsmart.money import default_settings
from bidsmart.ranking import load_money_rules
from tests.factories import make_car

RULES = load_money_rules()


def test_browser_work_stays_on_one_other_thread_and_progress_on_ours(monkeypatch):
    browser_threads, progress_threads, searched = set(), set(), []

    class FakeSession:
        blocked = False

        def __init__(self, cache_dir, postcode, check=None, use_check=False):
            pass

        def price(self, car, fresh=False):
            browser_threads.add(threading.current_thread())
            return Price(ok=True, low=7900, median=8000, high=8100, matches=5)

        def __exit__(self, *_):
            browser_threads.add(threading.current_thread())

    def on_search(number, car):
        progress_threads.add(threading.current_thread())
        searched.append((number, car.reg))

    monkeypatch.setattr(run, "PriceSession", FakeSession)
    ranked = [Result(make_car(reg=reg, vat="Margin"), "scored", 100) for reg in ("A", "B")]

    ranked.append(Result(make_car(reg="U", grade=None, vat="Margin"), "ungraded", 100))

    shortlist, blocked = run.price_cars(ranked, default_settings(RULES), RULES, on_search)

    assert (len(shortlist.cars), len(shortlist.not_graded), blocked) == (3, 0, False)
    assert searched == [(1, "A"), (2, "B"), (3, "U")]
    assert len(browser_threads) == 1 and threading.current_thread() not in browser_threads
    assert progress_threads == {threading.current_thread()}


def test_missing_keys_are_named(monkeypatch):
    for name in run.KEYS:
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("DVLA_API_KEY", "")
    monkeypatch.setattr(run, "load_dotenv", lambda path: None)

    assert run.missing_keys() == ["DVLA_API_KEY"]
