/* All model requests stay on the Python server. CSV content is treated as data. */
"use strict";
const $ = (id) => document.getElementById(id);
const state = { config: null, result: null, category: "all", selected: null, busy: false, status: null, started: 0 };
let map, radius, venueLayer;
const markers = new Map();
const esc = (value) => String(value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = (value) => /^https?:\/\//i.test(value) ? value : "#";
const coffeeIcon = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M4 8h13v6a6.5 6.5 0 0 1-13 0V8Zm13 1h2a3 3 0 0 1 0 6h-2M3 21h16M8 3v2m4-2v2"/></svg>';
const barIcon = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="m4 5 8 9 8-9H4Zm8 9v7m-4 0h8M7 8h10"/></svg>';
const money = (n) => n === null ? "—" : new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR" }).format(n);
const rating = (n) => n.toFixed(1).replace(".", ",");
const distance = (n) => n < 1 ? `${Math.round(n * 1000)} m` : `${n.toFixed(1)} km`;

async function api(url, options = {}) {
  const response = await fetch(url, options);
  let body;
  try { body = await response.json(); } catch { throw new Error("The server returned an unreadable response."); }
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "The request could not be completed.");
  return body;
}

function initMap(area) {
  
  map = L.map("map", {
  center: [area.latitude, area.longitude],
  zoom: 11,
  zoomControl: false,
  scrollWheelZoom: true,
});
  const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors',
    maxZoom: 19,
  }).addTo(map);
  let tileFailures = 0;
  tiles.on("tileerror", () => { if (++tileFailures >= 3) $("tile-warning").hidden = false; });
  tiles.on("tileload", () => { tileFailures = 0; $("tile-warning").hidden = true; });
  L.control.zoom({ position: "topright" }).addTo(map);
  L.control.scale({ imperial: false, position: "bottomleft" }).addTo(map);
  radius = L.circle([area.latitude, area.longitude], {
    radius: area.radius_km * 1000, color: "#79b3eb", weight: 2, fillColor: "#add8f5", fillOpacity: 0.3,
    interactive: false,
  }).addTo(map);
  L.marker([area.latitude, area.longitude], {
    icon: L.divIcon({ className: "venue-marker", html: '<span class="hft-pin">HFT</span>', iconSize: [38, 38], iconAnchor: [19, 19] }),
    zIndexOffset: 1000, title: "HFT Stuttgart — search center", keyboard: true,
  }).addTo(map).bindTooltip("HFT Stuttgart", { permanent: true, direction: "top", offset: [0, -22], className: "hft-tooltip" });
  venueLayer = L.layerGroup().addTo(map);
  fitArea();
  new ResizeObserver(() => map.invalidateSize()).observe($("map"));
}

function fitArea() { if (map && radius) map.fitBounds(radius.getBounds(), { padding: [35, 55], animate: false }); }
function matchingVenues() {
  if (!state.result) return [];
  const venues = state.result.venues.filter((v) => (state.category === "all" || v.category === state.category) && (!$("outdoor-only").checked || v.sitting_outside));
  return venues.sort((a, b) => $("sort").value === "stars" ? b.stars - a.stars : $("sort").value === "name" ? a.name.localeCompare(b.name) : a.distance_km - b.distance_km);
}

function popup(venue) {
  const node = document.createElement("div");
  node.innerHTML = `<h3 class="popup-name">${esc(venue.name)}</h3><p class="popup-address">${esc(venue.address)}</p><p class="popup-detail">${venue.category === "cafe" ? "Café" : venue.category === "bar" ? "Bar" : "Venue"} · ${distance(venue.distance_km)} from HFT · ★ ${rating(venue.stars)}/5</p><p class="popup-detail">Coffee ${money(venue.price_coffee)} · Beer ${money(venue.price_beer)}</p><p class="popup-detail">Outdoor seating: ${venue.sitting_outside ? "Yes" : "No"}</p><p class="popup-note">Prices & outdoor seating are illustrative.<br>Rating snapshot: 28 Dec 2026.</p>`;
  return node;
}

