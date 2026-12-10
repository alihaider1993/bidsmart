# Claude risk notes and advert check: implementation plan

> **For agentic workers:** use superpowers:executing-plans, task by task. Steps use checkboxes.

**Goal:** Claude tells the customer what to inspect on each car, and checks that the AutoTrader adverts behind each price are for the same version of the car.

**Architecture:** Two optional steps beside the existing rules. Risk notes are a LangGraph fan-out over the finished shortlist. The advert check is a plain function called from pricing, because the pricing loop is sequential with an early stop and moving it into the graph would add risk and no benefit. The max bid formula is unchanged.

**Tech stack:** Python 3.12, official `anthropic` SDK (`client.messages.parse` with Pydantic output), LangGraph, pytest.

**Spec:** this file. Agreed with the owner on 2026-12-10: priorities 1 and 2, using Claude, key already in `.env`.

## Global constraints
- Claude never sets a price or a bid. It writes notes and marks adverts as same or different.
- No key, no internet, a refusal or any API error: BidSmart works as it does today and says the note or check is missing.
- Never sent: registration, lot, location, vendor, VAT marker, postcode. Sent: make, model, derivative, engine, body, fuel, gearbox, year, miles, MOT history, advert title/subtitle/year/miles/price.
- Model `claude-haiku-5-5` (owner's choice, 2026-12-10; set in `config/claude.yaml`), effort `low`. Haiku has no server-side refusal fallback: a declined answer is shown as missing.
- Advert text is written by strangers: it is data. Claude can only mark the adverts it was given, by number.
- Answers are cached in `cache/` by a hash of input, model and prompt version, so a re-run costs nothing.
- `ANTHROPIC_API_KEY` is read from `.env`, never printed, committed or packaged. Tests never call the real API.

## Review focus
- Claude marks every advert as different: keep the rule-based price and say so.
- Claude names an advert number that does not exist: ignore it.
- A car with no MOT history: no call, no invented note.
- A note that states something not in the history: the prompt forbids it, and the history stays visible beside it.
- A rejected key mid-run: stop calling after the first, finish the run, show one message.

## Files
| File | Does |
|---|---|
| `config/claude.yaml` | model, effort, parallel calls. The advert check mode (`off`, `compare`, `use`) is the customer's, in Settings |
| `bidsmart/claude.py` | one function that asks Claude for a typed answer, with cache and failure handling |
| `bidsmart/risk.py` | the risk note and the graph that writes them |
| `bidsmart/advert_check.py` | same-version check |

---

### Task 1: Fix engine size matching (a bug, no AI)
Found while planning: `_distance` looks for "1.3" as a whole word, so a "1.33" advert counts as another engine. It changes 2 of today's 40 bids (both were too low).

**Files:** modify `bidsmart/autotrader.py` (`_distance`); test `tests/test_autotrader.py`.

- [ ] Test: a 1.3L car ranks "1.33 VVT-i TR" ahead of "1.6 V-Matic TR" and "1.0 VVT-i TR"; same for "1.25" against 1.2L. Run, expect FAIL.
- [ ] Compare sizes as numbers: same engine when within 0.05 litres.
- [ ] Run all tests, commit.

### Task 2: Asking Claude
**Files:** create `bidsmart/claude.py`, `config/claude.yaml`; test `tests/test_claude.py`; add `anthropic` to `requirements.txt` and `requirements.lock`.

**Produces:** `Claude(cache_dir, client=None, config=None).ask(system: str, user: str, answer: type[BaseModel]) -> BaseModel | None`; `.problem: str | None`.

- [ ] Tests with a fake client: typed answer returned and cached; second call makes no request; refusal and `max_tokens` give `None` and are not cached; rejected key sets `problem` and later calls make no request; no key gives `None`.
- [ ] Implement, using the SDK's typed errors. Check Context7 or the SDK docs for `parse` with `output_config.effort` before writing.
- [ ] Tests pass, commit.

### Task 3: Risk notes
**Files:** create `bidsmart/risk.py`; test `tests/test_risk.py`.

**Produces:** `RiskNote(level: Literal["low", "medium", "high"], summary: str, check: list[str])`; `write_notes(lines: list[Line], claude: Claude) -> dict[str, RiskNote]` (keyed by reg, which stays on this PC).

- [ ] Tests: request holds the MOT history and no registration; no history means no call; one failure does not stop the others; summary is cut at 30 words, `check` at 3 items.
- [ ] Prompt: use only what the history shows; name the years; say what to look at in person; never advise a price.
- [ ] LangGraph fan-out, at most 5 at once. Only the shortlist cars (40).
- [ ] Tests pass, commit.

### Task 4: Advert check
**Files:** create `bidsmart/advert_check.py`; modify `bidsmart/autotrader.py` (`Advert.subtitle`, `summarise(adverts, car, check=None)`, `Price.removed`, `Price.rules_median`), `bidsmart/run.py`; tests `tests/test_advert_check.py`, `tests/test_autotrader.py`.

**Produces:** `check_adverts(car, adverts: list[Advert], claude) -> list[tuple[Advert, str]]` (adverts of another version, each with a reason).

- [ ] Tests: only the adverts already matched on make, model, year and miles are sent; removed ones are not used and are recorded with their reason; all removed keeps the rule price; unknown numbers ignored; fewer than 5 left shows "few similar adverts".
- [ ] Mode `compare`: bids stay rule-based, and the card shows what the price would be with the check. Mode `use`: the checked price is used and the rule price shown beside it. Start in `compare`.
- [ ] Tests pass, commit.

### Task 5: Show it
**Files:** `bidsmart/cards.py`, `bidsmart/latest.py`, `bidsmart/web.py`, `bidsmart/web_static/*`, `bidsmart/output.py`, `bidsmart/settings.py`; matching tests.

- [ ] Card: "Check before bidding" note, marked as written by Claude; removed adverts and reasons under the bid sum.
- [ ] Settings: switch for risk notes; advert check `off` / `compare` / `use`.
- [ ] Excel: "Check before bidding" column. Calendar entry: the note's checks.
- [ ] Screenshots at 375px and 1440px. Tests pass, commit.

### Task 6: Documents and package
- [ ] `.env.example`, `CLAUDE.md`, `AGENTS.md` (replace "No LLM in the tool"), `PLAN.md`, `README.md`, `INSTALL.md`.
- [ ] Clean-install test from the zip (Windows Smart App Control), secret scan, push.

### Task 7: Trial on real cars (spends money: ask first)
- [ ] One run in `compare` mode. Report the measured cost, the added time, and every car whose price would change.
- [ ] Owner reviews 10 notes against the MOT histories and 10 advert removals, then decides whether to switch to `use`.

## Before handover
- Check that DVSA terms allow MOT history to be sent to Anthropic.
- Use a separate API key for ZAK Motors' PC, with a monthly spend limit.
