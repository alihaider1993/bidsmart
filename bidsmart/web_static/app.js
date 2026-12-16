"use strict";

const app = document.getElementById("app");
const MAX_FILES = 4;
const ui = { view: "files", session: null, search: "", sort: "best", filters: new Set(), open: new Set(), error: "", saved: false, confirmClear: false, confirmDelete: false };
let data = null;
let timer = null;

const esc = (value) => String(value ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const gbp = (n) => "£" + Math.round(n).toLocaleString("en-GB");
const day = (iso) => { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d); };
const shortDay = (iso) => day(iso).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
const longDay = (iso) => day(iso).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
const daysAway = (iso) => Math.round((day(iso) - new Date().setHours(0, 0, 0, 0)) / 864e5);
const away = (iso) => {
  const n = daysAway(iso);
  return n < 0 ? "Sale passed" : n === 0 ? "Today" : n === 1 ? "Tomorrow" : `In ${n} days`;
};

const FILTERS = {
  cheap: ["Under £5,000", (c) => c.cheaper],
  graded: ["Graded only", (c) => c.grade !== null],
  automatic: ["Automatic", (c) => c.gearbox === "Automatic"],
  miles: ["Under 80,000 miles", (c) => c.miles !== null && c.miles < 80000],
};
const lotNumber = (c) => parseInt(c.lot, 10) || Infinity;
const SORTS = {
  best: ["Best first", () => 0],
  lot: ["Lot number", (a, b) => lotNumber(a) - lotNumber(b) || 0],
  bid: ["Highest bid", (a, b) => b.max_bid - a.max_bid],
  miles: ["Fewest miles", (a, b) => (a.miles ?? Infinity) - (b.miles ?? Infinity) || 0],
};

async function call(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "X-BidSmart": "1" },
    body: body instanceof Blob ? body : JSON.stringify(body),
  };
  let reply;
  try {
    reply = await fetch(path, options);
  } catch {
    throw new Error("BidSmart is not running. Start it on the office computer, then reload this page.");
  }
  const answer = await reply.json().catch(() => ({}));
  if (!reply.ok) {
    const error = new Error(answer.error || "Something went wrong.");
    error.status = reply.status;
    throw error;
  }
  return answer;
}

async function load() {
  clearTimeout(timer);
  const wasRunning = data?.job.running;
  try {
    const fresh = await call(ui.session ? `/api/state?session=${encodeURIComponent(ui.session)}` : "/api/state");
    const first = data === null;
    data = fresh;
    // A file that has just been checked opens on its own.
    if (wasRunning && !fresh.job.running && fresh.job.session && !fresh.job.error) {
      Object.assign(ui, { view: "files", session: fresh.job.session, search: "" });
      ui.filters.clear();
      return load();
    }
    // Redrawing would wipe a half-typed form, so only the notices move on.
    const typing = ui.view === "settings" || app.contains(document.activeElement) && document.activeElement.matches("input");
    if (first || (!data.job.running && (!typing || wasRunning))) draw();
    else chrome();
    if (data.job.running) timer = setTimeout(load, 1000);
  } catch (error) {
    if (error.status === 401) return login();
    if (error.status === 404 && ui.session) {  // the upload was deleted or is no longer kept
      ui.session = null;
      ui.error = error.message;
      return load();
    }
    data = null;
    app.innerHTML = `<div class="notice bad" role="alert">${esc(error.message)}</div>`;
  }
}

/** Send a change, then show what the computer now holds. */
async function act(path, body) {
  ui.error = "";
  try {
    const answer = await call(path, body);
    await load();
    if (data) draw();
    return answer;
  } catch (error) {
    if (error.status === 401) return login();
    ui.error = error.message;
    chrome();
    scrollTo(0, 0);
  }
}

function login(message = "") {
  data = null;
  document.getElementById("nav").hidden = true;
  document.getElementById("upload").hidden = true;
  document.getElementById("bar").hidden = true;
  document.getElementById("notices").innerHTML = "";
  app.innerHTML = `<form class="login" id="login"><h1>Enter the passcode</h1>
    <p class="sub">It is set in Settings on the BidSmart computer.</p>
    <label>Passcode<input type="password" name="passcode" required autocomplete="current-password"></label>
    <button class="main">Open BidSmart</button>
    <p class="why" role="alert">${esc(message)}</p></form>`;
}

