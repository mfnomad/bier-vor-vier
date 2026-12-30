/* All model requests stay on the Python server. CSV content is treated as data. */
"use strict";
const $ = (id) => document.getElementById(id);
const state = { config: null, area: null, result: null, category: "all", selected: null, busy: false, status: null, started: 0, pickingCenter: false, previewLoading: true, areaRevision: 0 };
let map, radius, venueLayer, centerMarker, previewTimer;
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

const formatKm = (value) => `${Number(value.toFixed(1))} km`;
const currentArea = () => ({ latitude: state.area.latitude, longitude: state.area.longitude, radius_km: state.area.radius_km });
function isHftCenter() {
  const hft = state.config.area;
  return Math.abs(state.area.latitude - hft.latitude) < 1e-7 && Math.abs(state.area.longitude - hft.longitude) < 1e-7;
}
function centerName() { return isHftCenter() ? "HFT Stuttgart" : "Custom center"; }
function distanceOrigin() { return isHftCenter() ? "HFT" : "center"; }

function updateAreaControls() {
  if (!state.area) return;
  const label = formatKm(state.area.radius_km);
  $("center-name").textContent = centerName();
  $("center-coordinates").textContent = `${Math.abs(state.area.latitude).toFixed(4)}° ${state.area.latitude < 0 ? "S" : "N"} · ${Math.abs(state.area.longitude).toFixed(4)}° ${state.area.longitude < 0 ? "W" : "E"}`;
  $("center-latitude").value = String(state.area.latitude);
  $("center-longitude").value = String(state.area.longitude);
  $("radius-km").value = String(state.area.radius_km);
  $("radius-km").setAttribute("aria-valuetext", `${state.area.radius_km} kilometres`);
  $("radius-output").value = label;
  $("radius-chip").textContent = label;
  $("legend-radius").textContent = `${label} radius`;
  $("fit-area-label").textContent = `${label} area`;
  $("fit-area").title = `Show the entire ${label} search circle`;
  $("map-place-label").textContent = isHftCenter() ? "STUTTGART, GERMANY" : "CUSTOM SEARCH AREA";
  $("map").setAttribute("aria-label", `OpenStreetMap with a ${label} radius around ${centerName()} at ${state.area.latitude}, ${state.area.longitude}`);
  for (const id of ["radius-km", "center-latitude", "center-longitude", "pick-center", "reset-center", "apply-center"]) $(id).disabled = state.busy;
  $("area-help").textContent = state.busy ? "Agents are running. Area settings are locked for this run." : state.pickingCenter ? "Click an empty point on the map to set the center." : "Drag the blue marker or choose a point on the map.";
  if (centerMarker) {
    centerMarker.setLatLng([state.area.latitude, state.area.longitude]);
    centerMarker.setIcon(L.divIcon({ className: "venue-marker", html: `<span class="hft-pin">${isHftCenter() ? "HFT" : "◎"}</span>`, iconSize: [38, 38], iconAnchor: [19, 19] }));
    centerMarker.setTooltipContent(centerName());
    centerMarker.getElement()?.setAttribute("title", `${centerName()} — drag to move search center`);
    if (state.busy) centerMarker.dragging.disable(); else centerMarker.dragging.enable();
  }
  updateProvider();
}

function setPickingCenter(enabled) {
  state.pickingCenter = enabled && !state.busy;
  $("pick-center").setAttribute("aria-pressed", String(state.pickingCenter));
  $("pick-center").textContent = state.pickingCenter ? "Click map… (cancel)" : "⌖ Choose on map";
  document.querySelector(".map-wrap").classList.toggle("picking-center", state.pickingCenter);
  updateAreaControls();
}

function previewBadge(text) {
  const dot = document.createElement("span"); dot.className = "dot";
  $("preview-badge").replaceChildren(dot, document.createTextNode(text));
}

