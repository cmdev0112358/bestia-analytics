import {name, partitionKey, positionAt, profiles, ranks, suits} from "./model.js";
import {face, suitIcon, symbols} from "./cards.js";
import {lookup} from "./metrics.js";
import {details, present, summary} from "./report.js";
import {messages as text, number, offline} from "./it.js";
import {availability, catalogue, download, IncompatibleData, load} from "./store.js";

const get = id => document.getElementById(id);
const buttons = id => [...get(id).querySelectorAll("button")];
const slots = [...document.querySelectorAll(".hand button"), get("indicator")];
const cards = [null, null, null, null];
const key = "bestia-settings-v1";
const defaults = {mode: "B", seats: 5, profile: "mixed_high", position: 2, prior: 0};
let context = {...defaults};
let theme = "auto";
let revision = 0;
let slot = 0, selectedSuit = 1;
let controller;

try {
  const saved = JSON.parse(localStorage.getItem(key));
  if (saved) {
    const {seats, mode, profile, position} = saved;
    const candidate = {seats, mode, profile, position, prior: 0};
    partitionKey(candidate);
    context = candidate;
    if (["auto", "dark", "light"].includes(saved.theme)) theme = saved.theme;
  }
} catch { /* Invalid or blocked storage leaves the defaults in effect. */ }

function save() {
  try { localStorage.setItem(key, JSON.stringify({...context, prior: 0, theme})); }
  catch { /* Settings still work in memory. */ }
}

const systemTheme = matchMedia("(prefers-color-scheme: dark)");
function applyTheme() {
  const system = systemTheme.matches ? "dark" : "light";
  const active = theme === "auto" ? system : theme;
  document.documentElement.dataset.theme = active;
  document.querySelector('meta[name="theme-color"]').content = active === "dark" ? "#0e0e10" : "#ffffff";
  buttons("theme").forEach(button => button.setAttribute("aria-pressed", button.value === theme));
}
systemTheme.addEventListener("change", applyTheme);
buttons("theme").forEach(button => button.onclick = () => {
  theme = button.value;
  applyTheme();
  save();
});
applyTheme();

document.body.insertAdjacentHTML("afterbegin", symbols());
for (let seats = 5; seats <= 10; seats++) get("seats").add(new Option(seats, seats));
for (const [id, label] of Object.entries(profiles)) get("profile").add(new Option(label, id));
get("seats").onchange = event => configure({seats: Number(event.target.value)});
get("position").onchange = event => configure({position: Number(event.target.value)});
get("profile").onchange = event => configure({profile: event.target.value});
get("less").onclick = () => configure({prior: context.prior - 1});
get("more").onclick = () => configure({prior: context.prior + 1});
buttons("mode").forEach(button => button.onclick = () => configure({mode: button.textContent}));
get("reset").onclick = () => {
  cards.fill(null);
  configure({prior: 0});
};

// Seat coordinates as percentages of the table, leaving the central cards clear.
const layouts = {
  5: [[87.5,78],[83,19.5],[18,19.5],[12.5,78]],
  6: [[87,78],[88,29],[30,11],[10,37],[13,78]],
  7: [[85,80],[92,50],[82,16],[29,12],[9,36],[13,75]],
  8: [[76,87],[91,62],[85,19],[27,11],[9,33],[10,62],[24,87]],
  9: [[74,88],[89,68],[92,43],[85,14],[30,10],[13,22],[8,48],[14,75]],
  10: [[74,88],[89,68],[92,43],[85,14],[31,10],[14,21],[8,46],[12,69],[27,88]],
};