const pickedRegs = () => new Set(data.picks.map((p) => p.card.reg));
const stopped = (p) => Boolean(p.warning?.stop);
const toBid = () => data.picks.filter((p) => !stopped(p));
const total = () => toBid().reduce((sum, p) => sum + p.card.max_bid, 0);

function pickButton(c) {
  const on = pickedRegs().has(c.reg);
  return `<button type="button" class="${on ? "on" : ""}" aria-pressed="${on}" data-pick="${esc(c.reg)}" data-focus="pick-${esc(c.reg)}">${on ? "In My Picks" : "Add to My Picks"}</button>`;
}

function priceForm(c) {
  return `<form class="price" data-price="${esc(c.reg)}">
    <label>Your own advert price (£)<input type="number" name="price" min="1" step="1" required data-focus="price-${esc(c.reg)}"></label>
    <button>Work out max bid</button></form>`;
}

function riskNote(risk) {
  if (!risk) return "";
  const levels = { high: "High risk", medium: "Some risk", low: "Low risk" };
  return `<div class="risk ${esc(risk.level)}"><strong>Check before bidding · ${levels[risk.level]}</strong>
    <p>${esc(risk.summary)}</p>
    ${risk.check.length ? `<ul>${risk.check.map((item) => `<li>${esc(item)}</li>`).join("")}</ul>` : ""}
    <small>Written by Claude (AI) from the MOT history. It can be wrong.</small></div>`;
}

function removedAdverts(c) {
  if (!c.removed.length) return "";
  const effect = {
    used: "left out of the price",
    compared: "still in the price while you compare",
    "too few": "still in the price: too few other adverts to price from",
  }[c.removed_state];
  return `<p><strong>Adverts Claude says are another version</strong> (${effect}):</p>
    <ul>${c.removed.map(([title, price, why]) => `<li>${esc(title)}, ${gbp(price)}: ${esc(why)}</li>`).join("")}</ul>`;
}

function card(c, { why = false, priceable = true } = {}) {
  priceable = priceable && !c.passed;
  const miles = c.miles === null ? "Miles unknown" : `${c.miles.toLocaleString("en-GB")} miles`;
  const facts = [c.year, miles, c.gearbox, c.keepers === null ? null : `${c.keepers} keeper${c.keepers === 1 ? "" : "s"}`];
  const sale = c.sale ? `Sale ${shortDay(c.sale)} (${away(c.sale).toLowerCase()})` : "Sale date not announced";
  const place = [c.lot ? `Lot ${c.lot}` : null, c.place].filter(Boolean).join(", ");
  const key = `car-${c.reg}`;
  const sum = c.sum.length ? `<dl>${c.sum.map(([label, amount]) =>
    `<dt>${esc(label)}</dt><dd>${amount < 0 ? "−" : ""}${gbp(Math.abs(amount))}</dd>`).join("")}
    <dt class="total">Bid up to</dt><dd class="total">${gbp(c.max_bid)}</dd></dl>` : "";
  return `<article class="car ${pickedRegs().has(c.reg) ? "picked" : ""} ${c.passed ? "passed" : ""}">
    <div class="top"><div><span class="plate">${esc(c.reg)}</span><h2>${esc(c.name)}</h2></div>
      ${c.max_bid ? `<div class="bid">Bid up to<b>${gbp(c.max_bid)}</b>sells ${gbp(c.sell)}</div>` : ""}</div>
    <div class="meta">${esc(facts.filter(Boolean).join(" · "))}<br>${esc([sale, place].filter(Boolean).join(" · "))}</div>
    ${why && c.note ? `<p class="why">${esc(c.note)}</p>` : ""}
    ${auctionChip(c.auction || "Manheim")}${c.passed ? '<span class="chip bad">Sale passed</span>' : ""}${c.chips.map(([text, tone]) => `<span class="chip ${esc(tone)}">${esc(text)}</span>`).join("")}
    ${riskNote(c.risk)}
    <details data-key="${esc(key)}" ${ui.open.has(key) ? "open" : ""}><summary data-focus="${esc(key)}">MOT history and bid sum</summary>
      ${c.derivative ? `<p>${esc(c.derivative)}${c.colour ? `, ${esc(c.colour)}` : ""}</p>` : ""}
      <p><strong>MOT expires:</strong> ${esc(c.mot_expiry || "Not known")}</p>
      <p><strong>Fails:</strong> ${esc(c.fails || "None")}</p>
      <p><strong>Advisories:</strong> ${esc(c.advisories || "None")}</p>
      <p><strong>VAT:</strong> ${esc(c.vat || "Not given")} · <strong>Score:</strong> ${esc(c.score ?? "None")}</p>
      ${sum}${removedAdverts(c)}${priceable ? priceForm(c) : ""}</details>
    ${c.max_bid && (!c.passed || pickedRegs().has(c.reg)) ? pickButton(c) : ""}</article>`;
}