async function refreshPreview(revision = state.areaRevision) {
  if (revision !== state.areaRevision) return;
  const area = currentArea();
  state.previewLoading = true;
  updateProvider();
  try {
    const result = await api(`/api/venues?${new URLSearchParams(area)}`);
    if (revision !== state.areaRevision) return;
    state.result = result;
    $("error").hidden = true;
    renderVenues();
    $("run-state").textContent = "Ready to explore";
  } catch (error) {
    if (revision !== state.areaRevision) return;
    state.result = null;
    $("error").textContent = error.message; $("error").hidden = false;
    $("venue-list").innerHTML = '<p class="empty">The dataset could not load. The map and search circle remain available.</p>';
  } finally {
    if (revision === state.areaRevision) { state.previewLoading = false; updateProvider(); }
  }
}

function changeArea(changes, { fit = true, delay = 180 } = {}) {
  if (!state.area || state.busy) return false;
  const next = { ...currentArea(), ...changes };
  const limits = state.config.radius_limits ?? { min_km: 0.5, max_km: 30 };
  if (![next.latitude, next.longitude, next.radius_km].every(Number.isFinite) || Math.abs(next.latitude) > 85.05112878 || Math.abs(next.longitude) > 180 || next.radius_km < limits.min_km || next.radius_km > limits.max_km) {
    $("area-error").textContent = `Choose latitude between -85.05112878 and 85.05112878, longitude between -180 and 180, and radius between ${limits.min_km} and ${limits.max_km} km.`;
    $("area-error").hidden = false;
    centerMarker?.setLatLng([state.area.latitude, state.area.longitude]);
    return false;
  }
  $("area-error").hidden = true;
  if (next.latitude === state.area.latitude && next.longitude === state.area.longitude && next.radius_km === state.area.radius_km) { setPickingCenter(false); return true; }
  state.area = next;
  state.areaRevision++;
  state.selected = null;
  state.result = null;
  state.previewLoading = true;
  setPickingCenter(false);
  radius.setLatLng([next.latitude, next.longitude]).setRadius(next.radius_km * 1000);
  if (fit) fitArea();
  renderVenues();
  $("error").hidden = true;
  $("run-output").hidden = true;
  $("run-state").textContent = "Updating preview…";
  $("run-state").className = "run-state";
  previewBadge("CSV preview");
  clearTimeout(previewTimer);
  const revision = state.areaRevision;
  previewTimer = setTimeout(() => { void refreshPreview(revision); }, delay);
  return true;
}

function initMap(area) {
  // Leaflet must have a view before layers are attached and circle bounds are read.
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
  centerMarker = L.marker([area.latitude, area.longitude], {
    icon: L.divIcon({ className: "venue-marker", html: '<span class="hft-pin">HFT</span>', iconSize: [38, 38], iconAnchor: [19, 19] }),
    zIndexOffset: 1000, title: "HFT Stuttgart — drag to move search center", keyboard: true, draggable: true,
  }).addTo(map).bindTooltip("HFT Stuttgart", { permanent: true, direction: "top", offset: [0, -22], className: "hft-tooltip" });
  centerMarker.on("dragend", () => {
    const point = centerMarker.getLatLng().wrap();
    changeArea({ latitude: Number(point.lat.toFixed(7)), longitude: Number(point.lng.toFixed(7)) }, { delay: 0 });
  });
  map.on("click", (event) => {
    if (state.pickingCenter && !state.busy) {
      const point = event.latlng.wrap();
      changeArea({ latitude: Number(point.lat.toFixed(7)), longitude: Number(point.lng.toFixed(7)) }, { delay: 0 });
    }
  });
  venueLayer = L.layerGroup().addTo(map);
  fitArea();
  if (window.ResizeObserver) {
    new ResizeObserver(() => map.invalidateSize()).observe($("map"));
  }
}

function fitArea() { if (map && radius) map.fitBounds(radius.getBounds(), { padding: [35, 55], animate: false }); }
function matchingVenues() {
  if (!state.result) return [];
  const venues = state.result.venues.filter((v) => (state.category === "all" || v.category === state.category) && (!$("outdoor-only").checked || v.sitting_outside));
  return venues.sort((a, b) => $("sort").value === "stars" ? b.stars - a.stars : $("sort").value === "name" ? a.name.localeCompare(b.name) : a.distance_km - b.distance_km);
}

