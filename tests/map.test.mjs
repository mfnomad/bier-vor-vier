// Run the actual vendored Leaflet and app scripts in a DOM, without network tiles.
// JSDOM has no layout engine: dimensions and SVG support are supplied explicitly.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { setTimeout as delay } from "node:timers/promises";
import { JSDOM, VirtualConsole } from "jsdom";

const html = readFileSync(new URL("../app/static/index.html", import.meta.url), "utf8");
const leaflet = readFileSync(new URL("../app/static/vendor/leaflet.js", import.meta.url), "utf8");
const script = readFileSync(process.env.APP_SCRIPT_OVERRIDE ?? new URL("../app/static/app.js", import.meta.url), "utf8");
const area = { name: "HFT Stuttgart", latitude: 48.7803, longitude: 9.1728, radius_km: 10 };
const config = { area, radius_limits: { min_km: 0.5, max_km: 30, step_km: 0.5 }, default_provider: "demo", models: { demo: "no LLM", ollama: "llama3.2:3b", openai: "gpt-6-luna" } };
const data = {
  area, total_entries: 1, excluded: [],
  venues: [{ name: "Example café", latitude: 48.77573, longitude: 9.17374, category: "cafe", price_coffee: 3.2, price_beer: null, sitting_outside: true, stars: 4.8, distance_km: 0.51, address: "Stuttgart", source_url: "https://example.com" }],
};

function resultForArea(selection) {
  const all = [...data.venues].map((venue) => {
    const r = (x) => x * Math.PI / 180;
    const a = Math.sin(r(venue.latitude - selection.latitude) / 2) ** 2 + Math.cos(r(selection.latitude)) * Math.cos(r(venue.latitude)) * Math.sin(r(venue.longitude - selection.longitude) / 2) ** 2;
    return { ...venue, distance_km: 2 * 6371.0088 * Math.asin(Math.sqrt(a)) };
  });
  return { ...data, area: selection, venues: all.filter((v) => v.distance_km <= selection.radius_km), excluded: all.filter((v) => v.distance_km > selection.radius_km) };
}

function start({ venueReply = (selection) => Promise.resolve(resultForArea(selection)), runReply = null, resizeObserver = true } = {}) {
  const errors = [];
  const virtualConsole = new VirtualConsole();
  virtualConsole.on("jsdomError", (error) => errors.push(error.message));
  const dom = new JSDOM(html, { url: "http://app.test/", runScripts: "outside-only", pretendToBeVisual: true, virtualConsole });
  const { window } = dom;
  Object.defineProperty(window.HTMLElement.prototype, "clientWidth", { configurable: true, get: () => 900 });
  Object.defineProperty(window.HTMLElement.prototype, "clientHeight", { configurable: true, get: () => 500 });
  window.SVGSVGElement.prototype.createSVGRect = () => ({});
  if (resizeObserver) window.ResizeObserver = class { observe() {} disconnect() {} };
  const requests = [];
  window.fetch = async (url, options = {}) => {
    requests.push({ url, options });
    const parsed = new URL(url, "http://app.test/");
    if (url === "/api/config") return { ok: true, json: async () => config };
    if (parsed.pathname === "/api/venues") {
      const selected = Object.fromEntries([...parsed.searchParams].map(([key, value]) => [key, Number(value)]));
      const body = await venueReply({ ...area, ...selected });
      return { ok: !body.detail, json: async () => body };
    }
    if (url === "/api/runs") {
      const body = JSON.parse(options.body);
      const result = runReply ? await runReply(body) : { ...resultForArea(body.area), provider: body.provider, llm_used: false, model: "no LLM", summary: "Selected area complete", duration_ms: 1, events: [] };
      return { ok: true, json: async () => result };
    }
    if (url === "/api/status") return { ok: true, json: async () => ({ demo: { ready: true, message: "No model" } }) };
    throw new Error(`Unexpected request: ${url}`);
  };
  window.addEventListener("error", (event) => errors.push(event.message));
  window.eval(leaflet);
  const maps = [];
  window.L.Map.addInitHook(function () { maps.push(this); });
  window.eval(script);
  return { dom, window, maps, errors, requests };
}

async function waitFor(condition) {
  for (let attempt = 0; attempt < 200; attempt++) {
    if (condition()) return;
    await delay(5);
  }
  assert.ok(condition(), "Expected frontend state was not reached");
}