function matches(c) {
  const words = ui.search.trim().toLowerCase().replace(/\s+/g, " ");
  const text = `${c.reg} ${c.name} ${c.derivative || ""}`.toLowerCase();
  return !words || text.includes(words) || c.reg.toLowerCase().includes(words.replace(/ /g, ""));
}

function results() {
  const list = data.cars.filter((c) => matches(c) && [...ui.filters].every((f) => FILTERS[f][1](c)))
    .sort(SORTS[ui.sort][1]);
  const section = (title, cars) => cars.length
    ? `<h3>${title} (${cars.length})</h3><div class="grid">${cars.map((c) => card(c)).join("")}</div>` : "";
  const lower = gbp(data.lower);
  let html = section(`Selling under ${lower}`, list.filter((c) => c.cheaper))
    + section(`Selling at ${lower} and over`, list.filter((c) => !c.cheaper));
  if (!html) html = `<p class="sub">${data.cars.length ? "No cars match. Clear the search or a filter." : "No cars are worth bidding on in this file."}</p>`;
  // The other cars follow the search, so a reg can always be found.
  for (const group of data.others) {
    const cars = group.cars.filter(matches);
    if (!cars.length) continue;
    const key = `group-${group.title}`;
    const priceable = group.title.startsWith("No grade") || group.title.startsWith("Left off");
    const open = ui.open.has(key) || ui.search.trim() !== "";
    html += `<details class="group" data-key="${esc(key)}" ${open ? "open" : ""}>
      <summary data-focus="${esc(key)}">${esc(group.title)} (${cars.length})</summary>
      <div class="grid">${cars.map((c) => card(c, { why: true, priceable })).join("")}</div></details>`;
  }
  return html;
}

const uploadedAt = (iso) => `${shortDay(iso.slice(0, 10))}, ${iso.slice(11, 16)}`;
const priceAge = (iso) => {
  const n = -daysAway(iso.slice(0, 10));
  return n <= 0 ? "prices from today" : n === 1 ? "prices 1 day old" : `prices ${n} days old`;
};
const SALES = { ahead: ["Sales ahead", "good"], some: ["Some sales passed", "warn"], past: ["All sales passed", "bad"], undated: ["No sale dates", ""] };
const saleRange = (f) => !f.first_sale ? "No sale dates"
  : f.first_sale === f.last_sale ? shortDay(f.first_sale) : `${shortDay(f.first_sale)} – ${shortDay(f.last_sale)}`;
const fileName = (f) => f.files.join(" + ");
// Cars and uploads saved before BCA files were read have no auction: they are Manheim.
const auctionChip = (...names) => names.length ? `<span class="chip auction">${esc(names.join(" and "))}</span>` : "";