function popup(venue) {
  const node = document.createElement("div");
  node.innerHTML = `<h3 class="popup-name">${esc(venue.name)}</h3><p class="popup-address">${esc(venue.address)}</p><p class="popup-detail">${venue.category === "cafe" ? "Café" : venue.category === "bar" ? "Bar" : "Venue"} · ${distance(venue.distance_km)} from ${distanceOrigin()} · ★ ${rating(venue.stars)}/5</p><p class="popup-detail">Coffee ${money(venue.price_coffee)} · Beer ${money(venue.price_beer)}</p><p class="popup-detail">Outdoor seating: ${venue.sitting_outside ? "Yes" : "No"}</p><p class="popup-note">Prices & outdoor seating are illustrative.<br>Rating snapshot: 28 Dec 2026.</p>`;
  return node;
}

function renderVenues() {
  if (!venueLayer) return;
  if (!state.result) {
    venueLayer.clearLayers(); markers.clear();
    $("result-count").textContent = "Updating…";
    $("cafe-count").textContent = $("bar-count").textContent = "…";
    $("venue-list").innerHTML = '<p class="empty">Updating places for the selected area…</p>';
    return;
  }
  const venues = matchingVenues();
  $("result-count").textContent = `${venues.length} places`;
  $("cafe-count").textContent = state.result.venues.filter((v) => v.category === "cafe").length;
  $("bar-count").textContent = state.result.venues.filter((v) => v.category === "bar").length;
  $("venue-list").replaceChildren();
  venueLayer.clearLayers();
  markers.clear();
  if (!venues.length) {
    const empty = document.createElement("p"); empty.className = "empty"; empty.textContent = state.result.venues.length ? "No places match these filters. Try another category or turn off outdoor seating." : "No CSV venues are within this circle. Increase the radius or move the center.";
    $("venue-list").append(empty);
  }
  venues.forEach((v, index) => {
    const category = v.category === "bar" ? "bar" : "cafe";
    const card = document.createElement("button");
    card.className = `venue-card${state.selected === v.name ? " selected" : ""}`;
    card.setAttribute("aria-label", `${v.name}, ${distance(v.distance_km)} from ${distanceOrigin()}, ${v.stars} stars. Show on map.`);
    card.innerHTML = `<span class="venue-symbol ${category}">${category === "bar" ? barIcon : coffeeIcon}</span><span class="venue-info"><span class="venue-title">${esc(v.name)}</span><span class="venue-meta">${v.category === "cafe" ? "Café" : v.category === "bar" ? "Bar" : "Venue"} <span aria-hidden="true">·</span> ${distance(v.distance_km)} from ${distanceOrigin()}</span><span class="venue-prices"><span>Coffee ${money(v.price_coffee)}</span><span>Beer ${money(v.price_beer)}</span>${v.sitting_outside ? '<span class="outdoor">↗ Outside</span>' : ""}</span></span><span class="venue-stars"><b>★</b> ${rating(v.stars)}</span>`;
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
  $("run-button").disabled = state.busy || state.previewLoading || !state.result || !status?.ready;
  $("provider").disabled = state.busy;
}

async function refreshStatus() {
  try { state.status = await api("/api/status"); updateProvider(); }
  catch { if (!state.busy) $("provider-message").textContent = "Could not reach the server. Refresh to reconnect."; }
}

async function runAgents() {
  if (state.busy || state.previewLoading || !state.result) return;
  setPickingCenter(false);
  state.busy = true;
  updateAreaControls();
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
    const result = await api("/api/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ provider, area: currentArea() }) });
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
    clearInterval(timer); state.busy = false; document.body.classList.remove("running"); updateAreaControls();
  }
}

function showDialog(kind) {
  const content = $("dialog-content");
  if (kind === "how") {
    content.innerHTML = '<div class="eyebrow">A LITTLE HELP BEHIND THE MAP</div><h2>A small team. One clear boundary.</h2><ol><li><strong>The head agent coordinates.</strong> It delegates the search to a specialist using a LangChain tool.</li><li><strong>The radius agent reads the CSV.</strong> Its Python tool validates each row and calculates the great-circle distance from the center selected in the frontend.</li><li><strong>Only venues inside the selected radius are returned.</strong> The light blue circle shows the same search area. Add your own specialist in <code>app/extensions.py</code>.</li></ol><h3>Your choice of model</h3><p>Ollama runs Llama locally. OpenAI uses a server-side API key. Demo mode calls the same filter without an LLM and is always labeled as a demo.</p><p class="dialog-footnote">The map starts as a CSV preview. Click Run agents to execute the selected workflow. The default is HFT Stuttgart with a 10 km radius. Adjust the slider up to 30 km, drag the blue marker, choose a point on the map, or enter coordinates. Reset to HFT restores the default center and keeps your radius. Outside-point behavior is covered in the automated tests.</p>';
  } else {
    content.innerHTML = `<div class="eyebrow">TEN REAL PLACES, A SMALL DEMO DATASET</div><h2>About these little corners.</h2><p>${esc(state.config?.data_notice ?? "Dataset unavailable")}</p><p>The CSV has five cafés and five bars. Coordinates come from Stuttgart-Marketing listings. Categories and source links live in a separate metadata file so the CSV keeps your exact seven columns.</p><h3>Venue sources</h3><div class="source-list">${(state.result ? [...state.result.venues, ...state.result.excluded] : []).map((v) => `<a href="${esc(safeUrl(v.source_url))}" target="_blank" rel="noopener noreferrer">${esc(v.name)} ↗</a>`).join("")}</div><p class="dialog-footnote">Stars use the requested comma notation (for example 4,8 /5) in the CSV. Prices are example euros per coffee or beer; drink size and availability are unverified. Empty prices mean unknown. Consult the venue for current details. Full rating source IDs and review counts are in <code>data/venues.metadata.json</code>.</p><a class="download-link" href="/api/data.csv" download="venues.csv">Download venues.csv ↓</a>`;
  }
  $("info-dialog").showModal();
}

$("radius-km").addEventListener("input", () => changeArea({ radius_km: Number($("radius-km").value) }, { fit: false }));
$("radius-km").addEventListener("change", () => { if (!state.busy) fitArea(); });
$("pick-center").addEventListener("click", () => setPickingCenter(!state.pickingCenter));
$("reset-center").addEventListener("click", () => changeArea({ latitude: state.config.area.latitude, longitude: state.config.area.longitude }, { delay: 0 }));
$("center-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!$("center-form").reportValidity()) return;
  changeArea({ latitude: Number($("center-latitude").value), longitude: Number($("center-longitude").value) }, { delay: 0 });
});
$("fit-area").addEventListener("click", fitArea);
$("fit-venues").addEventListener("click", () => {
  const points = matchingVenues().map((v) => [v.latitude, v.longitude]);
  if (!points.length) return fitArea();
  points.push([state.area.latitude, state.area.longitude]);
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
    state.config = await api("/api/config");
    if (!window.L) throw new Error("Map assets are unavailable. Check the static/vendor directory.");
    state.area = { latitude: state.config.area.latitude, longitude: state.config.area.longitude, radius_km: state.config.area.radius_km };
    const limits = state.config.radius_limits ?? { min_km: 0.5, max_km: 30, step_km: 0.5 };
    $("radius-km").min = limits.min_km;
    $("radius-km").max = limits.max_km;
    $("radius-km").step = limits.step_km;
    initMap(state.area);
    updateAreaControls();
    $("provider").value = state.config.default_provider;
    updateProvider();
    void refreshStatus();
    setInterval(() => { if (!document.hidden && !state.busy) refreshStatus(); }, 15000);
  } catch (error) {
    $("error").textContent = error.message; $("error").hidden = false;
    $("venue-list").innerHTML = '<p class="empty">The map could not initialize. Check the displayed error and server connection.</p>';
    return;
  }
  // Initial CSV preview uses the same validated area as subsequent slider/map changes.
  await refreshPreview();
})();
