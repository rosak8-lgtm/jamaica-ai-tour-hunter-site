import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import {setImmediate as afterInit} from "node:timers/promises";

const page = fs.readFileSync("preview.html", "utf8");
const start = Date.parse("2027-01-01T12:00:00Z");
let now = start;
class Clock extends Date {
  constructor(...args) { super(...(args.length ? args : [now])); }
  static now() { return now; }
}

function row(n, country, origin = "Иркутск") {
  return {
    id: "p_" + n.toString(16).padStart(24, "0"), country, origin, hotel: "Отель " + n,
    hotel_id: String(10000000 + n), room: "DBL", resort: country,
    depart_date: "2027-01-06", nights: 5, status: "REFERENCE_PRICE_LIST_ONLY",
    bookable: false, quote_verified: false, availability_verified: false, flight_verified: false
  };
}
const selected = row(1, "Вьетнам"), early = row(2, "Китай"), fresh = row(3, "Таиланд");
const moscow = row(4, "Таиланд", "Москва"), unchecked = row(5, "Турция");
const feed = {schema: "jamaica.tour-previews.v1", bookable: false, quote_verified: false,
  availability_verified: false, previews: [selected, early, fresh, moscow, unchecked]};
const evidence = {schema: "jamaica.visual-selection.v1", bookable: false, quote_verified: false,
  availability_verified: false, entries: [selected, early, fresh, moscow].map((r, i) => ({
    preview_id: r.id, route_best_price_seen: true, both_green_planes_seen: true,
    observed_at_utc: new Date(start - [860000, 896000, 0, 0][i]).toISOString()
  }))};

function element() {
  return {children: [], dataset: {}, textContent: "",
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
    removeAttribute(key) { delete this[key]; }
  };
}
async function openPage(query = "?id=" + selected.id + "&adults=3", catalog = feed) {
  const nodes = new Map();
  const get = id => {
    if (!nodes.has(id)) nodes.set(id, element());
    return nodes.get(id);
  };
  const documents = {"./tour-previews.json": catalog, "./tour-visual-evidence.json": evidence,
    "./inquiry-config.json": {}, "./destination-directory.json": {}};
  let onTick;
  const sandbox = {Date: Clock, URLSearchParams, Intl, AbortSignal, window: {},
    document: {getElementById: get, createElement: element, createDocumentFragment: element,
      addEventListener() {}},
    location: {search: query},
    setInterval(callback) { onTick = callback; },
    fetch: async path => ({ok: Object.hasOwn(documents, path), json: async () => documents[path]})};
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  for (const [, src, inline] of page.matchAll(/<script(?: src="([^"]+)")?>([\s\S]*?)<\/script>/g)) {
    vm.runInContext(src ? fs.readFileSync(src, "utf8") : inline, sandbox, {filename: src || "preview.html"});
  }
  await afterInit();
  const links = () => get("alternatives").children[0]?.children.filter(x => x.href) || [];
  return {get, links, tick: () => onTick()};
}
function checkLayout(view, current) {
  assert.equal(view.get("tripDetails").hidden, !current);
  assert.equal(view.get("checkoutAside").hidden, !current);
  assert.equal(view.get("recoverySearch").hidden, current);
  if (!current) assert.equal(view.get("quoteLink").href, undefined);
}
let view = await openPage();
checkLayout(view, true);
assert.match(view.get("heading").textContent, /Отель 1/);
assert.deepEqual(view.links().map(x => x.href.split("&")[0]).sort(),
  [early, fresh].map(x => "preview.html?id=" + x.id).sort());
assert.ok(view.links().every(x => x.href.includes("&adults=3&")));
now += 16000;
view.tick();
assert.equal(view.links().length, 1);
assert.ok(view.links()[0].href.includes(fresh.id));
now += 46000;
view.tick();
checkLayout(view, false);
assert.equal(view.get("facts").children.length, 0);
assert.equal(view.get("quoteLink").href, undefined);
assert.equal(view.links().length, 1);
assert.ok(view.links()[0].href.includes(fresh.id));
view = await openPage();
checkLayout(view, false);
assert.equal(view.get("facts").children.length, 0);
assert.equal(view.links().length, 1);
assert.ok(view.links()[0].href.includes(fresh.id));
feed.previews = [fresh, moscow, unchecked];
view = await openPage();
assert.equal(view.links().length, 2);
assert.ok(view.links().find(x => x.href.includes(moscow.id)).children.some(x => x.textContent.includes("Москва")));
assert.ok(view.links().every(x => !x.href.includes(unchecked.id)));
view = await openPage(undefined, {});
checkLayout(view, false);
assert.match(view.get("heading").textContent, /Не удалось загрузить/);
evidence.entries = [];
view = await openPage();
assert.match(view.get("alternativesStatus").textContent, /нет данных/);
assert.equal(view.links().length, 0);
checkLayout(view, false);
for (const query of ["?id=invalid", "?id=" + selected.id + "&adults=0"]) {
  view = await openPage(query);
  checkLayout(view, false);
  assert.equal(view.get("alternativesSection").hidden, true);
}
console.log("JAMAICA_PREVIEW_EXPIRY_PASS");