function filesView() {
  if (!data.files.length) {
    return `<h1>Uploaded files</h1><p class="sub">${data.local
      ? `Upload a Manheim or BCA export (.xlsx) to see which cars are worth bidding on. You can choose up to ${MAX_FILES} files from the same auction at once: they are checked together as one upload.`
      : "Nothing uploaded yet. Upload the auction file on the office computer."}</p>`;
  }
  const days = [...new Set(data.files.map((f) => f.uploaded.slice(0, 10)))];
  return `<h1>Uploaded files</h1>
    <p class="sub">Every Manheim and BCA file you have uploaded, newest first. Open one to see the cars it shortlisted. Uploads are kept for 90 days. Deleting one keeps its cars in My Picks.</p>
    ${days.map((d) => `<h3>${esc(longDay(d))}</h3>${data.files.filter((f) => f.uploaded.startsWith(d)).map((f) => {
      const [text, tone] = SALES[f.state];
      return `<div class="file ${f.state === "past" ? "passed" : ""}"><div><h2>${esc(fileName(f))}</h2>
        <p class="sub">Uploaded ${esc(uploadedAt(f.uploaded))} · ${f.read} cars read · <b>${f.shortlisted} shortlisted</b></p>
        <p class="sub">${esc(saleRange(f))} · ${esc(priceAge(f.uploaded))}</p>
        ${auctionChip(...f.auctions)}<span class="chip ${tone}">${text}</span></div>
        <div class="buttons"><button type="button" class="main" data-open="${esc(f.id)}" data-focus="open-${esc(f.id)}" aria-label="Open ${esc(fileName(f))}">Open</button>
        ${data.local ? deleteButton(f) : ""}</div></div>`;
    }).join("")}`).join("")}`;
}

// Asked twice: ui.confirmDelete names the upload waiting for the second press.
function deleteButton(f) {
  const label = ui.confirmDelete === f.id ? "Yes, delete" : "Delete";
  return `<button type="button" data-delete="${esc(f.id)}" data-focus="delete-${esc(f.id)}" aria-label="${label} ${esc(fileName(f))}">${label}</button>`;
}

function sessionView() {
  const f = data.session;
  const about = f
    ? `Uploaded ${uploadedAt(f.uploaded)} · ${f.read} cars read · ${data.cars.length} worth bidding on · ${priceAge(f.uploaded)}`
    : `${data.cars.length} worth bidding on.`;
  return `<button type="button" class="back" data-view="files" data-focus="back">← All files</button>
    <h1>${esc(data.file)}</h1>
    <p class="sub">${f ? auctionChip(...f.auctions) : ""}${esc(about)}</p>
    <div class="tools">
      <input type="search" id="search" placeholder="Search reg or model" aria-label="Search reg or model" value="${esc(ui.search)}">
      <select id="sort" aria-label="Sort by" data-focus="sort">${Object.entries(SORTS).map(([key, [label]]) =>
        `<option value="${key}" ${key === ui.sort ? "selected" : ""}>${label}</option>`).join("")}</select>
      ${Object.entries(FILTERS).map(([key, [label]]) =>
        `<button type="button" class="${ui.filters.has(key) ? "on" : ""}" aria-pressed="${ui.filters.has(key)}" data-filter="${key}" data-focus="filter-${key}">${label}</button>`).join("")}
      <a class="button" href="/api/excel?session=${encodeURIComponent(ui.session)}" download>Download Excel</a>
    </div>
    <div id="results">${results()}</div>
    ${data.local ? `<div class="actions"><button type="button" data-delete="${esc(ui.session)}" data-focus="delete">${ui.confirmDelete === ui.session ? "Yes, delete this upload" : "Delete this upload"}</button></div>` : ""}`;
}

function calendarLine() {
  const { available, connected, error } = data.calendar;
  if (connected) {
    return `<p><strong>Google Calendar is connected.</strong> Reminders: 6pm the day before and 8am on the sale day.</p>
      ${error ? `<p class="why">Not all entries are up to date: ${esc(error)}. <button type="button" data-sync data-focus="sync">Try again</button></p>` : ""}`;
  }
  return `<p><strong>No reminders yet.</strong> Your picks are saved, but Google Calendar is not connected.${
    data.local && available ? ' <button type="button" data-view="settings">Connect it in Settings</button>' : ""}</p>
    ${error ? `<p class="why">${esc(error)}</p>` : ""}`;
}

