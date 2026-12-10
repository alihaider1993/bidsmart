"""The customer's page: streamlit run app.py"""
import tempfile
from datetime import date
from pathlib import Path

import streamlit as st

from bidsmart import run
from bidsmart import settings as settings_store
from bidsmart.dvla import DvlaAuthError
from bidsmart.dvsa import DvsaAuthError
from bidsmart.filters import Filters
from bidsmart.loader import NotAManheimExport
from bidsmart.money import Settings, default_settings
from bidsmart.output import write_excel
from bidsmart.ranking import load_money_rules, rank
from bidsmart.shortlist import Line, apply_typed_price

RULES = load_money_rules()
DEFAULTS = RULES["shortlist_defaults"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
POUNDS = st.column_config.NumberColumn(format="£%d")


def pounds_box(label: str, value: int, key: str) -> int:
    """A cleared box goes back to its starting amount, so this is never blank."""
    return st.number_input(label, min_value=0, value=value, step=50, key=key)


def sidebar():
    """Filters and money values, starting from what was saved last time.

    Returns the filters, then the money values, or None if the postcode is blank.
    """
    saved = settings_store.load_settings(settings_store.SETTINGS_PATH)
    start = saved.settings if saved else default_settings(RULES)
    repairs = {**RULES["repairs_by_grade"], **(saved.repairs if saved else {})}
    with st.sidebar:
        st.header("Which cars")
        min_age = st.number_input("Youngest age (years)", min_value=0,
                                  value=DEFAULTS["min_age"], key="min_age")
        max_age = st.number_input("Oldest age (years), blank for any", min_value=0,
                                  value=None, key="max_age")
        max_miles = st.number_input("Most miles, blank for any", min_value=0, value=None,
                                    step=5000, key="max_miles")
        include = st.text_input("Only these makes (comma separated)", key="include")
        exclude = st.text_input("Never these makes (comma separated)", key="exclude")
        highest = pounds_box("Highest selling price", start.max_selling_price, "max_selling_price")
        st.header("Your costs")
        transport = pounds_box("Transport", start.transport, "transport")
        preparation = pounds_box("Preparation", start.preparation, "preparation")
        discount = st.number_input(
            "Taken off the AutoTrader price (%)", min_value=0.0, max_value=50.0,
            value=float(start.discount * 100), step=1.0, key="discount")
        repairs = {grade: pounds_box(f"Repairs, grade {grade}", amount, f"repairs_{grade}")
                   for grade, amount in repairs.items()}
        postcode = st.text_input("Your postcode (for AutoTrader)", value=start.postcode,
                                 key="postcode").strip()
    filters = Filters(min_age, max_age, max_miles, _makes(include), _makes(exclude))
    if not postcode:
        return filters, None
    settings = Settings(transport, preparation, discount / 100, highest, postcode)
    return filters, settings_store.Saved(settings, repairs)


def _makes(text: str) -> tuple[str, ...]:
    return tuple(name.strip() for name in text.split(",") if name.strip())


def build_shortlist(upload, filters: Filters, saved, slot) -> None:
    missing = run.missing_keys()
    if missing:
        st.error("These keys are missing from the .env file: " + ", ".join(missing))
        return
    settings_store.save_settings(settings_store.SETTINGS_PATH, saved)
    rules = {**RULES, "repairs_by_grade": saved.repairs}
    bar = slot.progress(0.0, text="Reading the export")

    def checked(done: int, total: int) -> None:
        bar.progress(done / total if total else 1.0, text=f"Checking MOT and DVLA: {done} of {total}")

    def searching(number: int, car) -> None:
        bar.progress(min(number / most_searches, 1.0),
                     text=f"AutoTrader search {number}: {car.make} {car.model} ({car.reg})")

    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            path = Path(folder) / "export.xlsx"
            path.write_bytes(upload.getvalue())
            results = run.check_export(path, filters, date.today(), on_progress=checked)
        ranked, ungraded = (
            rank(results, date.today(), DEFAULTS["older_group_age"], status)
            for status in ("scored", "ungraded"))
        most_searches = 40 + 2 * len(ungraded)
        shortlist, blocked = run.price_cars(ranked, ungraded, saved.settings, rules, searching)
    except (NotAManheimExport, DvlaAuthError, DvsaAuthError) as error:
        bar.empty()
        st.error(str(error))
        return
    bar.empty()
    st.session_state.built = {
        "shortlist": shortlist, "results": results, "blocked": blocked, "file": upload.name}


def car_row(car) -> dict:
    return {"Reg": car.reg, "Make": car.make, "Model": car.model,
            "Gearbox": car.gearbox, "Year": car.reg_date.year, "Miles": car.odometer_miles}


def shortlist_row(line: Line) -> dict:
    car, price, bid = line.result.car, line.price, line.bid
    confidence = None
    if price is not None and price.ok:
        confidence = "Typed in" if not price.matches else "Low" if price.low_confidence else "OK"
    return {
        **car_row(car), "Max bid": bid.max_bid if bid else None,
        "Selling price": bid.selling if bid else None,
        "Price confidence": confidence, "Score": line.result.score,
        "Grade": car.grade or "Not graded", "VAT": car.vat,
        "Lot": car.lot_no, "Location": car.location,
        "Check": "; ".join(line.result.reasons + line.result.flags),
    }


def table(rows: list[dict]) -> None:
    if rows:
        st.dataframe(rows, hide_index=True, placeholder="",
                     column_config={"Max bid": POUNDS, "Selling price": POUNDS})
    else:
        st.caption("None.")


def show(built: dict, saved) -> None:
    shortlist, results = built["shortlist"], built["results"]
    if built["blocked"]:
        st.warning("AutoTrader stopped the searches. Cars not priced are listed below; "
                   "you can type their prices in.")
    st.subheader(f"{len(shortlist.cars)} cars worth bidding on, from {built['file']}")
    lower = DEFAULTS["lower_section_below"]
    st.markdown(f"**Selling under £{lower:,}**")
    table([shortlist_row(line) for line in shortlist.cars if line.bid.selling < lower])
    st.markdown(f"**Selling at £{lower:,} and over**")
    table([shortlist_row(line) for line in shortlist.cars if line.bid.selling >= lower])

    st.subheader(f"Not graded: review before bidding ({len(shortlist.not_graded)})")
    st.caption(f"Manheim gave no grade. Repairs are assumed to be grade "
               f"{RULES['ungraded']['as_grade']}.")
    table([{"Reg": line.result.car.reg, "Note": line.note, **shortlist_row(line)}
           for line in shortlist.not_graded])

    st.subheader("Not shortlisted")
    table([{**car_row(line.result.car), "Why": line.note} for line in shortlist.left_out])
    typed_price_form(built, saved)

    for title, status in (("Could not be checked", "unverified"), ("Dropped", "dropped")):
        rows = [{**car_row(r.car), "Why": "; ".join(r.reasons)}
                for r in results if r.status == status]
        st.subheader(f"{title} ({len(rows)})")
        table(rows)


def typed_price_form(built: dict, saved) -> None:
    shortlist = built["shortlist"]
    lines = shortlist.left_out + shortlist.cars + shortlist.not_graded
    if not lines:
        return
    names = {line.result.car.reg: f"{line.result.car.reg}  {line.result.car.make} "
                                  f"{line.result.car.model}" for line in lines}
    with st.expander("Use your own price for a car"):
        reg = st.selectbox("Car", list(names), format_func=names.get, key="typed_reg")
        price = st.number_input("Price you expect it to be advertised at (£)", min_value=0,
                                value=None, step=100, key="typed_price")
        if st.button("Work out max bid", key="use_price"):
            if not price or saved is None:
                st.error("Enter a price, and your postcode in the left panel.")
                return
            rules = {**RULES, "repairs_by_grade": saved.repairs}
            updated = apply_typed_price(shortlist, reg, price, saved.settings, rules)
            if updated is shortlist:
                st.error("No max bid is possible: this car has no grade or VAT type.")
                return
            built["shortlist"] = updated
            st.rerun()


def download(built: dict) -> None:
    results = built["results"]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        path = Path(folder) / "shortlist.xlsx"
        write_excel(built["shortlist"], [r for r in results if r.status == "unverified"],
                    [r for r in results if r.status == "dropped"], path)
        data = path.read_bytes()
    st.download_button("Download shortlist (Excel)", data,
                       file_name=f"shortlist-{date.today():%Y-%m-%d}.xlsx", mime=XLSX)


st.set_page_config(page_title="BidSmart", layout="wide")
st.title("BidSmart")
st.caption("Max bids are estimates. The VAT working has not yet been confirmed by an accountant.")
filters, saved = sidebar()
upload = st.file_uploader("Manheim search export (.xlsx)", type=["xlsx"])
st.caption("A browser window opens for AutoTrader. Leave it open, and don't change "
           "anything on this page until the run finishes.")
clicked = st.button("Build shortlist", type="primary", key="build")
# Always present, so the page below keeps its place (and open panels stay open).
slot = st.empty()
if clicked:
    st.session_state.pop("built", None)
    if upload is None:
        st.error("Choose a Manheim export first.")
    elif saved is None:
        st.error("Enter your postcode in the left panel.")
    else:
        build_shortlist(upload, filters, saved, slot)
if "built" in st.session_state:
    download(st.session_state.built)
    show(st.session_state.built, saved)
