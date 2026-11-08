process.chdir(require("node:path").resolve(__dirname, "../.."));
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { JSDOM } = require("jsdom");
const source = fs.readFileSync("static/app.js", "utf8");
function look(revision = 1) {
  const p = {
    id: "p",
    name: "Red handbag",
    price_cents: 1000,
    image_url: "https://example.invalid/b.jpg",
    purchase_url: "https://example.invalid/b",
    currency: "USD",
  };
  return {
    id: "fixture",
    revision,
    name: "Look",
    schema_version: 2,
    budget_cents: 2000,
    total_cents: 1000,
    feasible: true,
    groups: [
      {
        id: "bag",
        category: "bag",
        label: "red bag",
        included: true,
        owned: false,
        locked: false,
        quantity: 1,
        unit: "item",
        candidates: [p],
        selected_id: "p",
        attributes: {},
        must_match: [],
      },
    ],
    filters: [],
    warnings: [],
    purchases: [],
    purchase_verification: { status: "item_subtotal_only" },
  };
}
async function env() {
  const dom = new JSDOM(fs.readFileSync("static/index.html", "utf8"), {
    url: "https://example.invalid",
    runScripts: "outside-only",
  });
  const w = dom.window;
  w.CSS = { escape: (s) => s };
  w.scrollTo = () => {};
  w.eval(fs.readFileSync("static/inspo.js", "utf8"));
  w.eval(fs.readFileSync("static/loading.js", "utf8"));
  w.HTMLElement.prototype.getClientRects = function () {
    return [{}];
  };
  w.HTMLElement.prototype.showModal = function () {
    this.open = true;
  };
  w.HTMLElement.prototype.close = function () {
    this.open = false;
    this.dispatchEvent(new w.Event("close"));
  };
  w.__auth = { user: { uid: "fixture" }, token: async () => null };
  w.fetch = async () => ({
    ok: true,
    status: 200,
    json: async () => ({ categories: ["bag"], uploads: true }),
  });
  w.eval(
    source +
      "\nwindow.h={patch,edit,recoverComponent,openEditor,render,setLook(v){look=v},getLook(){return look},busy(){return busy}}",
  );
  await new Promise((r) => setImmediate(r));
  w.h.setLook(look());
  w.h.render();
  w.h.openEditor("bag");
  return { w, dom, h: w.h, $: (id) => w.document.getElementById(id) };
}
const flush = () => new Promise((r) => setImmediate(r));
test("pending save disables every drawer edit, including after close/reopen", async () => {
  const { w, dom, h, $ } = await env();
  let resolve;
  let calls = 0;
  w.fetch = () => {
    calls++;
    return new Promise((r) => (resolve = r));
  };
  const pending = h.edit(h.getLook().groups[0], { owned: true }, "Owned.");
  await flush();
  assert.equal($("editor-controls").disabled, true);
  const lock = Array.from($("editor-body").querySelectorAll("label"))
    .find((x) => x.textContent.includes("Lock this piece"))
    .querySelector("input");
  lock.click();
  assert.equal(lock.checked, false);
  assert.equal(calls, 1);
  $("editor").close();
  h.openEditor("bag");
  assert.equal($("editor-controls").disabled, true);
  const updated = look(2);
  updated.groups[0].owned = true;
  updated.total_cents = 0;
  resolve({ ok: true, status: 200, json: async () => updated });
  await pending;
  assert.equal(h.getLook().groups[0].owned, true);
  assert.equal($("editor-controls").disabled, false);
  assert.equal($("editor-save-state").textContent, "All changes saved");
  dom.window.close();
});
test("failed save restores confirmed checkbox and offers an in-dialog Retry", async () => {
  const { w, dom, h, $ } = await env();
  w.fetch = async () => ({
    ok: false,
    status: 503,
    json: async () => ({ detail: "Unavailable" }),
  });
  const checkbox = Array.from($("editor-body").querySelectorAll("label"))
    .find((x) => x.textContent.includes("Already own"))
    .querySelector("input");
  checkbox.click();
  await flush();
  await flush();
  const restored = Array.from($("editor-body").querySelectorAll("label"))
    .find((x) => x.textContent.includes("Already own"))
    .querySelector("input");
  assert.equal(restored.checked, false);
  assert.match($("editor-save-state").textContent, /restored/);
  assert.ok($("editor").contains($("notice")));
  assert.equal($("notice").querySelector("button").textContent, "Retry");
  const updated = look(2);
  updated.groups[0].owned = true;
  updated.total_cents = 0;
  w.fetch = async () => ({ ok: true, status: 200, json: async () => updated });
  $("notice").querySelector("button").click();
  await flush();
  await flush();
  assert.equal(h.getLook().groups[0].owned, true);
  assert.equal($("notice").querySelector("button").textContent, "Undo");
  dom.window.close();
});
test("revision conflict reloads newest state and never replays the stale edit", async () => {
  const { w, dom, h, $ } = await env();
  const calls = [];
  const latest = look(3);
  latest.groups[0].locked = true;
  w.fetch = async (path, opts) => {
    calls.push(opts.method);
    return opts.method === "PATCH"
      ? { ok: false, status: 409, json: async () => ({ detail: "Conflict" }) }
      : { ok: true, status: 200, json: async () => latest };
  };
  await h.edit(h.getLook().groups[0], { owned: true }, "Owned.");
  assert.deepEqual(calls, ["PATCH", "GET"]);
  assert.equal(h.getLook().revision, 3);
  assert.equal(h.getLook().groups[0].owned, false);
  assert.equal(h.getLook().groups[0].locked, true);
  assert.match($("notice").textContent, /Review the latest/);
  assert.equal($("notice").querySelector("button"), null);
  dom.window.close();
});
test("Undo feedback follows modal open/close and keyboard focus returns to tile", async () => {
  const { w, dom, h, $ } = await env();
  let requests = [];
  w.fetch = async (path, opts) => {
    const body = JSON.parse(opts.body);
    requests.push(body);
    const x = look(requests.length + 1);
    x.groups[0].owned = body.groups[0].owned;
    return { ok: true, status: 200, json: async () => x };
  };
  await h.edit(h.getLook().groups[0], { owned: true }, "Owned.");
  assert.ok($("editor").contains($("notice")));
  assert.ok($("editor").contains(w.document.activeElement));
  $("editor").close();
  assert.equal(w.document.activeElement.className.startsWith("tile"), true);
  assert.equal($("editor").contains($("notice")), false);
  h.openEditor("bag");
  $("notice").querySelector("button").click();
  await flush();
  await flush();
  assert.equal(requests[1].revision, 2);
  assert.equal(requests[1].groups[0].owned, false);
  dom.window.close();
});
test("over-budget meter caps ARIA value and announces actual overage", async () => {
  const { dom, h, $ } = await env();
  const x = look();
  x.total_cents = 2500;
  x.feasible = false;
  h.setLook(x);
  h.render();
  const meter = $("totals").querySelector('[role="meter"]');
  assert.equal(meter.getAttribute("aria-valuenow"), "100");
  assert.match(
    meter.getAttribute("aria-valuetext"),
    /125%.*\$5.00 over budget/,
  );
  dom.window.close();
});