function pickRow(pick) {
  const c = pick.card;
  const place = [c.lot ? `Lot ${c.lot}` : null, c.place, c.grade === null ? "Not graded" : null].filter(Boolean).join(" · ");
  const calendar = !data.calendar.connected ? "" : pick.in_calendar ? "In your calendar"
    : c.sale ? "Not in your calendar yet" : "No sale date, so no calendar entry";
  return `<div class="row"><div><span class="plate">${esc(c.reg)}</span> ${auctionChip(c.auction || "Manheim")}<br>${esc(c.name)}
      <p class="sub">${esc([place, calendar].filter(Boolean).join(" · "))}</p>
      ${pick.warning ? `<p class="why">${esc(pick.warning.text)}</p>` : ""}</div>
    <div>${c.sale ? `<label>Sale time<input type="time" value="${esc(pick.time)}" data-time="${esc(c.reg)}" data-focus="time-${esc(c.reg)}"></label>` : ""}</div>
    <div class="bid">${stopped(pick) ? "<b>Do not bid</b>" : `Stop at<b>${gbp(c.max_bid)}</b>`}</div>
    <button type="button" data-remove="${esc(c.reg)}" aria-label="Remove ${esc(c.reg)}">Remove</button></div>`;
}

function picksView() {
  if (!data.picks.length) {
    return `<h1>My Picks</h1><p class="sub">Nothing picked yet. Open an uploaded file and add the ones you want to bid on.</p>`;
  }
  const days = [...new Set(data.picks.map((p) => p.card.sale))];
  return `<h1>My Picks</h1><p class="sub">Grouped by sale day, soonest first.</p>
    <div class="box totals"><div><b>${toBid().length}</b><span>${toBid().length === 1 ? "car" : "cars"} to bid on</span></div>
      <div><b>${gbp(total())}</b><span>total if you won every one at the max bid</span></div></div>
    <div class="box">${calendarLine()}<p class="sub">The auction's file gives the sale day, not the time. Type the time if you know it.</p></div>
    ${days.map((d) => `<h3>${d ? esc(longDay(d)) : "Sale date not announced"}${
      d ? `<span class="when ${daysAway(d) <= 1 ? "soon" : ""}">${away(d)}</span>` : ""}</h3>
      ${data.picks.filter((p) => p.card.sale === d).map(pickRow).join("")}`).join("")}
    <div class="actions"><a class="button main" href="/api/picks.xlsx" download>Download My Picks</a>
      <button type="button" data-clear data-focus="clear">${ui.confirmClear ? "Yes, remove all my picks" : "Clear all"}</button></div>`;
}

function settingsView() {
  const s = data.settings;
  const number = (name, label, value, step = 1) =>
    `<label>${label}<input type="number" name="${name}" min="0" step="${step}" value="${esc(value ?? "")}"></label>`;
  const { available, connected } = data.calendar;
  const google = connected
    ? `<p>Connected. <button type="button" data-google="disconnect">Disconnect</button></p>`
    : available
      ? `<p>Not connected. <button type="button" class="main" data-google="connect">Connect Google Calendar</button></p>`
      : `<p>Not set up yet: your supplier needs to add the file <strong>credentials.json</strong> to the BidSmart folder.</p>`;
  const address = s.phone_address ? `http://${s.phone_address}:${location.port}` : null;
  return `<h1>Settings</h1><p class="sub">Car and cost changes apply to the next file you upload.</p>
  <form class="settings" id="settings">
    <fieldset><legend>Which cars</legend><div class="fields">
      ${number("min_age", "Youngest age (years)", s.min_age)}
      ${number("max_age", "Oldest age (years), blank for any", s.max_age)}
      ${number("max_miles", "Most miles, blank for any", s.max_miles)}
      ${number("max_bid_limit", "Highest max bid (£)", s.max_bid_limit)}
      ${number("min_bid", "Lowest max bid (£)", s.min_bid)}
      <label>Only these makes (comma separated)<input name="include" value="${esc(s.include)}"></label>
      <label>Never these makes (comma separated)<input name="exclude" value="${esc(s.exclude)}"></label>
    </div></fieldset>
    <fieldset><legend>Your costs</legend><div class="fields">
      ${number("transport", "Transport (£)", s.transport)}
      ${number("preparation", "Preparation (£)", s.preparation)}
      ${number("discount", "Taken off the AutoTrader price (%)", s.discount, "any")}
      <label>Your postcode (for AutoTrader)<input name="postcode" value="${esc(s.postcode)}" required></label>
    </div></fieldset>
    <fieldset><legend>Google Calendar</legend>${google}
      <p><label><input type="checkbox" name="email" ${s.email ? "checked" : ""}> Email the reminders too</label></p></fieldset>
    <fieldset><legend>Phone</legend>
      <p>${s.phone_on
        ? `Phone access is on. On the office Wi-Fi, open <strong>${esc(address || "this computer's address")}</strong> on the phone.`
        : "Phone access is off. Set a passcode to use BidSmart on a phone on the office Wi-Fi."}</p>
      <div class="fields"><label>${s.phone_on ? "New passcode, blank to keep it" : "Passcode, at least 6 characters"}<input type="password" name="passcode" minlength="6" autocomplete="new-password"></label></div>
      ${s.phone_on ? '<p><label><input type="checkbox" name="phone_off"> Switch phone access off</label></p>' : ""}</fieldset>
    <fieldset><legend>Claude (AI)</legend>
      <p><label><input type="checkbox" name="risk_notes" ${s.risk_notes ? "checked" : ""}> Write what to check on each shortlisted car, from its MOT history</label></p>
      <div class="fields"><label>Check that AutoTrader adverts are the same version of the car<select name="advert_check">${
        [["off", "Off"], ["compare", "Compare only"], ["use", "Use for bids"]]
          .map(([value, label]) => `<option value="${value}" ${value === s.advert_check ? "selected" : ""}>${label}</option>`).join("")}</select></label></div>
      <p class="sub">Compare only: bids stay as they are, and a car shows what Claude would bid. Use for bids: Claude leaves out adverts for other versions, which can raise or lower a bid, as long as at least 3 adverts are left.</p>
      <p class="sub">Sent to Anthropic: the car's description, age, miles and MOT history, and advert wording. Never the registration, lot or your postcode.</p></fieldset>
    <button class="main">Save settings</button> <span role="status">${ui.saved ? "Saved." : ""}</span>
  </form>`;
}

