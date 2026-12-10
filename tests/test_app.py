import threading

import pytest

import app as starter
from bidsmart import settings as store
from bidsmart.money import default_settings
from bidsmart.ranking import load_money_rules
from bidsmart.web import App, Listeners
from tests.test_web import Calendar


class FakeServer:
    made = []

    def __init__(self, app, host, port):
        self.host, self.port, self.open = host, port, True
        self.stopped = threading.Event()
        FakeServer.made.append(self)

    def serve_forever(self):
        self.stopped.wait(5)

    def shutdown(self):
        self.stopped.set()

    def server_close(self):
        self.open = False


def test_the_network_is_only_listened_to_while_a_passcode_is_set(tmp_path):
    FakeServer.made = []
    app = App(tmp_path, Calendar(connected=False))
    listeners = Listeners(app, 8765, make=FakeServer, address=lambda: "192.168.1.20")
    assert [server.host for server in FakeServer.made] == ["127.0.0.1"]

    settings = default_settings(load_money_rules())
    store.save_settings(app.settings_path, settings,
                        {**store.load_options(app.settings_path), "passcode": {"salt": "00", "hash": "x"}})
    listeners.update()
    listeners.update()  # already open: nothing more
    assert [server.host for server in FakeServer.made] == ["127.0.0.1", "192.168.1.20"]

    store.save_settings(app.settings_path, settings,
                        {**store.load_options(app.settings_path), "passcode": None})
    listeners.update()
    assert FakeServer.made[1].open is False


def test_a_second_start_opens_the_page_already_running(monkeypatch):
    opened = []
    monkeypatch.setattr(starter, "already_running", lambda: True)
    monkeypatch.setattr(starter.webbrowser, "open", opened.append)

    starter.main()

    assert opened == [starter.PAGE]


def test_another_program_on_the_port_is_explained(monkeypatch):
    def busy(*args):
        raise OSError("in use")

    monkeypatch.setattr(starter, "already_running", lambda: False)
    monkeypatch.setattr(starter, "Listeners", busy)

    with pytest.raises(SystemExit, match="8765"):
        starter.main()
