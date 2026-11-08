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
          ? "\nwindow.h={patch,startSearchView,showJob,poll,render,stopSearchView,setLook(v){look=v},getLook(){return look}};"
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
test("diagnostic inventory never renders in loading or results", async () => {
  const { dom, h, $ } = await env();
  h.startSearchView({ fresh: true, reference: "blob:fixture", budget: 15000 });
  h.showJob({ stage: "selecting", reference_components: components() });
  assert.equal($("progress").querySelector(".reference-breakdown"), null);
  assert.equal($("loading-breakdown"), null);
  assert.doesNotMatch(
    $("progress").textContent,
    /Reference breakdown|needs review|backend returns/,
  );
  h.setLook(saved());
  h.render();
  assert.equal($("result-breakdown"), null);
  assert.equal($("look-panel").querySelector(".contact-sheet"), null);
  assert.match($("totals").textContent, /Matched items subtotal/);
  assert.match($("result-state").textContent, /missing/i);
  dom.window.close();
});

test("failed reference preview leaves the search and budget usable", async () => {
  const { w, dom, h, $ } = await env();
  h.startSearchView({ fresh: true, reference: "blob:fixture", budget: 15000 });
  $("progress-ref").dispatchEvent(new w.Event("error"));
  assert.equal($("progress-ref").hidden, true);
  assert.match($("requested-pieces").textContent, /search can continue/);
  assert.equal($("progress-budget").textContent, "$150.00");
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
  assert.equal($("loading-breakdown"), null);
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
  assert.equal($("loading-breakdown"), null);
  const d = deferred();
  w.fetch = () => d.promise;
  $("retry-search").click();
  await flush();
  assert.equal($("loading-breakdown"), null);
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
test("saved result preserves budget and lightweight missing-piece correction without inventory questions", async () => {
  const { dom, h, $ } = await env();
  h.setLook(saved());
  h.render();
  assert.equal($("look-budget").value, "150.00");
  assert.match($("result-state").textContent, /Add a missing reference piece/);
  assert.equal(
    $("look-panel").querySelector('[aria-label="Piece to prioritize"]'),
    null,
  );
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
test("photo-free search shows requested pieces without diagnostic crops", async () => {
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
    reference_components: components(),
  });
  assert.match($("stage").textContent, /Searching the pieces you requested/);
  assert.match($("requested-pieces").textContent, /Red bag/);
  assert.equal($("progress").querySelector(".reference-crop"), null);
  dom.window.close();
});

test("stages advance only from responses and expose no candidate totals", async () => {
  const { dom, h, $ } = await env();
  h.startSearchView({ fresh: true, budget: 15000 });
  h.showJob({ stage: "searching" });
  assert.equal(
    $("steps").querySelector('[aria-current="step"]').dataset.step,
    "searching",
  );
  h.showJob({ stage: "selecting" });
  assert.equal(
    $("steps").querySelector('[aria-current="step"]').dataset.step,
    "selecting",
  );
  assert.doesNotMatch($("progress").textContent, /Current subtotal|100%|ETA/);
  dom.window.close();
});

test("loading has compact factual stages and no diagnostic asset containers", async () => {
  const { dom, $ } = await env();
  assert.deepEqual(
    [...$("steps").children].map((n) => n.textContent),
    ["Identify pieces", "Find candidates", "Compare details", "Check budget"],
  );
  assert.equal($("progress").querySelector(".contact-sheet"), null);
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
test("desktop camera entry and cancellation release the stream; denied access keeps upload usable", async () => {
  const { w, dom, $ } = await env();
  w.matchMedia = () => ({ matches: false });
  let stopped = 0,
    requested;
  Object.defineProperty(w.navigator, "mediaDevices", {
    value: {
      getUserMedia: async (options) => {
        requested = options;
        return {
          getTracks: () => [
            {
              stop() {
                stopped++;
              },
            },
          ],
        };
      },
    },
    configurable: true,
  });
  $("take-photo").click();
  await flush();
  assert.equal($("camera-dialog").open, true);
  assert.ok(requested.video);
  $("camera-cancel").click();
  assert.equal(stopped, 1);
  assert.equal($("camera-video").srcObject, null);
  Object.defineProperty(w.navigator, "mediaDevices", {
    value: {
      getUserMedia: async () => {
        throw new Error("denied");
      },
    },
    configurable: true,
  });
  $("take-photo").click();
  await flush();
  assert.equal($("camera-dialog").open, false);
  assert.match($("notice").textContent, /upload a photo instead/);
  assert.equal($("photo").disabled, false);
  w.matchMedia = () => ({ matches: true });
  let nativeCamera = 0;
  $("camera").click = () => nativeCamera++;
  $("take-photo").click();
  await flush();
  assert.equal(nativeCamera, 1);
  assert.equal($("camera").getAttribute("capture"), "environment");
  dom.window.close();
});
