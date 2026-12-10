import zipfile
from pathlib import Path

from make_package import make_package

ROOT = Path(__file__).resolve().parent.parent


def fake_project(tmp_path):
    for name in (
        "app.py", "main.py", "setup.bat", "BidSmart.bat", "INSTALL.md", "requirements.lock",
        ".env.example", "bidsmart/run.py", "bidsmart/web_static/logo.png", "config/money.yaml",
        # must never be packaged
        ".env", ".env.backup", "credentials.json", "output/google_token.json", "data/cars.xlsx", "cache/x.json",
        "output/settings.json", "tests/test_x.py", ".git/config", "bidsmart/__pycache__/run.pyc",
        "config/private.txt", "PLAN.md",
    ):
        path = tmp_path / "project" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("line one\nline two\n", encoding="utf-8")
    return tmp_path / "project"


def packaged(tmp_path, root):
    with zipfile.ZipFile(make_package(root, tmp_path / "BidSmart-install.zip")) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_package_holds_only_what_the_tool_needs_to_run(tmp_path):
    files = packaged(tmp_path, fake_project(tmp_path))

    assert sorted(files) == sorted(f"BidSmart/{name}" for name in (
        "app.py", "main.py", "setup.bat", "BidSmart.bat", "INSTALL.md", "requirements.lock",
        ".env.example", "bidsmart/run.py", "bidsmart/web_static/logo.png", "config/money.yaml"))


def test_batch_files_get_windows_line_endings(tmp_path):
    files = packaged(tmp_path, fake_project(tmp_path))

    assert files["BidSmart/setup.bat"].count(b"\r\n") == 2
    assert b"\r\r" not in files["BidSmart/setup.bat"]


def test_real_project_has_every_file_the_package_expects(tmp_path):
    files = packaged(tmp_path, ROOT)

    for name in ("setup.bat", "BidSmart.bat", "INSTALL.md", "requirements.lock",
                 "bidsmart/run.py", "config/autotrader.yaml",
                 "app.py", "bidsmart/web_static/index.html", "bidsmart/web_static/app.js"):
        assert f"BidSmart/{name}" in files


def test_lock_file_pins_every_requirement():
    def pins(name):
        lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
        return {line for line in lines if line and not line.startswith("#")}

    assert pins("requirements.txt") <= pins("requirements.lock")
    assert all("==" in line for line in pins("requirements.lock"))