function assertMapReady(page) {
  const map = page.maps[0];
  assert.ok(map, "Map should be created before the CSV request completes");
  assert.ok(Number.isFinite(map.getZoom()), "Map needs an initial center and zoom");
  assert.ok(map.getBounds().contains([area.latitude, area.longitude]));
  const circles = [];
  map.eachLayer((layer) => { if (layer instanceof page.window.L.Circle) circles.push(layer); });
  assert.equal(circles.length, 1);
  assert.equal(circles[0].getRadius(), 10_000);
  assert.ok(circles[0].getBounds().isValid(), "Circle bounds need an attached, initialized map");
  assert.ok(page.window.document.querySelector('.leaflet-overlay-pane path[fill="#add8f5"]'));
  assert.ok(page.window.document.querySelector(".hft-pin"));
}

test("map initializes before radius bounds and renders CSV markers without JavaScript errors", async () => {
  const page = start();
  try {
    await waitFor(() => page.window.document.querySelector(".venue-card") || !page.window.document.getElementById("error").hidden);
    assertMapReady(page);
    assert.equal(page.window.document.querySelectorAll(".venue-pin").length, 1);
    assert.equal(page.window.document.querySelectorAll(".venue-card").length, 1);
    assert.equal(page.window.document.getElementById("error").hidden, true);
    assert.deepEqual(page.errors, []);
  } finally { page.dom.window.close(); }
});

test("the HFT circle is available while CSV loading is pending", async () => {
  let release;
  const pending = new Promise((resolve) => { release = resolve; });
  const page = start({ venueReply: () => pending });
  try {
    await delay(20);
    assertMapReady(page);
    // Filtering controls must remain safe before the dataset arrives.
    page.window.document.querySelector('[data-category="cafe"]').click();
    assert.deepEqual(page.errors, []);
    release(data);
    await waitFor(() => page.window.document.querySelector(".venue-card"));
  } finally { release(data); page.dom.window.close(); }
});

test("CSV errors remain visible while the map and circle stay usable", async () => {
  const page = start({ venueReply: async () => ({ detail: "Permission denied reading metadata file" }) });
  try {
    await waitFor(() => !page.window.document.getElementById("error").hidden);
    assertMapReady(page);
    assert.match(page.window.document.getElementById("error").textContent, /Permission denied/);
    page.window.document.getElementById("fit-area").click();
    assert.deepEqual(page.errors, []);
  } finally { page.dom.window.close(); }
});

test("map initialization also works when ResizeObserver is unavailable", async () => {
  const page = start({ resizeObserver: false });
  try {
    await waitFor(() => page.window.document.querySelector(".venue-card") || !page.window.document.getElementById("error").hidden);
    assertMapReady(page);
    assert.equal(page.window.document.getElementById("error").hidden, true);
    assert.deepEqual(page.errors, []);
  } finally { page.dom.window.close(); }
});

function circleOn(page) {
  let circle;
  page.maps[0].eachLayer((layer) => { if (layer instanceof page.window.L.Circle) circle = layer; });
  return circle;
}
function centerOn(page) {
  let center;
  page.maps[0].eachLayer((layer) => { if (layer instanceof page.window.L.Marker && layer.options.draggable) center = layer; });
  return center;
}
function setRadius(page, km) {
  const slider = page.window.document.getElementById("radius-km");
  slider.value = String(km);
  slider.dispatchEvent(new page.window.Event("input", { bubbles: true }));
  slider.dispatchEvent(new page.window.Event("change", { bubbles: true }));
}
function latestPreview(page) {
  return page.requests.filter((r) => r.url.startsWith("/api/venues")).at(-1);
}

async function waitForPreview(page, radius) {
  await waitFor(() => latestPreview(page)?.url.includes(`radius_km=${radius}`) && !page.window.document.getElementById("run-button").disabled);
}

test("radius slider updates circle, filters preview and supports the 30 km maximum", async () => {
  const page = start();
  try {
    await waitForPreview(page, 10);
    assert.equal(page.window.document.getElementById("radius-km").max, "30");
    setRadius(page, 0.5);
    assert.equal(circleOn(page).getRadius(), 500);
    assert.equal(page.window.document.getElementById("radius-output").value, "0.5 km");
    await waitForPreview(page, 0.5);
    assert.equal(page.window.document.querySelectorAll(".venue-pin").length, 0);
    setRadius(page, 30);
    assert.equal(circleOn(page).getRadius(), 30_000);
    await waitForPreview(page, 30);
    assert.equal(page.window.document.querySelectorAll(".venue-pin").length, 1);
    assert.equal(page.window.document.getElementById("legend-radius").textContent, "30 km radius");
    assert.deepEqual(page.errors, []);
  } finally { page.dom.window.close(); }
});