function configure(changes) {
  Object.assign(context, changes);
  context.position = Math.min(context.position, context.seats);
  context.prior = Math.min(context.prior, context.position - 1);
  const {seats, position, mode, profile, prior} = context;
  get("seats").value = seats;
  get("profile").value = profile;
  if (get("position").length !== seats) {
    get("position").replaceChildren(...Array.from({length: seats}, (_, i) =>
      new Option((i + 1) + "ª", i + 1)));
  }
  get("position").value = position;
  get("prior").value = prior;
  get("less").disabled = prior === 0;
  get("more").disabled = prior === position - 1;
  buttons("mode").forEach(button => button.setAttribute("aria-pressed", button.textContent === mode));
  const focused = buttons("players").includes(document.activeElement);
  get("players").replaceChildren(...[[50, 88.6], ...layouts[seats]].map(([x,y], offset) => {
    const value = positionAt(offset, context);
    const dealer = value === seats;
    const marker = document.createElement("button");
    marker.style.left = x + "%";
    marker.style.top = y + "%";
    marker.setAttribute("aria-label", text.seat(value, dealer, !offset));
    marker.setAttribute("aria-pressed", offset === 0);
    marker.textContent = offset ? (dealer ? text.dealer : value) : text.self;
    if (!offset && dealer) marker.innerHTML += `<span class="dealer">${text.dealer}</span>`;
    marker.onclick = () => configure({position: value});
    return marker;
  }));
  if (focused) buttons("players")[0].focus({preventScroll: true});
  save();
  refresh();
}

const picker = get("picker");
function showPicker(index) {
  slot = index;
  if (cards[index] !== null) selectedSuit = Math.floor(cards[index] / 10);
  get("slot").textContent = text.slot(index);
  get("remove").disabled = cards[index] === null;
  renderRanks();
  if (!picker.open) picker.showModal();
}

get("suits").replaceChildren(...[1, 0, 2, 3].map(id => {
  const button = document.createElement("button");
  button.value = id;
  button.innerHTML = suitIcon(suits[id]) + suits[id];
  button.onclick = () => { selectedSuit = id; renderRanks(); };
  return button;
}));

function renderRanks() {
  buttons("suits").forEach(button => button.setAttribute("aria-pressed", Number(button.value) === selectedSuit));
  get("ranks").replaceChildren(...[9, 0, 8, 1, 2, 3, 4, 5, 6, 7].map(value => {
    const id = selectedSuit * ranks.length + value;
    const button = document.createElement("button");
    button.value = id;
    button.setAttribute("aria-label", name(id));
    button.setAttribute("aria-pressed", cards[slot] === id);
    button.innerHTML = face(id);
    button.disabled = cards.includes(id) && cards[slot] !== id;
    button.onclick = () => {
      if (cards.includes(id) && cards[slot] !== id) return;
      const filling = cards[slot] === null;
      cards[slot] = id;
      refresh();
      const next = [1, 2, 3].map(step => (slot + step) % 4).find(i => cards[i] === null);
      if (filling && next !== undefined) {
        showPicker(next);
        buttons("suits").find(b => Number(b.value) === selectedSuit).focus({preventScroll: true});
      } else picker.close();
    };
    return button;
  }));
}
slots.forEach((button, index) => button.onclick = () => showPicker(index));
get("remove").onclick = () => {
  cards[slot] = null;
  picker.close();
  refresh();
};
document.querySelectorAll(".close").forEach(button => button.onclick = () => button.closest("dialog").close());

function drawCards(discards = []) {
  slots.forEach((button, index) => {
    const card = cards[index], discard = discards.includes(card);
    button.classList.toggle("empty", card === null);
    button.classList.toggle("discard", discard);
    button.innerHTML = card === null ? "+" : face(card) + (discard ? `<span>${text.badge}</span>` : "");
    const label = card === null ? text.choose : name(card);
    button.setAttribute("aria-label", text.slot(index) + ", " + label + (discard ? text.discard : ""));
  });
}

function render({title, style = "small", note = "", discards}) {
  drawCards(discards);
  get("decision").className = style;
  get("decision").textContent = title;
  get("advice").textContent = note;
  get("report").replaceChildren();
}

function state([title, note]) {
  render({title, note});
}