const inSession = () => ui.view === "files" && Boolean(ui.session);

/** The parts around the screen: tabs, notices and the bar of picks. */
function chrome() {
  if (!data) return;
  document.getElementById("nav").hidden = false;
  document.getElementById("settings-tab").hidden = !data.local;
  document.getElementById("upload").hidden = !data.local;
  document.getElementById("file").disabled = data.job.running;
  document.getElementById("picks-tab").textContent = `My Picks (${data.picks.length})`;
  document.querySelectorAll("nav button").forEach((button) => {
    const current = button.dataset.view === ui.view;
    button.classList.toggle("on", current);
    button.toggleAttribute("aria-current", current);
  });
  const notices = [];
  if (data.job.running) notices.push(["busy", `${data.job.message}. A second window opens for AutoTrader: leave it alone until this finishes.`]);
  if (ui.error) notices.push(["bad", ui.error]);
  if (data.job.error) notices.push(["bad", data.job.error]);
  if (data.blocked && inSession()) notices.push(["", "AutoTrader stopped the searches. Cars it did not price are under “Left off the list”; you can type their prices in."]);
  if (data.picks_problem) notices.push(["bad", data.picks_problem]);
  if (data.claude_problem && inSession()) notices.push(["", data.claude_problem]);
  document.getElementById("notices").innerHTML = notices.map(([tone, text]) =>
    `<div class="notice ${tone}" ${tone === "bad" ? 'role="alert"' : ""}>${esc(text)}</div>`).join("");
  const bar = document.getElementById("bar");
  bar.hidden = !data.picks.length || !inSession();
  bar.innerHTML = `<span>${toBid().length} to bid on · ${gbp(total())}</span><button type="button" data-view="picks">View My Picks</button>`;
}

