"""Build the zip to install on another computer: python make_package.py"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Only these go in. Keys, exports, results and saved searches can never be added by accident.
INCLUDE = (
    "app.py", "main.py", "setup.bat", "BidSmart.bat", "INSTALL.md", "requirements.lock",
    ".env.example", ".streamlit/config.toml", "bidsmart/*.py", "config/*.yaml",
)


def make_package(root: Path, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for pattern in INCLUDE:
            for path in sorted(root.glob(pattern)):
                data = path.read_bytes()
                if path.suffix == ".bat":  # Windows needs CRLF in batch files
                    data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                archive.writestr(f"BidSmart/{path.relative_to(root).as_posix()}", data)
    return destination


if __name__ == "__main__":
    print("Made", make_package(ROOT, ROOT / "output" / "BidSmart-install.zip"))
