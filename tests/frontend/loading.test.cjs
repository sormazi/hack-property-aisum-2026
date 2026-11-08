// Controlled UI fixtures only. No fabricated production results or network calls.
process.chdir(require("node:path").resolve(__dirname, "../.."));
const { test } = require("node:test"),
  assert = require("node:assert/strict"),
  fs = require("node:fs");
const { JSDOM } = require("jsdom");
const flush = () => new Promise((r) => setImmediate(r));
const deferred = () => {
  let resolve;
  const promise = new Promise((r) => (resolve = r));
  return { promise, resolve };
};
const response = (body, status = 200) => ({
  ok: status < 400,
  status,
  json: async () => body,
});
const components = () => [
  {
    id: "shirt",
    category: "t-shirt",
    label: "White graphic shirt",
    crop: [0.2, 0.2, 0.7, 0.55],
    features: { color: "white", pattern: "red graphic" },
    uncertainties: ["Exact graphic unknown"],
  },
  {
    id: "jeans",
    category: "pants",
    label: "Blue jeans",
    crop: [0.25, 0.5, 0.8, 1],
    features: { color: "blue" },
  },
  {
    id: "bag",
    category: "bag",
    label: "Red shoulder bag",
    crop: [0.1, 0.3, 0.3, 0.65],
    features: { color: "red", shape: "shoulder bag" },
  },
  {
    id: "wrist",
    category: "bracelet",
    label: "Wrist jewelry — number uncertain",
    crop: null,
    uncertainties: ["Number and type unknown"],
  },
];
function saved() {
  return {
    id: "fixture",
    revision: 1,
    name: "Fixture only",
    schema_version: 2,
    budget_cents: 15000,
    total_cents: 1200,
    feasible: false,
    groups: components().map((c) => ({
      ...c,
      included: true,
      required: true,
      quantity: 1,
      unit: "item",
      candidates: [],
      attributes: {},
      must_match: [],
    })),
    filters: [],
    warnings: [],
    purchases: [],
    purchase_verification: { status: "incomplete" },
    precision_quality: {
      components: components().map((c) => ({
        component_id: c.id,
        status: "UNKNOWN",
      })),
      whole_outfit: { recommended: false },
    },
    reference_inventory: { relationships: [] },
  };
}
async function env() {
  const dom = new JSDOM(fs.readFileSync("static/index.html", "utf8"), {
      url: "https://example.invalid",
      runScripts: "outside-only",
    }),
    w = dom.window;
  w.CSS = { escape: (s) => s };
  w.scrollTo = () => {};
  w.HTMLElement.prototype.scrollIntoView = () => {};
  w.HTMLElement.prototype.showModal = function () {
    this.open = true;
  };
  w.HTMLElement.prototype.close = function () {
    this.open = false;
    this.dispatchEvent(new w.Event("close"));
  };
  w.__auth = { user: { uid: "fixture" }, token: async () => null };
  w.fetch = async () =>
    response({
      categories: ["t-shirt", "pants", "bag", "bracelet"],
      uploads: true,
    });
  for (const f of ["inspo", "loading", "app"])
    w.eval(
      fs.readFileSync("static/" + f + ".js", "utf8") +
        (f === "app"
          ? "\nwindow.h={patch,startSearchView,showJob,poll,render,stopSearchView,setLook(v){look=v},getLook(){return look},board:referenceBoard};"
          : ""),
    );
  await flush();
  return { w, dom, h: w.h, $: (id) => w.document.getElementById(id) };
}
test("photo loading immediately shows reference/budget; photo-free shows chosen pieces", async () => {
  const { w, dom, h, $ } = await env();
  h.startSearchView({ fresh: true, reference: "blob:fixture", budget: 15000 });
  assert.equal($("progress").hidden, false);
  assert.equal($("progress-ref").hidden, false);
  assert.equal($("progress-budget").textContent, "$150.00");
  assert.equal($("progress").querySelector(".scan"), null);
  h.startSearchView({
    fresh: true,
    budget: 7500,
    components: [{ category: "bag", label: "Red shoulder bag" }],
  });
  assert.equal($("progress-ref").hidden, true);
  assert.match($("requested-pieces").textContent, /Red shoulder bag/);
  dom.window.close();
});
test("only actual response inventory creates crops; tentative/invalid/missing regions remain honest", async () => {
  const { dom, h, $ } = await env();
  h.startSearchView({
    fresh: true,
    reference: "https://example.invalid/reference.jpg",
    budget: 15000,
  });
  assert.equal($("loading-breakdown").querySelectorAll("article").length, 0);
  h.showJob({
    stage: "selecting",
    reference_components: components(),
    reference_relationships: [{ component_ids: ["shirt", "wrist"] }],
    quality_progress: {},
  });
  assert.equal($("loading-breakdown").querySelectorAll("article").length, 4);
  assert.match($("loading-breakdown").textContent, /Number and type unknown/);
  assert.match($("loading-breakdown").textContent, /Region unavailable/);
  assert.ok(
    [...$("loading-breakdown").querySelectorAll("img")].every(
      (i) => i.src === "https://example.invalid/reference.jpg",
    ),
  );
  assert.match(
    $("loading-breakdown").textContent,
    /Live corrections are unavailable/,
  );
  assert.equal(
    $("loading-breakdown").querySelector(".reference-actions button"),
    null,
  );
  const card = $("loading-breakdown").querySelector("article"),
    details = card.querySelector("details");
  details.open = true;
  h.showJob({
    stage: "refining",
    reference_components: [...components()].reverse(),
    quality_progress: {
      current_component_id: "bag",
      current_action: "RETRIEVE",
    },
  });
  assert.equal($("loading-breakdown").querySelector("article"), card);
  assert.equal(details.open, true);
  assert.match($("loading-breakdown").textContent, /Searching candidates/);
  assert.match(
    $("loading-breakdown").textContent,
    /awaiting assessed selections/,
  );
  dom.window.close();
});
test("failed image keeps labeled region footprint and broken crops never become product images", async () => {
  const { w, dom, h, $ } = await env();
  h.startSearchView({
    fresh: true,
    reference: "https://example.invalid/ref.jpg",
  });
  h.showJob({
    stage: "selecting",
    reference_components: components(),
    quality_progress: {},
  });
  const img = $("loading-breakdown").querySelector("img");
  img.dispatchEvent(new w.Event("error"));
  assert.match(
    img.closest(".reference-crop").textContent,
    /Reference image unavailable/,
  );
  assert.equal(img.hidden, true);
  dom.window.close();
});
test("same job has one poll loop; leave ignores in-flight result and retains resume", async () => {
  const { w, dom, h, $ } = await env();
  const d = deferred();
  let calls = 0;
  w.fetch = () => {
    calls++;
    return d.promise;
  };
  h.startSearchView({ fresh: true, budget: 15000 });
  const a = h.poll("job"),
    b = h.poll("job");
  assert.equal(a, b);
  await flush();
  assert.equal(calls, 1);
  $("leave-search").click();
  d.resolve(response({ id: "job", stage: "complete", look_id: "stale" }));
  await a;
  assert.equal(calls, 1);
  assert.equal(h.getLook(), null);
  assert.equal($("input-panel").hidden, false);
  assert.match($("notice").textContent, /did not cancel/);
  dom.window.close();
});
test("no overlapping advancing requests when navigation starts another job", async () => {
  const { w, dom, h } = await env();
  const d = deferred();
  let paths = [];
  w.fetch = async (path) => {
    paths.push(path);
    return paths.length === 1
      ? d.promise
      : response({ stage: "failed", error: "Provider failed" });
  };
  const old = h.poll("old");
  await flush();
  h.stopSearchView();
  const fresh = h.poll("new");
  await flush();
  assert.equal(paths.length, 1);
  d.resolve(response({ stage: "complete", look_id: "old-look" }));
  await Promise.all([old, fresh]);
  assert.deepEqual(paths, ["/api/jobs/old", "/api/jobs/new"]);
  assert.equal(h.getLook(), null);
  dom.window.close();
});
test("sign-out or navigation during final look GET cannot resurrect private result", async () => {
  const { w, dom, h, $ } = await env();
  const d = deferred();
  let count = 0;
  w.fetch = async () =>
    ++count === 1
      ? response({ stage: "complete", look_id: "fixture" })
      : d.promise;
  const p = h.poll("job");
  await flush();
  w.__auth.user = null;
  w.dispatchEvent(new w.CustomEvent("authchange", { detail: { user: null } }));
  d.resolve(response(saved()));
  await p;
  assert.equal(h.getLook(), null);
  assert.equal($("progress-ref").getAttribute("src"), null);
  assert.equal($("loading-breakdown").querySelector("article"), null);
  dom.window.close();
});
test("network failure retains inventory and retry checks saved job without clearing useful partials", async () => {
  const { w, dom, h, $ } = await env();
  h.startSearchView({ fresh: true, budget: 15000 });
  h.showJob({
    stage: "selecting",
    reference_components: components(),
    quality_progress: {},
  });
  w.fetch = async () => {
    throw new Error("Connection lost");
  };
  await h.poll("job");
  assert.equal($("search-problem").hidden, false);
  assert.equal($("loading-breakdown").querySelectorAll("article").length, 4);
  const d = deferred();
  w.fetch = () => d.promise;
  $("retry-search").click();
  await flush();
  assert.equal($("loading-breakdown").querySelectorAll("article").length, 4);
  h.stopSearchView();
  d.resolve(response({ stage: "selecting" }));
  await flush();
  dom.window.close();
});
test("provider failure retains breakdown and gives truthful new-request retry, not fake background work", async () => {
  const { w, dom, h, $ } = await env();
  w.fetch = async () =>
    response({
      stage: "failed",
      error: "AISUM timed out",
      reference_components: components(),
    });
  await h.poll("job");
  assert.match($("search-problem-text").textContent, /AISUM timed out/);
  assert.equal($("retry-search").textContent, "Use this request to retry");
  assert.equal(w.sessionStorage.getItem("activeJob"), null);
  $("retry-search").click();
  assert.equal($("input-panel").hidden, false);
  dom.window.close();
});
test("final saved result retains the same crop sheet, unknown states, and only acknowledged graphic priority", async () => {
  const { w, dom, h, $ } = await env();
  h.startSearchView({ fresh: true, reference: "blob:fixture" });
  h.showJob({ stage: "selecting", reference_components: components() });
  const sheet = h.board.root,
    card = sheet.querySelector("article");
  const look = saved();
  h.setLook(look);
  h.render();
  assert.equal($("result-breakdown").firstElementChild, sheet);
  assert.equal(sheet.querySelector("article"), card);
  assert.match(sheet.textContent, /Current subtotal: \$12.00/);
  assert.match(sheet.textContent, /Uncertain/);
  const input = sheet.querySelector('[aria-label="Graphic preference"]');
  input.value = "red lip print";
  const select = sheet.querySelector('[aria-label="Piece to prioritize"]');
  select.value = "shirt";
  let posted;
  const d = deferred();
  w.fetch = async (path, opts) => {
    posted = JSON.parse(opts.body);
    return d.promise;
  };
  sheet
    .querySelector("form")
    .dispatchEvent(new w.Event("submit", { cancelable: true }));
  await flush();
  assert.equal(posted.revision, 1);
  assert.equal(posted.groups[0].importance, 5);
  assert.equal(posted.groups[0].attributes.emblem, "red lip print");
  assert.equal(posted.groups[0].locked, undefined);
  assert.equal(posted.groups[0].must_match, undefined);
  assert.doesNotMatch(sheet.textContent, /Saved priority:/);
  const confirmed = saved();
  confirmed.revision = 2;
  Object.assign(confirmed.groups[0], {
    importance: 5,
    importance_override: true,
    attributes: { emblem: "red lip print" },
  });
  d.resolve(response(confirmed));
  await flush();
  await flush();
  assert.match(
    sheet.textContent,
    /Saved priority: White graphic shirt · graphic: red lip print/,
  );
  assert.equal(input.value, "red lip print");
  dom.window.close();
});
test("crop validation rejects malformed coordinates and reduced motion disables workspace animation", async () => {
  const { w, dom } = await env();
  for (const b of [
    null,
    [0, 0, 0, 1],
    [-0.1, 0, 0.5, 1],
    [0, 0, 2, 1],
    [0, 0, NaN, 1],
  ])
    assert.equal(w.OutfitLoading.validCrop(b), false);
  assert.equal(w.OutfitLoading.validCrop([0, 0, 0.5, 1]), true);
  const css = fs.readFileSync("static/style.css", "utf8");
  assert.match(
    css,
    /@media\s*\(prefers-reduced-motion:\s*reduce\)[\s\S]*animation:\s*none\s*!important/,
  );
  dom.window.close();
});
test("late creation response after sign-out cannot restore private active job", async () => {
  const { w, dom, $ } = await env();
  $("image-url").value = "https://example.invalid/reference.jpg";
  const d = deferred();
  let calls = 0;
  w.fetch = () => {
    calls++;
    return d.promise;
  };
  const pending = $("create-form").onsubmit(
    new w.Event("submit", { cancelable: true }),
  );
  await flush();
  assert.equal(calls, 1);
  w.__auth.user = null;
  w.dispatchEvent(new w.CustomEvent("authchange", { detail: { user: null } }));
  d.resolve(response({ id: "late-job" }));
  await pending;
  assert.equal(w.sessionStorage.getItem("activeJob"), null);
  assert.equal($("input-panel").hidden, false);
  assert.equal($("resume-search").hidden, true);
  dom.window.close();
});
test("leave during create preserves an acknowledged job for explicit resume without changing panels", async () => {
  const { w, dom, $ } = await env();
  $("image-url").value = "https://example.invalid/reference.jpg";
  const d = deferred();
  let calls = 0;
  w.fetch = () => {
    calls++;
    return d.promise;
  };
  const pending = $("create-form").onsubmit(
    new w.Event("submit", { cancelable: true }),
  );
  await flush();
  $("leave-search").click();
  d.resolve(response({ id: "saved-late-job" }));
  await pending;
  assert.equal(calls, 1);
  assert.equal(w.sessionStorage.getItem("activeJob"), "saved-late-job");
  assert.equal($("input-panel").hidden, false);
  assert.equal($("resume-search").hidden, false);
  dom.window.close();
});
test("starting photo loading preserves the create request and original blob preview", async () => {
  const { w, dom, h, $ } = await env();
  const photo = new w.File(["pixels"], "reference.jpg", { type: "image/jpeg" });
  Object.defineProperty($("photo"), "files", {
    value: [photo],
    configurable: true,
  });
  $("image-url").value = "https://example.invalid/reference.jpg";
  h.startSearchView({
    fresh: true,
    reference: "blob:reference",
    budget: 15000,
  });
  assert.equal($("photo").files[0], photo);
  assert.equal($("image-url").value, "https://example.invalid/reference.jpg");
  assert.equal($("progress-ref").getAttribute("src"), "blob:reference");
  dom.window.close();
});
test("photo-free backend inventory stays requested, with no empty image region", async () => {
  const { dom, h, $ } = await env();
  h.startSearchView({
    fresh: true,
    budget: 7500,
    components: [{ category: "bag", label: "Red bag" }],
  });
  h.showJob({
    stage: "searching",
    has_reference: false,
    requested_components: [{ category: "bag", label: "Red bag" }],
    reference_components: [
      { id: "bag", category: "bag", label: "Red bag", required: true },
    ],
  });
  assert.match($("stage").textContent, /Searching the pieces you requested/);
  assert.equal($("loading-breakdown").querySelector("img"), null);
  assert.match(
    $("loading-breakdown").textContent,
    /Requested piece · no reference photo/,
  );
  assert.match(
    $("loading-breakdown").textContent,
    /Requested · awaiting comparison/,
  );
  dom.window.close();
});
test("failed priority request never displays a new acknowledgement", async () => {
  const { w, dom, h, $ } = await env();
  h.setLook(saved());
  h.render();
  const root = h.board.root;
  root.querySelector('[aria-label="Graphic preference"]').value =
    "red lip print";
  w.fetch = async () => response({ detail: "Save unavailable" }, 503);
  root
    .querySelector("form")
    .dispatchEvent(new w.Event("submit", { cancelable: true }));
  await flush();
  await flush();
  assert.match(root.textContent, /Priority was not acknowledged/);
  assert.doesNotMatch(root.textContent, /Saved priority:/);
  dom.window.close();
});
test("narrow reference regions clip the source before letterboxing, preserving actual crop proportions", async () => {
  const { w, dom, h, $ } = await env();
  h.startSearchView({
    fresh: true,
    reference: "https://example.invalid/reference.jpg",
  });
  h.showJob({
    stage: "selecting",
    reference_components: [
      { id: "bag", category: "bag", crop: [0.1, 0.3, 0.3, 0.65] },
    ],
  });
  const img = $("loading-breakdown").querySelector("img");
  Object.defineProperty(img, "naturalWidth", { value: 100 });
  Object.defineProperty(img, "naturalHeight", { value: 200 });
  img.dispatchEvent(new w.Event("load"));
  const region = img.parentElement;
  assert.equal(region.className, "crop-region");
  assert.ok(Math.abs(parseFloat(region.style.width) - 60) < 0.001);
  assert.ok(Math.abs(parseFloat(region.style.height) - 210) < 0.001);
  assert.ok(Math.abs(parseFloat(img.style.left) + 30) < 0.001);
  assert.ok(Math.abs(parseFloat(img.style.top) + 180) < 0.001);
  dom.window.close();
});
test("a saved edit response after navigation cannot replace the loading/request workspace", async () => {
  const { w, dom, h, $ } = await env();
  h.setLook(saved());
  h.render();
  const d = deferred();
  w.fetch = () => d.promise;
  const pending = h.patch({ name: "Changed" });
  await flush();
  $("new-look").click();
  d.resolve(response({ ...saved(), revision: 2, name: "Changed" }));
  await pending;
  assert.equal($("input-panel").hidden, false);
  assert.equal(h.getLook().name, "Fixture only");
  dom.window.close();
});
test("conflict reload after navigation cannot restore the previous editor", async () => {
  const { w, dom, h, $ } = await env();
  h.setLook(saved());
  h.render();
  const d = deferred();
  let count = 0;
  w.fetch = async () =>
    ++count === 1 ? response({ detail: "Conflict" }, 409) : d.promise;
  const pending = h.patch({ name: "Changed" });
  await flush();
  $("new-look").click();
  d.resolve(response({ ...saved(), revision: 9 }));
  await pending;
  assert.equal($("input-panel").hidden, false);
  assert.equal(h.getLook().revision, 1);
  dom.window.close();
});
