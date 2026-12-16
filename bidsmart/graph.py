"""The pipeline: load the export, filter it, then check and score each car in parallel."""
import operator
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from bidsmart.dvla import DvlaAuthError, DvlaResult
from bidsmart.dvsa import DvsaAuthError, DvsaResult, MotTest
from bidsmart.filters import Filters, carry_warnings, exclusion_reason, repeat_listings
from bidsmart.loader import NotAnExport, load_export
from bidsmart.models import Car
from bidsmart.scorer import load_rules, score_car, use_mot_mileage


@dataclass(frozen=True)
class Result:
    car: Car
    status: Literal["filtered", "scored", "ungraded", "dropped", "unverified"]
    score: int | None = None
    reasons: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    mot: tuple[MotTest, ...] = ()  # MOT history, oldest first


class State(TypedDict):
    to_check: list[tuple[int, Car]]
    # (row number, result), added to by every parallel check
    results: Annotated[list[tuple[int, Result]], operator.add]


class CheckState(TypedDict):
    position: int
    car: Car


def run_pipeline(
    path: Path | list[Path],
    filters: Filters,
    today: date,
    dvla: Callable[[str], DvlaResult],
    dvsa: Callable[[str], DvsaResult],
    max_concurrency: int = 10,
    limit: int | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> list[Result]:
    """One result for every car in the export, in the export's order.

    Given several files, they are read one after another as a single export.

    on_progress(checked, to check) is called on the caller's thread.
    """
    rules = load_rules()

    def load(state: State) -> dict:
        to_check, filtered = [], []
        paths = path if isinstance(path, list) else [path]
        listed = [car for each in paths for car in load_export(each, today)][:limit]
        if len({car.auction for car in listed}) > 1:
            raise NotAnExport("Upload Manheim files or BCA files, not both together.")
        listed = carry_warnings(listed)
        repeats = repeat_listings(listed, today)
        for position, car in enumerate(listed):
            reason = repeats.get(position) or exclusion_reason(car, filters, today)
            if reason:
                filtered.append((position, Result(car, "filtered", reasons=[reason])))
            else:
                to_check.append((position, car))
        return {"to_check": to_check, "results": filtered}

    def fan_out(state: State) -> list[Send] | str:
        sends = [Send("check", {"position": position, "car": car})
                 for position, car in state["to_check"]]
        return sends or END

    def check(state: CheckState) -> dict:
        car = state["car"]
        registration = _safely(dvla, car.reg, DvlaResult, "DVLA check failed")
        history = _safely(dvsa, car.reg, DvsaResult, "MOT history check failed")
        car, notes = use_mot_mileage(car, registration, history)
        assessment = score_car(car, registration, history, today, rules)
        # DVLA is taken as right: where it disagrees (and is flagged), show its colour.
        if registration.colour and car.colour and registration.colour not in car.colour:
            car = replace(car, colour=registration.colour)
        result = Result(car, assessment.status, assessment.score,
                        assessment.reasons, notes + assessment.flags, history.tests)
        return {"results": [(state["position"], result)]}

    builder = StateGraph(State)
    builder.add_node("load", load)
    builder.add_node("check", check)
    builder.add_edge(START, "load")
    builder.add_conditional_edges("load", fan_out, ["check", END])
    builder.add_edge("check", END)

    results, done, total = [], 0, 0
    for step in builder.compile().stream(
        {"to_check": [], "results": []}, {"max_concurrency": max_concurrency},
        stream_mode="updates",
    ):
        for node, update in step.items():
            results += update["results"]
            if node == "load":
                total = len(update["to_check"])
            else:
                done += 1
            if on_progress:
                on_progress(done, total)
    return [result for _, result in sorted(results, key=lambda item: item[0])]


def _safely(lookup: Callable, reg: str, failed: type, message: str):
    """One car's lookup error must not end the run; a rejected key must."""
    try:
        return lookup(reg)
    except (DvlaAuthError, DvsaAuthError):
        raise
    except Exception as error:
        return failed(ok=False, error=f"{message} ({type(error).__name__})")