function renderVenues() {
  const venues = matchingVenues();
  $("result-count").textContent = `${venues.length} places`;
  $("cafe-count").textContent = state.result.venues.filter((v) => v.category === "cafe").length;
  $("bar-count").textContent = state.result.venues.filter((v) => v.category === "bar").length;
  $("venue-list").replaceChildren();
  venueLayer.clearLayers();
  markers.clear();
  if (!venues.length) {
    const empty = document.createElement("p"); empty.className = "empty"; empty.textContent = "No places match these filters. Try another category or turn off outdoor seating.";
    $("venue-list").append(empty);
  }
  venues.forEach((v, index) => {
    const category = v.category === "bar" ? "bar" : "cafe";
    const card = document.createElement("button");
    card.className = `venue-card${state.selected === v.name ? " selected" : ""}`;
    card.setAttribute("aria-label", `${v.name}, ${distance(v.distance_km)} from HFT, ${v.stars} stars. Show on map.`);
    card.innerHTML = `<span class="venue-symbol ${category}">${category === "bar" ? barIcon : coffeeIcon}</span><span class="venue-info"><span class="venue-title">${esc(v.name)}</span><span class="venue-meta">${v.category === "cafe" ? "Café" : v.category === "bar" ? "Bar" : "Venue"} <span aria-hidden="true">·</span> ${distance(v.distance_km)} from HFT</span><span class="venue-prices"><span>Coffee ${money(v.price_coffee)}</span><span>Beer ${money(v.price_beer)}</span>${v.sitting_outside ? '<span class="outdoor">↗ Outside</span>' : ""}</span></span><span class="venue-stars"><b>★</b> ${rating(v.stars)}</span>`;
    const marker = L.marker([v.latitude, v.longitude], {
      icon: L.divIcon({ className: "venue-marker", html: `<span class="venue-pin ${category}">${index + 1}</span>`, iconSize: [29, 29], iconAnchor: [14, 14] }),
      title: v.name, keyboard: true, riseOnHover: true,
    }).bindPopup(popup(v), { maxWidth: 270 }).addTo(venueLayer);
    marker.on("click", () => selectVenue(v.name, false));
    markers.set(v.name, { marker, card, venue: v });
    card.addEventListener("click", () => selectVenue(v.name, true));
    $("venue-list").append(card);
  });
}