function display(index, part, aggregate = false) {
  const row = lookup(index, part, context, cards, aggregate);
  const view = present(row);
  render(view);
  const count = row.metrics && !view.insufficient
    ? text.cases + " " + number(row.validation_n) : "";
  const switcher = `<button id="scope" class="link">${aggregate ? text.back : text.general}</button>`;
  const direct = aggregate || !row.metrics;
  get("report").innerHTML = (aggregate ? switcher : "") + summary(row, view) + `
    <div class="foot">${!aggregate && !row.metrics ? switcher : `<span>${count}</span>`}
      <button id="expand" class="link" aria-controls="details" aria-expanded="false">${text.details} ›</button>
    </div>
    <div id="details" hidden></div>`;
  if (!direct) get("report").insertAdjacentHTML("beforeend", `<div id="more-data" hidden>${switcher}</div>`);
  get("expand").onclick = () => {
    const panel = get("details");
    if (!panel.innerHTML) panel.innerHTML = details(row, cards, view);
    panel.hidden = !panel.hidden;
    if (!direct) get("more-data").hidden = panel.hidden;
    get("expand").setAttribute("aria-expanded", !panel.hidden);
    get("expand").textContent = text.details + (panel.hidden ? " ›" : " ‹");
    get("expand").scrollIntoView({block: panel.hidden ? "nearest" : "start"});
  };
  get("scope").onclick = () => {
    display(index, part, !aggregate);
    get("decision").focus({preventScroll: true});
    get("decision").scrollIntoView({block: "start"});
  };
}

async function refresh() {
  const token = ++revision;
  if (cards.includes(null)) return state(text.incomplete);
  state(text.loading);
  try {
    const index = await catalogue();
    if (token !== revision) return;
    const part = await load(partitionKey(context));
    if (token === revision) display(index, part);
  } catch (error) {
    if (token !== revision) return;
    state(error instanceof IncompatibleData ? text.incompatible : navigator.onLine ? text.error : text.offline);
    get("report").innerHTML = `<button id="retry">${text.retry}</button>`;
    get("retry").onclick = refresh;
  }
}

const status = get("status"), downloadButton = get("download");
const offlineReady = window.isSecureContext && Boolean(window.crypto?.subtle) &&
  "serviceWorker" in navigator && "caches" in window && "DecompressionStream" in window;
if (offlineReady) {
  navigator.serviceWorker.register("./sw.js").then(registration => {
    registration.addEventListener("updatefound", () => {
      registration.installing?.addEventListener("statechange", () => {
        if (registration.waiting && get("about").open && !controller) offlineStatus();
      });
    });
  }).catch(() => { status.textContent = offline.failed; });
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (get("about").open && !controller) offlineStatus();
  });
}

async function offlineStatus(message = "") {
  downloadButton.disabled = true;
  if (!offlineReady) {
    downloadButton.hidden = true;
    get("storage-note").hidden = true;
    status.textContent = window.isSecureContext ? offline.unavailable : offline.http;
    return;
  }
  try {
    const {saved, total, remaining, migration} = await availability();
    const registration = await navigator.serviceWorker.getRegistration();
    const ready = Boolean(navigator.serviceWorker.controller);
    const size = (remaining / 1e6).toLocaleString("it-IT", {maximumFractionDigits: 2});
    const label = saved === total && ready && !migration ? offline.ready : offline.saved(saved, total);
    status.textContent = message + label + (ready ? "" : offline.pending) +
      (registration?.waiting ? offline.update : migration ? offline.migration : "");
    downloadButton.textContent = migration ? offline.migrate : remaining ? offline.download(size) : offline.verify;
    downloadButton.disabled = !ready;
  } catch (error) {
    status.textContent = error instanceof IncompatibleData ? offline.incompatible : offline.unavailable;
  }
}
get("info").onclick = () => {
  get("about").showModal();
  get("about").scrollTop = 0;
  if (!controller) offlineStatus();
};
downloadButton.onclick = async () => {
  if (controller) { controller.abort(); return; }
  controller = new AbortController();
  downloadButton.textContent = offline.stop;
  let message = "";
  try {
    await download(controller.signal, (done, total) => {
      status.textContent = offline.progress(done, total);
    });
  } catch (error) {
    message = controller.signal.aborted ? offline.stopped :
      error instanceof IncompatibleData ? offline.incompatible + " " : offline.interrupted;
  } finally {
    controller = null;
    offlineStatus(message);
  }
};

configure({});