test("response after sign-out cannot resurrect the private look", async () => {
  const { w, dom, h } = await env();
  let resolve;
  w.fetch = () => new Promise((r) => (resolve = r));
  const p = h.edit(h.getLook().groups[0], { owned: true }, "Owned.");
  await flush();
  h.setLook(null);
  w.__auth.user = null;
  resolve({ ok: true, status: 200, json: async () => look(2) });
  await p;
  assert.equal(h.getLook(), null);
  assert.equal(h.busy(), false);
  dom.window.close();
});
test("conflict followed by failed reload keeps confirmed state and requests reopening", async () => {
  const { w, dom, h, $ } = await env();
  let calls = 0;
  w.fetch = async () => {
    calls++;
    return {
      ok: false,
      status: calls === 1 ? 409 : 503,
      json: async () => ({ detail: "Unavailable" }),
    };
  };
  await h.edit(h.getLook().groups[0], { owned: true }, "Owned.");
  assert.equal(h.getLook().revision, 1);
  assert.equal(h.getLook().groups[0].owned, false);
  assert.match($("notice").textContent, /close and reopen/);
  assert.equal($("notice").querySelector("button"), null);
  dom.window.close();
});

test("backend-rejected shoes never appear as selectable bag alternatives", async () => {
  const { dom, h, $ } = await env();
  const x = look();
  x.groups[0].candidates.push({
    id: "shoe",
    name: "Pointed heel pumps shoes",
    price_cents: 800,
    image_url: "https://example.invalid/shoe.jpg",
    purchase_url: "https://example.invalid/shoe",
  });
  x.rejected_candidates = [
    {
      component_id: "bag",
      product_id: "shoe",
      reasons: ["wrong_component_type"],
    },
  ];
  h.setLook(x);
  h.render();
  h.openEditor("bag");
  assert.equal(
    $("editor-body").textContent.includes("Pointed heel pumps shoes"),
    false,
  );
  dom.window.close();
});

test("Tab and Shift+Tab explicitly wrap within the drawer", async () => {
  const { w, dom, $ } = await env();
  const controls = [
    ...$("editor").querySelectorAll(
      "button, input, select, textarea, a[href], [tabindex='0']",
    ),
  ].filter((n) => !n.matches(":disabled"));
  const first = controls[0],
    last = controls.at(-1);
  last.focus();
  last.dispatchEvent(
    new w.KeyboardEvent("keydown", {
      key: "Tab",
      bubbles: true,
      cancelable: true,
    }),
  );
  assert.equal(w.document.activeElement, first);
  first.dispatchEvent(
    new w.KeyboardEvent("keydown", {
      key: "Tab",
      shiftKey: true,
      bubbles: true,
      cancelable: true,
    }),
  );
  assert.equal(w.document.activeElement, last);
  dom.window.close();
});