test("map selection moves center and reset restores HFT while preserving radius", async () => {
  const page = start();
  try {
    await waitForPreview(page, 10);
    setRadius(page, 30);
    await waitForPreview(page, 30);
    page.window.document.getElementById("pick-center").click();
    page.maps[0].fire("click", { latlng: page.window.L.latLng(52.52, 13.405) });
    assert.equal(circleOn(page).getLatLng().lat, 52.52);
    assert.equal(centerOn(page).getLatLng().lng, 13.405);
    await waitForPreview(page, 30);
    assert.equal(page.window.document.querySelectorAll(".venue-pin").length, 0);
    assert.equal(page.window.document.getElementById("center-name").textContent, "Custom center");
    assert.equal(page.window.document.getElementById("pick-center").getAttribute("aria-pressed"), "false");
    page.window.document.getElementById("reset-center").click();
    await waitFor(() => page.window.document.querySelectorAll(".venue-pin").length === 1);
    assert.equal(circleOn(page).getRadius(), 30_000);
    assert.equal(centerOn(page).getLatLng().lat, area.latitude);
    assert.equal(page.window.document.getElementById("center-name").textContent, "HFT Stuttgart");
    assert.deepEqual(page.errors, []);
  } finally { page.dom.window.close(); }
});

test("center drag and coordinate form update the area and distance labels", async () => {
  const page = start();
  try {
    await waitForPreview(page, 10);
    const marker = centerOn(page);
    marker.setLatLng([48.77573, 9.17374]).fire("dragend");
    await waitFor(() => latestPreview(page)?.url.includes("latitude=48.77573") && !page.window.document.getElementById("run-button").disabled);
    assert.equal(circleOn(page).getLatLng().lng, 9.17374);
    assert.match(page.window.document.querySelector(".venue-meta").textContent, /0 m from center/);
    page.window.document.getElementById("center-latitude").value = "52.52";
    page.window.document.getElementById("center-longitude").value = "13.405";
    page.window.document.getElementById("center-form").dispatchEvent(new page.window.Event("submit", { bubbles: true, cancelable: true }));
    await waitFor(() => latestPreview(page)?.url.includes("latitude=52.52") && !page.window.document.getElementById("run-button").disabled);
    assert.equal(circleOn(page).getLatLng().lat, 52.52);
    assert.deepEqual(page.errors, []);
  } finally { page.dom.window.close(); }
});

test("an old preview response cannot overwrite a newer area selection", async () => {
  let releaseOld;
  const page = start({ venueReply: (selection) => selection.radius_km === 10 ? new Promise((resolve) => { releaseOld = resolve; }) : Promise.resolve(resultForArea(selection)) });
  try {
    await waitFor(() => releaseOld);
    setRadius(page, 0.5);
    await waitForPreview(page, 0.5);
    releaseOld(data);
    await delay(20);
    assert.equal(page.window.document.querySelectorAll(".venue-pin").length, 0);
    assert.equal(circleOn(page).getRadius(), 500);
    assert.equal(page.window.document.getElementById("radius-output").value, "0.5 km");
    assert.deepEqual(page.errors, []);
  } finally { releaseOld?.(data); page.dom.window.close(); }
});

test("agent request sends selected area and locks controls only for the run", async () => {
  let finishRun, runBody;
  const page = start({ runReply: (body) => { runBody = body; return new Promise((resolve) => { finishRun = resolve; }); } });
  try {
    await waitForPreview(page, 10);
    setRadius(page, 30);
    await waitForPreview(page, 30);
    centerOn(page).setLatLng([48.77573, 9.17374]).fire("dragend");
    await waitFor(() => latestPreview(page)?.url.includes("latitude=48.77573") && !page.window.document.getElementById("run-button").disabled);
    page.window.document.getElementById("run-button").click();
    await waitFor(() => runBody);
    assert.equal(runBody.area.radius_km, 30);
    assert.equal(runBody.area.latitude, 48.77573);
    assert.equal(runBody.area.longitude, 9.17374);
    assert.equal(page.window.document.getElementById("radius-km").disabled, true);
    assert.equal(page.window.document.getElementById("pick-center").disabled, true);
    assert.equal(centerOn(page).dragging.enabled(), false);
    finishRun({ ...resultForArea(runBody.area), provider: "demo", llm_used: false, model: "no LLM", summary: "Selected area complete", duration_ms: 1, events: [] });
    await waitFor(() => page.window.document.getElementById("run-state").textContent === "Demo complete");
    assert.equal(page.window.document.getElementById("radius-km").disabled, false);
    assert.equal(centerOn(page).dragging.enabled(), true);
    setRadius(page, 5);
    assert.equal(page.window.document.getElementById("run-output").hidden, true);
    assert.deepEqual(page.errors, []);
  } finally { page.dom.window.close(); }
});