function selectVenue(name, move) {
  state.selected = name;
  markers.forEach((entry, key) => entry.card.classList.toggle("selected", key === name));
  const entry = markers.get(name);
  if (!entry) return;
  if (move) { map.setView([entry.venue.latitude, entry.venue.longitude], 16, { animate: false }); entry.marker.openPopup(); }
  else entry.card.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function updateProvider() {
  if (!state.config) return;
  const provider = $("provider").value;
  $("model-badge").textContent = state.config.models[provider];
  const status = state.status?.[provider];
  $("provider-message").textContent = status?.message ?? "Checking model availability…";
  $("run-button").disabled = state.busy || !status?.ready;
  $("provider").disabled = state.busy;
}

async function refreshStatus() {
  try { state.status = await api("/api/status"); updateProvider(); }
  catch { if (!state.busy) $("provider-message").textContent = "Could not reach the server. Refresh to reconnect."; }
}

async function runAgents() {
  if (state.busy) return;
  state.busy = true;
  state.started = performance.now();
  document.body.classList.add("running");
  $("error").hidden = true;
  $("run-output").hidden = true;
  $("run-state").className = "run-state running";
  updateProvider();
  const provider = $("provider").value;
  const tick = () => { $("run-state").textContent = `Running · ${Math.floor((performance.now() - state.started) / 1000)}s`; };
  tick(); const timer = setInterval(tick, 1000);
  try {
    const result = await api("/api/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ provider }) });
    state.result = result;
    renderVenues();
    $("run-summary").textContent = result.summary;
    $("run-duration").textContent = `· ${(result.duration_ms / 1000).toFixed(2)}s · ${result.model}`;
    $("event-list").replaceChildren();
    result.events.forEach((event) => {
      const li = document.createElement("li"); const agent = document.createElement("b"), time = document.createElement("time");
      agent.textContent = event.agent.replaceAll("_", " "); time.textContent = `${(event.elapsed_ms / 1000).toFixed(2)}s`;
      li.append(agent, document.createTextNode(` ${event.action} `), time); $("event-list").append(li);
    });
    $("run-output").hidden = false;
    $("run-state").textContent = result.llm_used ? "Agents complete" : "Demo complete";
    $("run-state").className = "run-state done";
    $("preview-badge").replaceChildren();
    const dot = document.createElement("span"); dot.className = "dot";
    $("preview-badge").append(dot, document.createTextNode(result.llm_used ? "Agent results" : "Demo · no LLM"));
  } catch (error) {
    $("error").textContent = error.message; $("error").hidden = false;
    $("run-state").textContent = "Run failed"; $("run-state").className = "run-state";
  } finally {
    clearInterval(timer); state.busy = false; document.body.classList.remove("running"); updateProvider();
  }
}

function showDialog(kind) {
  const content = $("dialog-content");
  if (kind === "how") {
    content.innerHTML = '<div class="eyebrow">A LITTLE HELP BEHIND THE MAP</div><h2>A small team. One clear boundary.</h2><ol><li><strong>The head agent coordinates.</strong> It delegates the search to a specialist using a LangChain tool.</li><li><strong>The radius agent reads the CSV.</strong> Its Python tool validates each row and calculates the great-circle distance from HFT Stuttgart.</li><li><strong>Only venues within 10 km are returned.</strong> The light blue circle shows the same search area. Add your own specialist in <code>app/extensions.py</code>.</li></ol><h3>Your choice of model</h3><p>Ollama runs Llama locally. OpenAI uses a server-side API key. Demo mode calls the same filter without an LLM and is always labeled as a demo.</p><p class="dialog-footnote">The map starts as a CSV preview. Click Run agents to execute the selected workflow. All ten sample venues are central, so none are outside the circle. Outside-point behavior is covered in the automated tests.</p>';
  } else {
    content.innerHTML = `<div class="eyebrow">TEN REAL PLACES, A SMALL DEMO DATASET</div><h2>About these little corners.</h2><p>${esc(state.config?.data_notice ?? "Dataset unavailable")}</p><p>The CSV has five cafés and five bars. Coordinates come from Stuttgart-Marketing listings. Categories and source links live in a separate metadata file so the CSV keeps your exact seven columns.</p><h3>Venue sources</h3><div class="source-list">${(state.result ? [...state.result.venues, ...state.result.excluded] : []).map((v) => `<a href="${esc(safeUrl(v.source_url))}" target="_blank" rel="noopener noreferrer">${esc(v.name)} ↗</a>`).join("")}</div><p class="dialog-footnote">Stars use the requested comma notation (for example 4,8 /5) in the CSV. Prices are example euros per coffee or beer; drink size and availability are unverified. Empty prices mean unknown. Consult the venue for current details. Full rating source IDs and review counts are in <code>data/venues.metadata.json</code>.</p><a class="download-link" href="/api/data.csv" download="venues.csv">Download venues.csv ↓</a>`;
  }
  $("info-dialog").showModal();
}

$("fit-area").addEventListener("click", fitArea);
$("fit-venues").addEventListener("click", () => {
  const points = matchingVenues().map((v) => [v.latitude, v.longitude]);
  if (!points.length) return fitArea();
  points.push([state.config.area.latitude, state.config.area.longitude]);
  map.fitBounds(L.latLngBounds(points), { padding: [55, 75], maxZoom: 15, animate: false });
});
document.querySelectorAll(".filter").forEach((button) => button.addEventListener("click", () => {
  state.category = button.dataset.category;
  document.querySelectorAll(".filter").forEach((item) => { item.classList.toggle("active", item === button); item.setAttribute("aria-pressed", String(item === button)); });
  renderVenues();
}));
$("outdoor-only").addEventListener("change", renderVenues);
$("sort").addEventListener("change", renderVenues);
$("provider").addEventListener("change", () => { updateProvider(); $("error").hidden = true; });
$("run-button").addEventListener("click", runAgents);
$("how-button").addEventListener("click", () => showDialog("how"));
$("data-button").addEventListener("click", () => showDialog("data"));
$("sources-button").addEventListener("click", () => showDialog("data"));
$("close-dialog").addEventListener("click", () => $("info-dialog").close());
$("info-dialog").addEventListener("click", (event) => { if (event.target === $("info-dialog")) { const r = event.target.getBoundingClientRect(); if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) event.target.close(); } });

(async function boot() {
  try {
    [state.config, state.result] = await Promise.all([api("/api/config"), api("/api/venues")]);
    if (!window.L) throw new Error("Map assets are unavailable. Check the static/vendor directory.");
    initMap(state.config.area);
    renderVenues();
    $("provider").value = state.config.default_provider;
    updateProvider();
    await refreshStatus();
    setInterval(() => { if (!document.hidden && !state.busy) refreshStatus(); }, 15000);
  } catch (error) {
    $("error").textContent = error.message; $("error").hidden = false;
    $("venue-list").innerHTML = '<p class="empty">The dataset could not load. Check the server and CSV configuration.</p>';
  }
})();