test("missing-piece recovery sends revision without changing budget", async () => {
  const { w, dom, h } = await env();
  const before = look();
  before.groups[0].candidates = [];
  before.groups[0].selected_id = null;
  before.groups[0].retrieval_state = "candidates_rejected";
  before.missing_components = [
    { component_id: "bag", category: "bag", missing_quantity: 1 },
  ];
  before.feasible = false;
  h.setLook(before);
  h.render();
  assert.match(w.document.body.textContent, /Returned listings were rejected/);
  let request;
  w.fetch = async (url, options) => {
    request = { url, body: JSON.parse(options.body) };
    return { ok: true, json: async () => look(3) };
  };
  await h.recoverComponent("bag");
  assert.equal(request.url, "/api/looks/fixture/recover");
  assert.deepEqual(request.body, { revision: 1, component_id: "bag" });
  assert.equal(h.getLook().budget_cents, 2000);
  assert.equal(h.busy(), false);
  dom.window.close();
});
test("failed recovery reloads reserved revision before next edit", async () => {
  const { w, dom, h } = await env();
  let calls = 0;
  w.fetch = async () =>
    ++calls === 1
      ? {
          ok: false,
          status: 503,
          json: async () => ({ detail: "Search timed out" }),
        }
      : { ok: true, json: async () => look(2) };
  await h.recoverComponent("bag");
  assert.equal(h.getLook().revision, 2);
  assert.equal(h.getLook().groups[0].selected_id, "p");
  assert.equal(h.busy(), false);
  dom.window.close();
});

test("explicit closer feedback is reference scoped and never changes budget", async () => {
  const { w, dom, h } = await env();
  let request;
  w.fetch = async (url, options) => {
    request = { url, body: JSON.parse(options.body) };
    return { ok: true, json: async () => look(2) };
  };
  const closer = Array.from(w.document.querySelectorAll("button")).find(
    (b) => b.textContent === "Wrong graphic",
  );
  assert.ok(closer);
  closer.click();
  await flush();
  await flush();
  assert.equal(request.url, "/api/looks/fixture/feedback");
  assert.equal(request.body.action, "wrong_graphic");
  assert.equal(request.body.component_id, "bag");
  assert.equal(request.body.product_id, "p");
  assert.equal(request.body.revision, 1);
  assert.equal(request.body.budget, undefined);
  assert.equal(h.getLook().budget_cents, 2000);
  assert.match(
    w.document.getElementById("notice").textContent,
    /Reference feedback saved/,
  );
  dom.window.close();
});

test("simple piece picker submits without requiring an image", async () => {
  const { w, dom, $ } = await env();
  $("new-look").click();
  [...$("piece-chips").children].find((b) => b.textContent === "+ Bag").click();
  $("pieces").querySelector("input").value = "red shoulder bag";
  let request;
  w.fetch = async (path, options) => {
    if (path === "/api/me/looks")
      return { ok: true, status: 200, json: async () => [] };
    if (path === "/api/looks") {
      request = JSON.parse(options.body);
      return { ok: true, status: 202, json: async () => ({ id: "new-job" }) };
    }
    return {
      ok: true,
      status: 200,
      json: async () => ({ stage: "failed", error: "fixture stop" }),
    };
  };
  await $("create-form").onsubmit({ preventDefault() {} });
  assert(request);
  assert.equal(request.image_url, undefined);
  assert.equal(request.components[0].category, "bag");
  assert.equal(request.components[0].label, "red shoulder bag");
  dom.window.close();
});

test("advanced component picker also permits a no-photo request", async () => {
  const { w, dom, $ } = await env();
  $("new-look").click();
  $("add-component").click();
  $("component-inputs").querySelector("select").value = "bag";
  let request;
  w.fetch = async (path, options) => {
    if (path === "/api/me/looks")
      return { ok: true, status: 200, json: async () => [] };
    if (path === "/api/looks") {
      request = JSON.parse(options.body);
      return { ok: true, status: 202, json: async () => ({ id: "new-job" }) };
    }
    return {
      ok: true,
      status: 200,
      json: async () => ({ stage: "failed", error: "fixture stop" }),
    };
  };
  await $("create-form").onsubmit({ preventDefault() {} });
  assert(request);
  assert.equal(request.components[0].category, "bag");
  assert.equal(request.image_url, undefined);
  dom.window.close();
});

test("inspiration filtering and choosing a photo retain recovery UI", async () => {
  const { w, dom, $ } = await env();
  $("inspo-nav").click();
  assert.equal($("inspo-panel").hidden, false);
  assert.equal($("editor").open, false);
  assert($("inspo-grid").children.length > 0);
  [...$("inspo-filters").children]
    .find((b) => b.textContent === "Minimal")
    .click();
  assert(
    [...$("inspo-grid").querySelectorAll(".inspo-tag")].every(
      (n) => n.textContent === "Minimal",
    ),
  );
  $("inspo-grid").querySelector(".inspo-pick").click();
  assert.equal($("input-panel").hidden, false);
  assert($("image-url").value.startsWith("https://images.unsplash.com/"));
  assert($("editor-controls"));
  assert($("component-inputs"));
  dom.window.close();
});