function draw() {
  const focused = document.activeElement?.dataset?.focus;
  if (ui.view === "settings" && !data.local) ui.view = "files";
  app.innerHTML = { files: () => ui.session ? sessionView() : filesView(), picks: picksView, settings: settingsView }[ui.view]();
  chrome();
  if (focused) app.querySelector(`[data-focus="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
}

document.addEventListener("click", async (event) => {
  const target = event.target.closest("[data-view],[data-open],[data-delete],[data-filter],[data-pick],[data-remove],[data-clear],[data-sync],[data-google]");
  if (!target || !data) return;
  const set = target.dataset;
  if (!("clear" in set)) ui.confirmClear = false;
  if (!("delete" in set)) ui.confirmDelete = false;
  if (set.open) {
    Object.assign(ui, { view: "files", session: set.open, search: "", error: "" });
    ui.filters.clear();
    await load();
    scrollTo(0, 0);
  } else if ("delete" in set) {
    // Asked twice, in the page: no pop-up.
    const session = set.delete;
    if (ui.confirmDelete !== session) { ui.confirmDelete = session; draw(); return; }
    Object.assign(ui, { session: null, confirmDelete: false });
    await act("/api/session/delete", { session });
    scrollTo(0, 0);
  } else if (set.view) {
    ui.view = set.view;
    if (set.view === "files") ui.session = null;
    ui.error = "";
    ui.saved = false;
    draw();
    scrollTo(0, 0);
  } else if (set.filter) {
    ui.filters.has(set.filter) ? ui.filters.delete(set.filter) : ui.filters.add(set.filter);
    draw();
  } else if (set.pick) {
    act(pickedRegs().has(set.pick) ? "/api/unpick" : "/api/pick", { reg: set.pick, session: ui.session });
  } else if (set.remove) {
    act("/api/unpick", { reg: set.remove });
  } else if ("clear" in set) {
    // Asked twice, in the page: no pop-up.
    if (!ui.confirmClear) { ui.confirmClear = true; draw(); return; }
    ui.confirmClear = false;
    act("/api/clear", {});
  } else if ("sync" in set) {
    act("/api/sync", {});
  } else if (set.google === "connect") {
    const answer = await act("/api/google/connect", {});
    if (answer?.url) location.assign(answer.url);
  } else if (set.google === "disconnect") {
    act("/api/google/disconnect", {});
  }
});

document.addEventListener("input", (event) => {
  if (event.target.id !== "search") return;
  ui.search = event.target.value;
  document.getElementById("results").innerHTML = results();
});

document.addEventListener("change", async (event) => {
  const target = event.target;
  if (target.id === "sort") {
    ui.sort = target.value;
    document.getElementById("results").innerHTML = results();
  } else if (target.id === "file" && target.files.length) {
    const files = [...target.files];
    target.value = "";
    if (files.length > MAX_FILES) {
      ui.error = `Choose no more than ${MAX_FILES} files at once.`;
      chrome();
      return;
    }
    Object.assign(ui, { view: "files", session: null });
    const query = files.map((file) => `name=${encodeURIComponent(file.name)}&size=${file.size}`).join("&");
    await act(`/api/upload?${query}`, new Blob(files));
  }
});

// A time box reports a change after each digit typed, so the time is saved when
// the box is left, or on Enter.
function saveTime(box) {
  if (!box.dataset?.time || !data || !box.isConnected) return;
  const pick = data.picks.find((p) => p.card.reg === box.dataset.time);
  if (pick && box.value !== pick.time) act("/api/time", { reg: box.dataset.time, time: box.value });
}
document.addEventListener("focusout", (event) => saveTime(event.target));
document.addEventListener("keydown", (event) => { if (event.key === "Enter") saveTime(event.target); });

// What the customer opened stays open when the screen is redrawn. Only their
// clicks count: a search also opens groups, and clearing it should close them.
document.addEventListener("click", (event) => {
  const details = event.target.closest("summary")?.parentElement;
  const key = details?.dataset.key;
  if (key) details.open ? ui.open.delete(key) : ui.open.add(key);
});

document.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const values = Object.fromEntries(new FormData(form));
  if (form.id === "login") {
    try {
      await call("/api/login", { passcode: values.passcode });
      load();
    } catch (error) {
      login(error.message);
    }
  } else if (form.dataset.price) {
    act("/api/price", { reg: form.dataset.price, price: Number(values.price), session: ui.session });
  } else if (form.id === "settings") {
    const numbers = ["min_age", "max_age", "max_miles", "max_bid_limit", "min_bid", "transport", "preparation", "discount"];
    for (const name of numbers) values[name] = values[name] === "" ? null : Number(values[name]);
    values.email = "email" in values;
    values.phone_off = "phone_off" in values;
    values.risk_notes = "risk_notes" in values;
    ui.saved = false;
    const answer = await act("/api/settings", values);
    if (answer) {
      ui.saved = true;
      draw();
    }
  }
});

// Picks changed on the phone show up when this screen is looked at again.
document.addEventListener("visibilitychange", () => { if (!document.hidden && data) load(); });

load();
