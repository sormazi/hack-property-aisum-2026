const $ = (id) => document.getElementById(id);
const money = (c) =>
  c == null
    ? "Unavailable"
    : new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
      }).format(c / 100);
let look = null,
  seed = null,
  localReference = null,
  categories = [],
  providerStatuses = [],
  busy = false,
  pollGeneration = 0;
const sharedToken = location.pathname.startsWith("/shared/")
  ? location.pathname.split("/")[2]
  : null;
function node(tag, text, cls) {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function button(text, fn, cls) {
  const n = node("button", text, cls);
  n.type = "button";
  n.onclick = () => Promise.resolve(fn()).catch(error);
  return n;
}
function image(url, alt) {
  const n = document.createElement("img");
  n.src = url;
  n.alt = alt;
  n.loading = "lazy";
  n.referrerPolicy = "no-referrer";
  // Keep the layout intact: swap a broken image for a same-sized placeholder.
  n.onerror = () =>
    n.replaceWith(node("span", "Image unavailable", "img-missing"));
  return n;
}
let noticeTimer;
// Toast at the bottom of the screen. `action` ({text, fn}) adds a button such as Undo.
function message(text, isError = false, action) {
  placeNotice();
  const n = $("notice");
  clearTimeout(noticeTimer);
  n.replaceChildren(node("span", text));
  if (action)
    n.append(
      button(action.text, () => {
        n.hidden = true;
        return action.fn();
      }),
    );
  n.className = isError ? "notice error" : "notice";
  n.hidden = false;
  if (isError || action) return; // Keep errors and Undo available until acted on.
  noticeTimer = setTimeout(
    () => {
      n.classList.add("leaving");
      noticeTimer = setTimeout(() => (n.hidden = true), 300);
    },
    isError ? 12000 : action ? 7000 : 3500,
  );
}
function placeNotice() {
  const parent = $("editor").open
    ? $("editor-feedback")
    : document.querySelector("main");
  parent.append($("notice"));
}
$("notice").onclick = (e) => {
  if (e.target === $("notice")) $("notice").hidden = true;
};
// One tile per piece on the outfit board; tapping it opens the edit drawer.
function tile(g) {
  const p = g.candidates.find((x) => x.id === g.selected_id);
  const t = node("button", null, "tile" + (g.included ? "" : " excluded"));
  t.type = "button";
  t.dataset.id = g.id;
  t.onclick = () => openEditor(g.id);
  t.append(
    p ? image(p.image_url, "") : node("span", "No match", "img-missing"),
  );
  const meta = node("span", null, "tile-meta");
  meta.append(
    node("span", g.category, "tile-cat"),
    node(
      "strong",
      !g.included
        ? "Excluded"
        : g.owned
          ? "Owned · $0"
          : p
            ? money(p.price_cents)
            : "Review",
    ),
  );
  t.append(meta);
  if (g.locked) t.append(node("span", "Locked", "tile-badge"));
  t.setAttribute(
    "aria-label",
    `${g.label}: ${p ? p.name : "no match"}. ${g.included ? "" : "Excluded. "}Edit piece`,
  );
  return t;
}
function error(e) {
  message(e.message || "Something went wrong. Please try again.", true);
}
async function api(path, body, method) {
  const token = await window.__auth?.token();
  const r = await fetch(path, {
    method: method || (body ? "POST" : "GET"),
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(body && !(body instanceof FormData)
        ? { "Content-Type": "application/json" }
        : {}),
    },
    body: body
      ? body instanceof FormData
        ? body
        : JSON.stringify(body)
      : undefined,
  });
  if (!r.ok) {
    let v;
    try {
      v = await r.json();
    } catch {}
    const failure = new Error(
      typeof v?.detail === "string"
        ? v.detail
        : `Request failed (${r.status}). Please try again.`,
    );
    failure.status = r.status;
    throw failure;
  }
  return r.status === 204 ? null : r.json();
}
function signed() {
  if (!window.__auth?.user) {
    message("Sign in with Google to create, save, or edit a personal look.");
    $("gate-signin").focus();
    return false;
  }
  return true;
}
function panel(id) {
  if (id !== "progress" && searchActive) stopSearchView();
  for (const n of [
    "input-panel",
    "progress",
    "look-panel",
    "library-panel",
    "shared-panel",
    "inspo-panel",
  ])
    $(n).hidden = n !== id;
  if (id !== "look-panel" && $("editor").open) $("editor").close();
}
function setBusy(on) {
  busy = on;
  $("create").disabled = on;
  $("look-panel").inert = on;
  $("editor-controls").disabled = on;
  $("editor").setAttribute("aria-busy", String(on));
  for (const b of $("notice").querySelectorAll("button")) b.disabled = on;
}
function saveState(text) {
  $("save-state").textContent = text;
  $("editor-save-state").textContent = text;
}
// Every edit is saved immediately. `undo` is the PATCH body that restores the previous
// values; when given, the confirmation toast offers an Undo button.
async function patch(data, undo, label) {
  if (!signed()) return;
  if (busy) {
    render();
    message(
      "A save is in progress. Wait until saving finishes, then try your edit again.",
      true,
    );
    return;
  }
  const lookId = look.id;
  const editGeneration = pollGeneration;
  setBusy(true);
  saveState("Saving…");
  try {
    const confirmed = await api(
      "/api/looks/" + look.id,
      { revision: look.revision, ...data },
      "PATCH",
    );
    if (
      !look ||
      look.id !== lookId ||
      editGeneration !== pollGeneration ||
      !window.__auth?.user
    )
      return;
    look = confirmed;
    render();
    saveState("All changes saved");
    if (label)
      message(label, false, undo && { text: "Undo", fn: () => patch(undo) });
    return confirmed;
  } catch (e) {
    if (
      !look ||
      look.id !== lookId ||
      editGeneration !== pollGeneration ||
      !window.__auth?.user
    )
      return;
    // Failed controls must never look persisted. A conflict reloads the server's
    // newer revision; never replay an old draft over somebody else's changes.
    if (e.status === 409) {
      try {
        const latest = await api("/api/looks/" + lookId);
        if (
          !look ||
          look.id !== lookId ||
          editGeneration !== pollGeneration ||
          !window.__auth?.user
        )
          return;
        look = latest;
        render();
        saveState("Latest saved version loaded");
        message(
          "Your edit was not saved: " +
            e.message +
            ". Review the latest saved values and try again.",
          true,
        );
      } catch {
        if (
          !look ||
          look.id !== lookId ||
          editGeneration !== pollGeneration ||
          !window.__auth?.user
        )
          return;
        render();
        saveState("Could not load latest version");
        message(
          "Conflict: close and reopen this look to load its latest saved version.",
          true,
        );
      }
    } else {
      render();
      saveState("Not saved — restored last confirmed values");
      message(e.message || "Save failed.", true, {
        text: "Retry",
        fn: () => (look?.id === lookId ? patch(data, undo, label) : undefined),
      });
    }
  } finally {
    setBusy(false);
  }
}
// Change fields on one group, remembering the old values for Undo.
function edit(g, fields, label) {
  const old = Object.fromEntries(Object.keys(fields).map((k) => [k, g[k]]));
  return patch(
    { groups: [{ id: g.id, ...fields }] },
    { groups: [{ id: g.id, ...old }] },
    label,
  );
}
let openGroup = null;
function openEditor(id) {
  openGroup = id;
  fillEditor();
  if (!$("editor").open) $("editor").showModal();
  placeNotice();
  $("editor-controls").disabled = busy;
}
function fillEditor() {
  const g = look?.groups.find((x) => x.id === openGroup);
  const section = g && sections.get(g.id);
  if (!section) {
    if ($("editor").open) $("editor").close();
    return;
  }
  $("editor-title").textContent = g.label;
  $("editor-total").textContent =
    `Total ${money(look.total_cents)} of ${money(look.budget_cents)}`;
  $("editor-body").replaceChildren(section);
  // Re-rendering replaces the focused control; keep focus inside the open drawer.
  if ($("editor").open && !$("editor").contains(document.activeElement))
    $("editor-title").focus();
}
let sections = new Map();
function check(text, value, fn) {
  const l = node("label", null, "check");
  const i = document.createElement("input");
  i.type = "checkbox";
  i.checked = value;
  i.onchange = () => Promise.resolve(fn(i.checked)).catch(error);
  l.append(i, document.createTextNode(text));
  return l;
}
function product(p, owned = false) {
  const card = node("div", null, "product");
  card.append(image(p.image_url, p.name));
  const info = node("div");
  info.append(node("h3", p.name), node("p", money(p.price_cents), "price"));
  if (owned)
    info.append(
      node("p", "Already owned · $0 new-purchase cost", "owned-note"),
    );
  const link = node("a", "View at store ↗");
  link.href = p.purchase_url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  info.append(link);
  if (p.source === "text")
    info.append(node("p", "Lower-price text alternative", "muted"));
  card.append(info);
  return { card, info };
}
const BODY_KEY = "outfitMannequinBody";
const HOLOGRAM_SLOTS = {
  head: "Hat",
  face: "Glasses",
  torso: "Top",
  outer: "Outer",
  full: "Full body",
  legs: "Bottom",
  feet: "Shoes",
};
function readMannequinBody() {
  try {
    return localStorage.getItem(BODY_KEY) === "female" ? "female" : "male";
  } catch {
    return "male";
  }
}
function setMannequinBody(choice) {
  try {
    localStorage.setItem(BODY_KEY, choice);
  } catch {}
  $("body-male").setAttribute("aria-pressed", String(choice === "male"));
  $("body-female").setAttribute("aria-pressed", String(choice === "female"));
  window.__hologram?.setBody(choice);
}
function renderHologram() {
  window.__hologram?.mount($("hologram-mount"));
  const slots = window.outfitSlots ? window.outfitSlots(look) : [];
  const total = window.outfitEligibleCount
    ? window.outfitEligibleCount(look)
    : slots.length;
  const list = $("hologram-pieces");
  list.replaceChildren();
  if (!slots.length)
    list.append(node("li", "No selected pieces yet.", "muted"));
  for (const s of slots) {
    const item = node("li");
    item.append(
      node("span", HOLOGRAM_SLOTS[s.slot] || s.slot, "slot"),
      node("span", s.name, "name"),
    );
    list.append(item);
  }
  $("hologram-more").hidden = total <= 6;
  $("hologram-more").textContent =
    total > 6 ? `Showing 6 of ${total} pieces.` : "";
  window.__hologramSlots = slots;
  window.__hologramLookId = look.id;
  window.__hologram?.update(slots, look.id);
}
function render() {
  panel("look-panel");
  $("look-name").value = look.name;
  $("look-budget").value = (look.budget_cents / 100).toFixed(2);
  $("revoke").hidden = !look.share_hash;
  $("share-box").hidden = true;
  $("reference").hidden = true;
  const ref = localReference || look.reference_url;
  $("result-breakdown").append(referenceBoard.root);
  referenceBoard.result(look, ref);
  if (ref) {
    $("reference").src = ref;
    $("reference").hidden = false;
    $("reference-note").textContent =
      "Reference stays private and is omitted from view links.";
  } else
    $("reference-note").textContent = look.filters?.some(
      (f) => f.status === "no_reference",
    )
      ? "Created from the pieces you chose, without a photo."
      : "The uploaded reference was deleted after processing. The saved product selections remain available.";
  const t = $("totals");
  const spent =
    look.budget_basis === "delivered"
      ? (look.purchase_verification?.delivered_total_cents ?? look.total_cents)
      : look.total_cents;
  const ratio = look.budget_cents ? spent / look.budget_cents : 0;
  const meter = node(
    "div",
    null,
    "meter" + (ratio > 1 ? " over" : ratio > 0.9 ? " close" : ""),
  );
  meter.setAttribute("role", "meter");
  meter.setAttribute("aria-label", "Budget used");
  meter.setAttribute("aria-valuemin", "0");
  meter.setAttribute("aria-valuemax", "100");
  meter.setAttribute(
    "aria-valuenow",
    String(Math.max(0, Math.min(100, Math.round(ratio * 100)))),
  );
  meter.setAttribute(
    "aria-valuetext",
    `${Math.round(ratio * 100)}% of budget${ratio > 1 ? `; ${money(spent - look.budget_cents)} over budget` : ""}`,
  );
  const fill = node("span");
  fill.style.width = Math.min(100, ratio * 100) + "%";
  meter.append(fill);
  const legend = node("div", null, "meter-legend");
  legend.append(
    node("span", Math.round(ratio * 100) + "% of budget"),
    node("span", money(look.budget_cents)),
  );
  t.replaceChildren(
    node("span", "New-purchase subtotal"),
    node("strong", money(look.total_cents)),
    meter,
    legend,
    node(
      "p",
      look.feasible
        ? `${money(look.budget_cents - (look.budget_basis === "delivered" ? look.purchase_verification.delivered_total_cents : look.total_cents))} remaining`
        : `Budget: ${money(look.budget_cents)}`,
    ),
    node("p", "Listed prices · excludes shipping and taxes", "muted"),
  );
  if (look.purchase_verification?.delivered_total_cents != null)
    t.append(
      node(
        "p",
        "Confirmed delivered total: " +
          money(look.purchase_verification.delivered_total_cents),
      ),
    );
  const state = $("result-state");
  state.replaceChildren();
  if (!look.groups.length) {
    state.append(
      node("h2", "No fashion items found"),
      node(
        "p",
        look.filters?.[0]?.note ||
          "Try a clear full-outfit photo with visible clothing, shoes, or accessories.",
      ),
      button("Try another photo", () => panel("input-panel")),
    );
  } else if (!look.feasible) {
    const unconfirmed =
      look.budget_basis === "delivered" &&
      look.purchase_verification?.status !== "delivered_cost_confirmed";
    state.append(
      node(
        "h2",
        unconfirmed
          ? "Delivered cost is unconfirmed"
          : look.match_status === "incomplete"
            ? "Required components are missing"
            : "A complete look does not fit yet",
      ),
    );
    state.append(
      node(
        "p",
        unconfirmed
          ? "The listed subtotal does not confirm shipping, tax, size availability or US delivery. Your budget is unchanged."
          : look.minimum_cents == null
            ? "At least one required component has no eligible alternative. Review missing components and rejected listings below."
            : `Complete ${look.budget_basis === "delivered" ? "delivered total" : "listed subtotal"} found: ${money(look.budget_basis === "delivered" ? look.purchase_verification.delivered_total_cents : look.minimum_cents)}. Your budget remains ${money(look.budget_cents)}. Exclude a component, use an owned piece or explicitly apply a different budget.`,
      ),
    );
  } else {
    state.append(
      node("h2", "Your selected look"),
      node(
        "p",
        "Tap any piece to swap it, exclude it, lock it, or mark it as already owned. Changes save automatically.",
      ),
    );
  }
  showEvidence(state);
  for (const w of look.warnings || []) state.append(node("p", w, "muted"));
  sections = new Map();
  $("groups").replaceChildren();
  for (const g of look.groups) $("groups").append(tile(g));
  for (const g of look.groups) {
    const section = node(
      "section",
      null,
      "category" + (g.included ? "" : " excluded"),
    );
    const head = node("div", null, "category-header");
    const cat = document.createElement("select");
    cat.setAttribute("aria-label", `Category for ${g.label}`);
    for (const c of categories.includes(g.category)
      ? categories
      : [g.category, ...categories]) {
      const o = node("option", c);
      o.value = c;
      cat.append(o);
    }
    cat.value = g.category;
    cat.onchange = () =>
      edit(
        g,
        { category: cat.value },
        `Category changed to ${cat.value}.`,
      ).catch(error);
    head.append(
      check("Include in look", g.included, (v) =>
        edit(
          g,
          { included: v },
          v ? "Piece included." : "Piece excluded from the total.",
        ),
      ),
      cat,
    );
    section.append(head, node("p", g.label, "muted"));
    if (g.category === "shoe" && g.included) {
      const other = look.groups.find(
        (x) => x.id !== g.id && x.category === "shoe" && x.included,
      );
      if (other)
        section.append(
          button(
            `Combine with ${other.label} (component ${other.id}) as one pair`,
            () =>
              patch(
                { groups: [{ id: g.id, pair_with: other.id }] },
                null,
                "Shoes combined as one pair.",
              ),
          ),
        );
    }
    if (look.schema_version === 2) {
      const settings = node("details", null, "component-settings");
      settings.append(node("summary", "Quantity and must-match details"));
      settings.append(
        check("Required in complete outfit", g.required !== false, (v) =>
          edit(g, { required: v }, "Outfit requirement saved."),
        ),
      );
      const priority = document.createElement("select");
      priority.setAttribute("aria-label", "Importance for " + g.label);
      const automatic = node("option", "Automatic priority");
      automatic.value = "auto";
      priority.append(automatic);
      for (let i = 1; i <= 5; i++) {
        const o = document.createElement("option");
        o.value = i;
        o.textContent = "Importance " + i;
        priority.append(o);
      }
      priority.value = g.importance_override ? g.importance || 1 : "auto";
      priority.onchange = () =>
        edit(
          g,
          priority.value === "auto"
            ? { automatic_importance: true }
            : {
                importance: Number(priority.value),
                automatic_importance: false,
              },
          "Component importance saved.",
        );
      settings.append(priority);
      const referenceLabel = document.createElement("input");
      referenceLabel.value = g.label;
      referenceLabel.maxLength = 160;
      referenceLabel.setAttribute(
        "aria-label",
        "Reference description for " + g.label,
      );
      const features = {};
      for (const key of [
        "color",
        "shape",
        "proportions",
        "strap_style",
        "pattern",
        "placement",
      ]) {
        const input = document.createElement("input");
        input.value = g.reference_features?.[key] || "";
        input.maxLength = 160;
        input.placeholder = "Unknown";
        input.setAttribute(
          "aria-label",
          "Reference " + key.replaceAll("_", " "),
        );
        features[key] = input;
        settings.append(
          node("label", "Observed " + key.replaceAll("_", " ")),
          input,
        );
      }
      settings.append(
        referenceLabel,
        button("Save reference correction", () =>
          patch(
            {
              groups: [
                {
                  id: g.id,
                  label: referenceLabel.value,
                  reference_features: Object.fromEntries(
                    Object.entries(features).map(([k, v]) => [
                      k,
                      v.value.trim() || null,
                    ]),
                  ),
                },
              ],
            },
            null,
            "Reference correction saved. Use Search again to recover this piece.",
          ),
        ),
      );
      const quantity = document.createElement("input");
      quantity.type = "number";
      quantity.min = "1";
      quantity.max = "10";
      quantity.value = g.quantity || 1;
      quantity.setAttribute("aria-label", "Quantity for " + g.label);
      settings.append(
        node("label", "Required quantity (" + (g.unit || "item") + ")"),
        quantity,
      );
      const inputs = {};
      const musts = {};
      for (const key of [
        "color",
        "color_placement",
        "silhouette",
        "pattern",
        "emblem",
        "material_appearance",
      ]) {
        const label = node(
          "label",
          key.replaceAll("_", " ") + " (unknown if blank)",
        );
        const input = document.createElement("input");
        input.value = g.attributes?.[key] || "";
        input.setAttribute("aria-label", key + " for " + g.label);
        label.append(input);
        inputs[key] = input;
        const required = check(
          "Must match " + key.replaceAll("_", " "),
          (g.must_match || []).includes(key),
          () => {},
        );
        musts[key] = required.querySelector("input");
        settings.append(label, required);
      }
      for (const key of ["character", "version"]) {
        const required = check(
          "Must match confirmed " + key,
          (g.must_match || []).includes(key),
          () => {},
        );
        musts[key] = required.querySelector("input");
        settings.append(required);
      }
      settings.append(
        button("Apply component details", () =>
          patch(
            {
              groups: [
                {
                  id: g.id,
                  quantity: Number(quantity.value),
                  attributes: Object.fromEntries(
                    Object.entries(inputs).map(([k, n]) => [
                      k,
                      n.value.trim() || null,
                    ]),
                  ),
                  must_match: Object.entries(musts)
                    .filter(([k, n]) => n.checked)
                    .map(([k]) => k),
                },
              ],
            },
            null,
            "Component details applied.",
          ),
        ),
      );
      section.append(
        settings,
        node("p", `Required: ${g.quantity || 1} ${g.unit || "item"}.`, "muted"),
      );
    }
    const p = g.candidates.find((p) => p.id === g.selected_id);
    if (p) {
      const { card, info } = product(p, g.owned);
      if (look.schema_version === 2) {
        info.append(
          node(
            "p",
            `Listing quantity: ${g.selected_purchase_quantity || 1}. Unit listed price shown.`,
            "muted",
          ),
        );
        if (p.bundle)
          info.append(
            node(
              "p",
              "Bundle purchased once across its covered components; do not add the repeated cards together.",
              "muted",
            ),
          );
      }
      const actions = node("div", null, "actions");
      actions.append(
        check("Lock this piece", g.locked, (v) =>
          edit(g, { locked: v }, v ? "Piece locked." : "Piece unlocked."),
        ),
        check("Already own this", g.owned, (v) =>
          edit(
            g,
            { owned: v },
            v ? "Marked as owned · $0 new cost." : "No longer marked as owned.",
          ),
        ),
      );
      const list = node("div", null, "candidates");
      actions.append(
        button("Use in a new look", () => {
          seed = { lookId: look.id, groupId: g.id };
          $("seed-label").textContent = `Starting with: ${p.name}`;
          $("seed-label").hidden = false;
          panel("input-panel");
        }),
      );
      info.append(actions, visualEvidence(p, g), feedbackControls(g, p));
      info.append(
        button("Reset feedback for this reference", () =>
          fidelityAction("/feedback", { component_id: g.id, action: "reset" }),
        ),
      );
      section.append(card);
      const rejected = new Set(
        (look.rejected_candidates || [])
          .filter((r) => r.component_id === g.id && r.reasons?.length)
          .map((r) => r.product_id),
      );
      const alts = g.candidates.filter(
        (x) => x.id !== p.id && !rejected.has(x.id),
      );
      section.append(
        node(
          "h3",
          g.locked || g.owned
            ? "Alternatives · unlock and unmark owned to swap"
            : `Alternatives (${alts.length})`,
          "alt-heading",
        ),
      );
      for (const alt of alts) {
        const c = node("div", null, "candidate");
        const diff = alt.price_cents - p.price_cents;
        c.append(
          image(alt.image_url, alt.name),
          node("p", alt.name),
          node("strong", money(alt.price_cents)),
          node(
            "span",
            diff === 0
              ? "Same price"
              : (diff > 0 ? "+" : "−") + money(Math.abs(diff)),
            "delta " + (diff > 0 ? "up" : diff < 0 ? "down" : ""),
          ),
        );
        c.append(visualEvidence(alt, g), feedbackControls(g, alt, p));
        const other = look.groups.filter((x) => x.included && x.id !== g.id);
        const cost =
          other.reduce(
            (s, x) =>
              s +
              (x.owned
                ? 0
                : x.candidates.find((p) => p.id === x.selected_id)
                    ?.price_cents || 0),
            0,
          ) + alt.price_cents;
        const duplicate =
          look.schema_version === 2
            ? false
            : other.some((x) => x.selected_id === alt.id);
        const choose = button(
          duplicate
            ? "Already selected"
            : look.schema_version !== 2 && cost > look.budget_cents
              ? "Over budget"
              : "Choose this",
          () =>
            edit(
              g,
              { selected_id: alt.id },
              `Swapped to ${alt.name}` +
                (look.schema_version !== 2 && !g.owned
                  ? ` · total ${money(cost)}.`
                  : "."),
            ),
        );
        if (look.schema_version !== 2 && g.included && !g.owned)
          c.title = `New total would be ${money(cost)}`;
        choose.disabled =
          duplicate ||
          (look.schema_version !== 2 && cost > look.budget_cents) ||
          g.locked ||
          g.owned;
        c.append(choose);
        list.append(c);
      }
      if (!list.childElementCount)
        list.append(node("p", "No other usable alternatives in this search."));
      section.append(list);
    } else
      section.append(
        node(
          "p",
          "No eligible selected product. Review the component requirements and search details.",
        ),
      );
    sections.set(g.id, section);
  }
  fillEditor();
  const bar = $("sticky-total");
  bar.replaceChildren(
    node("span", "Subtotal"),
    node("strong", money(look.total_cents)),
    node("span", "of " + money(look.budget_cents), "muted"),
  );
  $("filters").textContent = JSON.stringify(
    {
      sources: look.filters,
      provider_access: providerStatuses,
      rejections: look.rejected_candidates || [],
      bounds: look.search_bounds,
    },
    null,
    2,
  );
  $("share").disabled = !look.feasible;
  renderHologram();
}
async function openLook(id) {
  if (!signed()) return;
  stopSearchView();
  const generation = pollGeneration;
  const saved = await api("/api/looks/" + id);
  if (generation !== pollGeneration || !window.__auth?.user) return;
  look = saved;
  localReference = null;
  sessionStorage.setItem("lastLook", id);
  render();
}
let searchStartedAt = 0,
  elapsedTimer = null,
  searchActive = false;
let runningPoll = null,
  jobFlight = null;
const referenceBoard = window.OutfitLoading.create({
  edit: (id) => openEditor(id),
  missing: () => {
    const summary = [...$("result-state").querySelectorAll("summary")].find(
      (n) => n.textContent === "Add a missing reference piece",
    );
    const details =
      summary?.parentElement || $("result-state").querySelector("details");
    if (details) {
      details.open = true;
      details.querySelector("summary")?.focus();
      details.scrollIntoView({ block: "nearest" });
    }
  },
  priority: async (id, graphic) => {
    const g = look?.groups.find((g) => g.id === id);
    if (!g) return null;
    return await patch(
      {
        groups: [
          {
            id,
            importance: 5,
            automatic_importance: false,
            ...(graphic
              ? { attributes: { ...g.attributes, emblem: graphic } }
              : {}),
          },
        ],
      },
      null,
      "Reference priority saved.",
    );
  },
});
function updateSearchResume() {
  const id = sessionStorage.getItem("activeJob");
  $("resume-search").hidden = !id || !window.__auth?.user;
  $("resume-search").onclick = () => poll(id);
}
function stopSearchView() {
  pollGeneration++;
  searchActive = false;
  clearInterval(elapsedTimer);
}
function elapsedSearch() {
  const seconds = Math.max(
    0,
    Math.floor((Date.now() - searchStartedAt) / 1000),
  );
  $("search-elapsed").textContent =
    `Elapsed ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  if (seconds >= 45 && !$("search-problem").hidden) return;
  if (seconds >= 45)
    $("search-dependency").textContent =
      "This is taking longer. The last confirmed stage is shown above; no completion estimate is available. Keep this page open to advance later stages. You may leave and resume the saved job.";
}
function startSearchView(context = {}) {
  searchActive = true;
  $("notice").hidden = true;
  panel("progress");
  if (!searchStartedAt || context.fresh) searchStartedAt = Date.now();
  clearInterval(elapsedTimer);
  elapsedTimer = setInterval(elapsedSearch, 1000);
  elapsedSearch();
  $("search-phase").textContent = "Provisional";
  $("search-problem").hidden = true;
  $("search-title").textContent = "Recreating your reference";
  if (context.fresh) {
    referenceBoard.reset();
    $("progress-ref").removeAttribute("src");
    $("progress-ref").hidden = true;
    $("requested-pieces").replaceChildren();
    $("search-dependency").textContent =
      "Each stage advances when this page requests it. A request already sent may finish after you leave; later stages need you to return. Closing this tab is not a cancellation.";
  }
  $("loading-breakdown").append(referenceBoard.root);
  const ref =
    context.reference || localReference || $("image-url").value.trim();
  if (ref) {
    $("progress-ref").src = ref;
    $("progress-ref").hidden = false;
    $("progress-ref").onerror = () => {
      $("progress-ref").hidden = true;
      $("requested-pieces").textContent =
        "Reference preview unavailable. Actual component regions will be shown only when available.";
    };
  }
  if (context.budget != null)
    $("progress-budget").textContent = money(context.budget);
  else if (!$("progress-budget").textContent)
    $("progress-budget").textContent = "Checking saved budget…";
  if (!ref) {
    $("requested-pieces").replaceChildren(node("h3", "Requested pieces"));
    const ul = node("ul");
    for (const c of context.components || [])
      ul.append(node("li", c.label || c.category));
    $("requested-pieces").append(
      ul.childElementCount
        ? ul
        : node(
            "p",
            "Your saved request has no reference preview on this page.",
          ),
    );
  }
  if (context.fresh)
    referenceBoard.update([], { reference: ref, photoFree: !ref });
  $("stage").textContent =
    context.stage ||
    (!context.fresh
      ? "Checking the saved job state."
      : ref
        ? "Identifying visible pieces."
        : "Preparing your requested pieces.");
}
function showSearchProblem(title, text, retry, label = "Resume saved job") {
  searchActive = false;
  clearInterval(elapsedTimer);
  $("search-problem").hidden = false;
  $("search-phase").textContent = "Needs attention";
  $("search-problem-title").textContent = title;
  $("search-problem-text").textContent = text;
  $("retry-search").textContent = label;
  $("retry-search").onclick = () => Promise.resolve(retry()).catch(error);
}
function showJob(job) {
  const qp = job.quality_progress || {};
  const hasReference =
    job.has_reference ?? !!$("progress-ref").getAttribute("src");
  const stages = {
    queued: hasReference
      ? "Waiting to identify visible pieces."
      : "Waiting to search requested pieces.",
    searching: hasReference
      ? "Identifying visible pieces and retrieving candidates."
      : "Searching the pieces you requested.",
    selecting:
      "Inventory received. Comparing candidates and checking your budget.",
    refining: "Comparing evidence and searching unresolved pieces.",
    complete: "Search finished. Reviewing the saved result.",
    failed: "Search stopped.",
  };
  const text = stages[job.stage] || "Waiting for the next confirmed stage.";
  if ($("stage").textContent !== text) $("stage").textContent = text;
  if (job.budget_cents != null)
    $("progress-budget").textContent = money(job.budget_cents);
  if (
    !$("progress-ref").getAttribute("src") &&
    job.requested_components?.length
  ) {
    const ul = node("ul");
    for (const c of job.requested_components)
      ul.append(node("li", c.label || c.category));
    $("requested-pieces").replaceChildren(node("h3", "Requested pieces"), ul);
  }
  if (Array.isArray(job.reference_components))
    referenceBoard.update(job.reference_components, {
      reference: $("progress-ref").getAttribute("src"),
      photoFree: !hasReference,
      activeId: qp.current_component_id,
      action: qp.current_action,
      relationships: job.reference_relationships,
    });
  const order = ["queued", "searching", "selecting", "refining"];
  for (const li of $("steps").children) {
    const i = order.indexOf(li.dataset.step),
      at = order.indexOf(job.stage);
    li.className = at < 0 ? "" : i < at ? "done" : i === at ? "active" : "";
    if (i === at) li.setAttribute("aria-current", "step");
    else li.removeAttribute("aria-current");
  }
}
function poll(id) {
  if (runningPoll?.id === id && runningPoll.generation === pollGeneration)
    return runningPoll.promise;
  const generation = ++pollGeneration;
  if (!searchActive) startSearchView();
  sessionStorage.setItem("activeJob", id);
  const current = () => generation === pollGeneration && !!window.__auth?.user;
  const drive = async () => {
    while (current()) {
      let job;
      try {
        // A navigation/retry cannot overlap the prior advancing GET. Let any
        // already-sent request settle; discarding UI work does not cancel it.
        if (jobFlight) await jobFlight.catch(() => {});
        if (!current()) return;
        const flight = api("/api/jobs/" + id);
        jobFlight = flight;
        try {
          job = await flight;
        } finally {
          if (jobFlight === flight) jobFlight = null;
        }
        if (!current()) return;
        showJob(job);
        if (job.stage === "failed") {
          sessionStorage.removeItem("activeJob");
          updateSearchResume();
          showSearchProblem(
            "Search could not finish",
            job.error ||
              "The provider could not complete this request. Reference details are retained above.",
            () => {
              stopSearchView();
              panel("input-panel");
            },
            "Use this request to retry",
          );
          return;
        }
        if (job.stage === "complete") {
          const saved = await api("/api/looks/" + job.look_id);
          if (!current()) return;
          sessionStorage.removeItem("activeJob");
          updateSearchResume();
          look = saved;
          searchActive = false;
          clearInterval(elapsedTimer);
          sessionStorage.setItem("lastLook", look.id);
          render();
          referenceBoard.reflow();
          message("Search saved. Review uncertainty and missing pieces.");
          return;
        }
      } catch (e) {
        if (!current()) return;
        showSearchProblem(
          "Connection interrupted",
          (e.message || "Could not reach the saved job.") +
            " The last confirmed inventory remains visible. Resume to check its actual state.",
          () => poll(id),
        );
        return;
      }
      await new Promise((r) => setTimeout(r, 1500));
    }
  };
  const entry = { id, generation, promise: null };
  entry.promise = drive().finally(() => {
    if (runningPoll === entry) runningPoll = null;
  });
  runningPoll = entry;
  return entry.promise;
}
$("leave-search").onclick = () => {
  stopSearchView();
  panel("input-panel");
  setBusy(false);
  updateSearchResume();
  const id = sessionStorage.getItem("activeJob");
  message(
    "Left the search view. An already-sent request may finish; later stages wait for you to resume. This did not cancel the server request.",
    false,
    id && { text: "Resume saved job", fn: () => poll(id) },
  );
};
let createOwner = null;
$("create-form").onsubmit = async (e) => {
  e.preventDefault();
  if (!signed() || busy) return;
  const owner = Symbol("create");
  createOwner = owner;
  const requestGeneration = pollGeneration;
  setBusy(true);
  try {
    let url = $("image-url").value.trim();
    const file = $("photo").files[0];
    const focus = focusValue();
    const signature = JSON.stringify({
      url,
      file: file ? [file.name, file.size, file.lastModified] : null,
      budget: $("budget").value,
      occasion: $("occasion").value,
      seed,
      details: requestDetails(),
      focus,
    });
    const viewGeneration = pollGeneration;
    startSearchView({
      fresh: true,
      reference: localReference || url,
      budget: Math.round(Number($("budget").value) * 100),
      components: requestDetails().components,
      stage: file
        ? "Uploading your reference photo."
        : "Preparing your requested pieces.",
    });
    let pending;
    try {
      pending = JSON.parse(sessionStorage.getItem("pendingCreate"));
    } catch {}
    if (!pending || pending.signature !== signature) {
      if (file) {
        if (file.size > 5 * 1024 * 1024)
          throw new Error("Choose a JPEG or PNG under 5 MB.");
        const data = new FormData();
        data.append("file", file);
        $("stage").textContent = "Uploading your reference photo.";
        url = (await api("/api/uploads", data)).image_url;
      }
      if (
        !url &&
        !$("pieces").childElementCount &&
        !$("component-inputs").childElementCount &&
        !seed
      ) {
        $("pieces-box").open = true;
        throw new Error("Add a photo, or pick at least one piece you want.");
      }
      pending = {
        signature,
        body: {
          ...(url ? { image_url: url } : {}),
          budget: $("budget").value,
          occasion: $("occasion").value,
          request_key: crypto.randomUUID(),
          ...requestDetails(),
          ...(focus ? { focus } : {}),
          ...(seed
            ? { seed_look_id: seed.lookId, seed_group_id: seed.groupId }
            : {}),
        },
      };
      sessionStorage.setItem("pendingCreate", JSON.stringify(pending));
    }
    if (viewGeneration !== pollGeneration || !window.__auth?.user) return;
    const job = await api("/api/looks", pending.body);
    if (!window.__auth?.user) return;
    sessionStorage.setItem("activeJob", job.id);
    updateSearchResume();
    sessionStorage.removeItem("pendingCreate");
    if (viewGeneration !== pollGeneration || !window.__auth?.user) return;
    await poll(job.id);
  } catch (e) {
    if (
      createOwner !== owner ||
      requestGeneration !== pollGeneration ||
      !window.__auth?.user
    )
      return;
    if (searchActive)
      showSearchProblem(
        "Could not start this search",
        e.message,
        () => {
          stopSearchView();
          panel("input-panel");
        },
        "Review request and retry",
      );
    else error(e);
  } finally {
    if (createOwner === owner) setBusy(false);
  }
};
let focusRegion = null;
let focusDrag = null;
function clamp01(value) {
  return Math.min(1, Math.max(0, value));
}
function focusValue() {
  return focusRegion ? { ...focusRegion } : null;
}
function focusImageBox() {
  return $("focus-preview").getBoundingClientRect();
}
function drawFocusBox() {
  const box = $("focus-box");
  const selected = focusDrag || focusRegion;
  const preview = $("focus-preview");
  const wrap = $("focus-wrap");
  if (!selected || !preview.naturalWidth || wrap.hidden) {
    box.hidden = true;
    return;
  }
  const wr = wrap.getBoundingClientRect();
  const ir = focusImageBox();
  if (!ir.width || !ir.height) {
    box.hidden = true;
    return;
  }
  box.hidden = false;
  box.style.left = `${ir.left - wr.left + selected.x1 * ir.width}px`;
  box.style.top = `${ir.top - wr.top + selected.y1 * ir.height}px`;
  box.style.width = `${(selected.x2 - selected.x1) * ir.width}px`;
  box.style.height = `${(selected.y2 - selected.y1) * ir.height}px`;
}
function clearFocusBox() {
  focusRegion = null;
  focusDrag = null;
  $("focus-box").hidden = true;
  $("focus-clear").hidden = true;
}
function setFocusBox(start, end) {
  const x1 = Math.min(start.x, end.x);
  const x2 = Math.max(start.x, end.x);
  const y1 = Math.min(start.y, end.y);
  const y2 = Math.max(start.y, end.y);
  if (x2 - x1 < 0.04 || y2 - y1 < 0.04) {
    clearFocusBox();
    return;
  }
  focusRegion = {
    x1: +x1.toFixed(4),
    y1: +y1.toFixed(4),
    x2: +x2.toFixed(4),
    y2: +y2.toFixed(4),
  };
  $("focus-clear").hidden = false;
  drawFocusBox();
}
function focusPoint(event) {
  const r = focusImageBox();
  if (!r.width || !r.height) return { x: 0, y: 0 };
  return {
    x: clamp01((event.clientX - r.left) / r.width),
    y: clamp01((event.clientY - r.top) / r.height),
  };
}
$("focus-layer").addEventListener("pointerdown", (event) => {
  if (event.button > 0) return;
  const point = focusPoint(event);
  focusDrag = {
    start: point,
    x1: point.x,
    y1: point.y,
    x2: point.x,
    y2: point.y,
  };
  $("focus-box").hidden = false;
  drawFocusBox();
  try {
    $("focus-layer").setPointerCapture?.(event.pointerId);
  } catch {}
  event.preventDefault();
});
$("focus-layer").addEventListener("pointermove", (event) => {
  if (!focusDrag) return;
  const point = focusPoint(event);
  const start = focusDrag.start;
  focusDrag = {
    start,
    x1: Math.min(start.x, point.x),
    y1: Math.min(start.y, point.y),
    x2: Math.max(start.x, point.x),
    y2: Math.max(start.y, point.y),
  };
  drawFocusBox();
});
function endFocusDrag(event) {
  if (!focusDrag) return;
  const start = focusDrag.start;
  setFocusBox(start, focusPoint(event));
  focusDrag = null;
  try {
    $("focus-layer").releasePointerCapture?.(event.pointerId);
  } catch {}
  drawFocusBox();
}
$("focus-layer").addEventListener("pointerup", endFocusDrag);
$("focus-layer").addEventListener("pointercancel", () => {
  focusDrag = null;
  drawFocusBox();
});
$("focus-clear").onclick = clearFocusBox;
$("focus-details").addEventListener("toggle", drawFocusBox);
window.addEventListener("resize", drawFocusBox);
function showPreview(src) {
  $("input-preview").hidden = !src;
  $("dropzone").classList.toggle("has-image", !!src);
  if (src) $("input-preview").src = src;
  clearFocusBox();
  $("focus-details").hidden = !src;
  const preview = $("focus-preview");
  if (!src) {
    preview.removeAttribute("src");
    $("focus-wrap").hidden = true;
    return;
  }
  preview.onload = () => {
    $("focus-wrap").hidden = false;
    drawFocusBox();
  };
  preview.onerror = () => {
    $("focus-wrap").hidden = true;
    clearFocusBox();
  };
  preview.src = src;
  if (preview.complete && preview.naturalWidth) preview.onload();
}
$("photo").onchange = () => {
  const file = $("photo").files[0];
  // Phone camera photos are often over the 5 MB upload limit: shrink first.
  if (file && file.size > 5 * 1024 * 1024) return shrink(file).then(usePhoto);
  if (localReference) URL.revokeObjectURL(localReference);
  localReference = file ? URL.createObjectURL(file) : null;
  showPreview(localReference);
};
$("image-url").oninput = () => {
  if (!$("photo").files[0])
    showPreview(
      /^https:\/\/\S+$/.test($("image-url").value.trim())
        ? $("image-url").value.trim()
        : null,
    );
};
// Drag and drop onto the photo zone.
const dz = $("dropzone");
for (const ev of ["dragenter", "dragover"])
  dz.addEventListener(ev, (e) => {
    e.preventDefault();
    if (!$("photo").disabled) dz.classList.add("drag");
  });
for (const ev of ["dragleave", "drop"])
  dz.addEventListener(ev, () => dz.classList.remove("drag"));
function usePhoto(file) {
  if (!file || $("photo").disabled) return;
  if (!/^image\/(jpeg|png)$/.test(file.type))
    return message("Please use a JPEG or PNG image.", true);
  const dt = new DataTransfer();
  dt.items.add(file);
  $("photo").files = dt.files;
  $("photo").onchange();
}
// Re-encode an oversized photo as a JPEG of at most 2048px (keeps it under 5 MB).
async function shrink(file) {
  try {
    const bmp = await createImageBitmap(file);
    const k = Math.min(1, 2048 / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k);
    c.height = Math.round(bmp.height * k);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    const blob = await new Promise((r) => c.toBlob(r, "image/jpeg", 0.88));
    return new File([blob], "photo.jpg", { type: "image/jpeg" });
  } catch {
    message("That photo couldn't be read. Try another one.", true);
    return null;
  }
}
// Take a photo: phones open their camera app; laptops use the webcam in a dialog.
let cameraStream = null;
$("take-photo").onclick = async () => {
  const phone = matchMedia("(pointer: coarse)").matches;
  if (phone || !navigator.mediaDevices?.getUserMedia)
    return $("camera").click();
  try {
    cameraStream = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 1280 }, height: { ideal: 1280 } },
    });
  } catch {
    return message(
      "Couldn't open the camera. Allow camera access, or upload a photo instead.",
      true,
    );
  }
  $("camera-video").srcObject = cameraStream;
  $("camera-dialog").showModal();
};
$("camera").onchange = () => {
  const file = $("camera").files[0];
  $("camera").value = "";
  if (file)
    (file.size > 5 * 1024 * 1024 ? shrink(file) : Promise.resolve(file)).then(
      usePhoto,
    );
};
$("camera-snap").onclick = () => {
  const v = $("camera-video");
  if (!v.videoWidth) return;
  const c = document.createElement("canvas");
  c.width = v.videoWidth;
  c.height = v.videoHeight;
  c.getContext("2d").drawImage(v, 0, 0);
  c.toBlob(
    (blob) => {
      $("camera-dialog").close();
      usePhoto(new File([blob], "camera.jpg", { type: "image/jpeg" }));
    },
    "image/jpeg",
    0.9,
  );
};
$("camera-cancel").onclick = () => $("camera-dialog").close();
$("camera-dialog").addEventListener("close", () => {
  cameraStream?.getTracks().forEach((t) => t.stop());
  cameraStream = null;
  $("camera-video").srcObject = null;
});
dz.addEventListener("drop", (e) => {
  e.preventDefault();
  if (e.dataTransfer.files[0]) usePhoto(e.dataTransfer.files[0]);
});
// Paste (Ctrl/Cmd+V) an image, or an image link, anywhere on the create screen.
document.addEventListener("paste", (e) => {
  if ($("input-panel").hidden) return;
  const file = [...e.clipboardData.files].find((f) =>
    f.type.startsWith("image/"),
  );
  if (file) {
    e.preventDefault();
    return usePhoto(file);
  }
  const text = e.clipboardData.getData("text").trim();
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(
    document.activeElement?.tagName,
  );
  if (!typing && /^https:\/\/\S+$/.test(text)) {
    e.preventDefault();
    $("url-details").open = true;
    $("image-url").value = text;
    $("image-url").oninput();
  }
});
// Quick-pick chips.
function syncBudgetChips() {
  for (const b of $("budget-chips").children)
    b.classList.toggle(
      "on",
      Number(b.dataset.value) === Number($("budget").value),
    );
}
$("budget-chips").onclick = (e) => {
  if (!e.target.dataset.value) return;
  $("budget").value = e.target.dataset.value;
  syncBudgetChips();
};
$("budget").oninput = syncBudgetChips;
syncBudgetChips();
$("occasion-chips").onclick = (e) => {
  if (e.target.tagName !== "BUTTON") return;
  $("occasion").value = e.target.textContent;
  $("occasion").focus();
};
$("copy-share").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("share-url").value);
  } catch {
    $("share-url").select();
    document.execCommand("copy");
  }
  $("copy-share").textContent = "Copied ✓";
  setTimeout(() => ($("copy-share").textContent = "Copy"), 1800);
};
// The name saves itself when you press Enter or leave the field.
$("look-name").onkeydown = (e) => {
  if (e.key === "Enter") $("look-name").blur();
};
$("look-name").onchange = () => {
  const name = $("look-name").value.trim();
  if (!look || !name || name === look.name) return;
  patch({ name }, { name: look.name }, "Renamed.").catch(error);
};
$("apply-budget").onclick = () => {
  const old = (look.budget_cents / 100).toFixed(2);
  if (Number($("look-budget").value).toFixed(2) === old) return;
  patch(
    { budget: $("look-budget").value },
    { budget: old },
    "Budget updated.",
  ).catch(error);
};
$("share").onclick = async () => {
  if (!signed()) return;
  try {
    const s = await api("/api/looks/" + look.id + "/share", {});
    look.share_hash = "active";
    $("share-box").hidden = false;
    $("share-url").value = location.origin + s.url;
    $("revoke").hidden = false;
    $("native-share").hidden = !navigator.share;
    message("View link created. Only the selected outfit is public.");
  } catch (e) {
    error(e);
  }
};
// Keep Tab within the modal even when the browser would move focus to its chrome.
$("editor").addEventListener("keydown", (e) => {
  if (e.key !== "Tab") return;
  const controls = [
    ...$("editor").querySelectorAll(
      "button, input, select, textarea, a[href], [tabindex='0']",
    ),
  ].filter((n) => !n.matches(":disabled") && n.getClientRects().length);
  const first = controls[0],
    last = controls.at(-1);
  if (!first) return;
  if (
    e.shiftKey &&
    (document.activeElement === first ||
      !$("editor").contains(document.activeElement))
  ) {
    e.preventDefault();
    last.focus();
  } else if (
    !e.shiftKey &&
    (document.activeElement === last ||
      !$("editor").contains(document.activeElement))
  ) {
    e.preventDefault();
    first.focus();
  }
});
$("editor-close").onclick = () => $("editor").close();
// Clicking the dimmed backdrop (the dialog element itself, outside its content) closes it.
$("editor").onclick = (e) => {
  if (e.target === $("editor")) $("editor").close();
};
$("editor").onclose = () => {
  placeNotice();
  // Return keyboard focus to the tile that opened the drawer.
  document
    .querySelector(`.tile[data-id="${CSS.escape(openGroup || "")}"]`)
    ?.focus();
  openGroup = null;
};
$("native-share").onclick = () =>
  navigator
    .share({ title: look.name, url: $("share-url").value })
    .catch(() => {}); // user closed the share sheet
$("revoke").onclick = async () => {
  try {
    await api("/api/looks/" + look.id + "/share", null, "DELETE");
    look.share_hash = null;
    $("share-box").hidden = true;
    $("revoke").hidden = true;
    message("View link revoked.");
  } catch (e) {
    error(e);
  }
};
// "Continue your last look" shortcut on the create screen (most recently edited look).
async function showContinue() {
  $("continue").hidden = true;
  if (!window.__auth?.user) return;
  const [latest] = await api("/api/me/looks");
  if (!latest) return;
  const b = $("continue");
  b.replaceChildren();
  if (latest.image_url) b.append(image(latest.image_url, ""));
  const text = node("span", null, "continue-text");
  text.append(
    node("span", "Continue where you left off", "muted"),
    node("strong", latest.name),
    node("span", money(latest.total_cents), "muted"),
  );
  b.append(text, node("span", "→", "continue-arrow"));
  b.onclick = () => openLook(latest.id).catch(error);
  b.hidden = false;
}
$("body-male").onclick = () => setMannequinBody("male");
$("body-female").onclick = () => setMannequinBody("female");
setMannequinBody(readMannequinBody());
$("new-look").onclick = () => {
  stopSearchView();
  updateSearchResume();
  seed = null;
  $("seed-label").hidden = true;
  panel("input-panel");
  showContinue().catch(() => {}); // optional shortcut; never block creating
};
$("library").onclick = async () => {
  if (!signed()) return;
  stopSearchView();
  const generation = pollGeneration;
  try {
    panel("library-panel");
    $("saved-list").replaceChildren(node("p", "Loading saved looks…"));
    const list = await api("/api/me/looks");
    if (generation !== pollGeneration || !window.__auth?.user) return;
    $("saved-list").replaceChildren();
    for (const l of list) {
      const card = node("article", null, "saved");
      if (l.image_url) card.append(image(l.image_url, l.name));
      card.append(
        node("h2", l.name),
        node("p", money(l.total_cents)),
        button("Open look", () => openLook(l.id)),
      );
      $("saved-list").append(card);
    }
    if (!list.length)
      $("saved-list").append(
        node("p", "No saved looks yet. Create a look to get started."),
      );
  } catch (e) {
    error(e);
  }
};
$("make-version").onclick = async () => {
  if (!signed()) return;
  try {
    look = await api("/api/versions", { token: sharedToken });
    sessionStorage.setItem("lastLook", look.id);
    render();
    message(
      "Your own version is saved. The original shared look is unchanged.",
    );
  } catch (e) {
    error(e);
  }
};
window.addEventListener("authchange", async ({ detail }) => {
  $("gate-signin").hidden = !!detail.user;
  if (!detail.user) {
    stopSearchView();
    referenceBoard.reset();
    if (localReference?.startsWith("blob:"))
      URL.revokeObjectURL?.(localReference);
    localReference = null;
    $("reference").removeAttribute("src");
    $("photo").value = "";
    $("image-url").value = "";
    showPreview(null);
    $("progress-ref").removeAttribute("src");
    $("requested-pieces").replaceChildren();
    sessionStorage.removeItem("activeJob");
    sessionStorage.removeItem("pendingCreate");
    sessionStorage.removeItem("lastLook");
    updateSearchResume();
    look = null;
    $("groups").replaceChildren();
    $("saved-list").replaceChildren();
    $("hologram-pieces").replaceChildren();
    $("hologram-more").hidden = true;
    window.__hologram?.destroy();
    panel(sharedToken ? "shared-panel" : "input-panel");
    return;
  }
  if (sharedToken) return;
  try {
    const job = sessionStorage.getItem("activeJob");
    const last = sessionStorage.getItem("lastLook");
    if (job) await poll(job);
    else if (last) await openLook(last);
    else showContinue().catch(() => {});
  } catch (e) {
    error(e);
  }
});
(async () => {
  try {
    const c = await api("/api/capabilities");
    categories = c.categories;
    providerStatuses = c.providers || [];
    if (look) render();
    if (!c.uploads) {
      $("photo").disabled = true;
      $("take-photo").disabled = true;
      $("url-details").open = true;
      $("upload-note").textContent =
        "Photo upload is unavailable. Use a direct publicly reachable HTTPS image URL.";
    }
    if (sharedToken) {
      panel("shared-panel");
      const s = await api("/api/shared/" + sharedToken);
      $("shared-name").textContent = s.name;
      for (const p of s.pieces) {
        const card = node("article", null, "panel");
        card.append(node("h2", p.category));
        // Only mention quantity/bundles when they matter.
        if ((p.quantity || 1) > 1 || p.bundle)
          card.append(
            node(
              "p",
              `Quantity: ${p.quantity || 1}${p.bundle ? " · bundle, counted once" : ""}`,
              "muted",
            ),
          );
        card.append(product(p.product).card);
        $("shared-pieces").append(card);
      }
      $("shared-total").textContent =
        `${s.pieces.length} piece${s.pieces.length === 1 ? "" : "s"} · ${money(s.listed_total_cents)} listed subtotal`;
    }
  } catch (e) {
    error(e);
  }
})();

let componentCounter = 0;
function componentEditor() {
  const box = node("div", null, "component-input");
  box.dataset.componentId = "component_" + componentCounter++;
  const fields = node("div", null, "component-fields");
  const type = document.createElement("select");
  type.className = "component-type";
  type.setAttribute("aria-label", "Required component type");
  for (const category of categories) {
    const option = node("option", category);
    option.value = category;
    type.append(option);
  }
  type.value = "wig";
  const quantity = document.createElement("input");
  quantity.type = "number";
  quantity.min = "1";
  quantity.max = "10";
  quantity.value = "1";
  quantity.className = "component-quantity";
  quantity.setAttribute("aria-label", "Required quantity");
  const unit = document.createElement("select");
  unit.className = "component-unit";
  unit.setAttribute("aria-label", "Quantity unit");
  for (const value of ["item", "pair", "set"]) {
    const o = node("option", value);
    o.value = value;
    unit.append(o);
  }
  fields.append(type, quantity, unit);
  box.append(fields);
  const description = document.createElement("input");
  description.className = "component-label";
  description.placeholder = "Description, e.g. silver shoulder armor";
  description.setAttribute("aria-label", "Component description");
  box.append(description);
  const attrs = node("div", null, "attribute-fields");
  for (const attribute of [
    "color",
    "color_placement",
    "silhouette",
    "pattern",
    "emblem",
    "material_appearance",
  ]) {
    const field = node("div");
    const label = node(
      "label",
      attribute.replaceAll("_", " ") + " (unknown if blank)",
    );
    const input = document.createElement("input");
    input.dataset.attribute = attribute;
    input.setAttribute("aria-label", attribute.replaceAll("_", " "));
    label.append(input);
    const must = check("Must match", false, () => {});
    must.querySelector("input").dataset.mustMatch = attribute;
    must
      .querySelector("input")
      .setAttribute(
        "aria-label",
        "Must match " + attribute.replaceAll("_", " "),
      );
    field.append(label, must);
    attrs.append(field);
  }
  for (const key of ["character", "version"]) {
    const required = check("Must match confirmed " + key, false, () => {});
    required.querySelector("input").dataset.mustMatch = key;
    box.append(required);
  }
  box.append(
    attrs,
    button("Remove component", () => box.remove()),
  );
  $("component-inputs").append(box);
}
function requestDetails() {
  const components = [
    ...document.querySelectorAll("#component-inputs .component-input"),
  ].map((box) => ({
    id: box.dataset.componentId,
    category: box.querySelector(".component-type").value,
    label: box.querySelector(".component-label").value,
    quantity: Number(box.querySelector(".component-quantity").value),
    unit: box.querySelector(".component-unit").value,
    attributes: Object.fromEntries(
      [...box.querySelectorAll("[data-attribute]")].map((n) => [
        n.dataset.attribute,
        n.value.trim() || null,
      ]),
    ),
    must_match: [...box.querySelectorAll("[data-must-match]:checked")].map(
      (n) => n.dataset.mustMatch,
    ),
  }));
  const increase = $("max-increase").value || "0";
  if (!/^\d+(\.\d{1,2})?$/.test(increase))
    throw new Error(
      "Optional increase must be a USD amount with at most two decimals.",
    );
  const [dollars, fraction = ""] = increase.split(".");
  const increaseCents = Number(dollars) * 100 + Number(fraction.padEnd(2, "0"));
  // Pieces picked in the simple "no photo" picker become components too.
  components.push(
    ...[...document.querySelectorAll("#pieces .piece")].map((row, i) => ({
      id: "piece_" + i,
      category: row.dataset.category,
      label: row.querySelector("input").value.trim() || row.dataset.name,
      quantity: 1,
      unit: "item",
      attributes: {},
      must_match: [],
    })),
  );
  return {
    components: components.length ? components : null,
    character_intent: {
      character: $("character").value.trim() || null,
      version: $("character-version").value.trim() || null,
      confirmed: $("character-confirmed").checked,
    },
    search_policy: {
      allow_higher_budget: $("allow-higher").checked,
      max_increase_cents: increaseCents,
      budget_basis: $("budget-basis").value,
      destination: "US",
      requested_size: $("requested-size").value.trim() || null,
      deadline: $("deadline").value || null,
    },
  };
}
$("add-component").onclick = componentEditor;
async function acceptBudget(proposal) {
  if (!signed() || busy) return;
  setBusy(true);
  try {
    look = await api("/api/looks/" + look.id + "/budget-consent", {
      revision: look.revision,
      proposal_id: proposal.proposal_id,
      accepted: true,
    });
    render();
    message("Budget explicitly changed to " + money(look.budget_cents) + ".");
  } finally {
    setBusy(false);
  }
}
async function fidelityAction(route, body) {
  if (!signed() || busy) return;
  const id = look.id;
  const editGeneration = pollGeneration;
  setBusy(true);
  saveState("Updating outfit…");
  try {
    const result = await api("/api/looks/" + id + route, {
      revision: look.revision,
      ...body,
    });
    if (
      look?.id !== id ||
      editGeneration !== pollGeneration ||
      !window.__auth?.user
    )
      return;
    look = result;
    render();
    saveState("All changes saved");
    message(
      route === "/feedback"
        ? body.action === "reset"
          ? "Reference feedback reset."
          : "Reference feedback saved for this look only."
        : "Basket choice saved.",
    );
  } catch (e) {
    if (
      look?.id !== id ||
      editGeneration !== pollGeneration ||
      !window.__auth?.user
    )
      return;
    try {
      const latest = await api("/api/looks/" + id);
      if (
        look?.id !== id ||
        editGeneration !== pollGeneration ||
        !window.__auth?.user
      )
        return;
      look = latest;
    } catch {}
    if (
      look?.id !== id ||
      editGeneration !== pollGeneration ||
      !window.__auth?.user
    )
      return;
    render();
    saveState("Update unavailable");
    message(e.message, true);
  } finally {
    setBusy(false);
  }
}
function feedbackControls(g, p, comparedTo) {
  const controls = node("div", null, "actions");
  controls.setAttribute("role", "group");
  controls.setAttribute("aria-label", "Feedback for " + p.name);
  if (comparedTo)
    controls.append(
      button("This is closer", () =>
        fidelityAction("/feedback", {
          component_id: g.id,
          product_id: p.id,
          compared_to: comparedTo.id,
          action: "closer",
        }),
      ),
    );
  for (const [action, label] of [
    ["wrong_graphic", "Wrong graphic"],
    ["wrong_shape", "Wrong shape"],
    ["wrong_color", "Wrong color"],
    ["too_expensive", "Too expensive"],
  ])
    controls.append(
      button(label, () =>
        fidelityAction("/feedback", {
          component_id: g.id,
          product_id: p.id,
          action,
        }),
      ),
    );
  return controls;
}
function visualEvidence(p, g) {
  const v = p.visual?.[g.id];
  const box = node("div", null, "muted");
  const flags = g.reference_feedback?.flags?.[p.id] || [];
  if (flags.length)
    box.append(
      node(
        "p",
        "Your feedback for this reference: " +
          flags.map((x) => x.replaceAll("_", " ")).join(", "),
      ),
    );
  if (
    !v ||
    v.reference_key !== g.visual_reference_key ||
    v.image_url !== p.image_url ||
    v.variant_id !== p.variant_id
  ) {
    box.append(
      node(
        "p",
        "Image comparison unavailable; visual fidelity is unconfirmed.",
      ),
    );
    return box;
  }
  box.append(
    node(
      "p",
      `Image comparison: ${v.effective_grade || v.grade} · ${v.status.replaceAll("_", " ")} (tentative, not identity verification).`,
    ),
  );
  for (const difference of v.differences || [])
    box.append(node("p", difference));
  if (v.uncertain_details?.length)
    box.append(node("p", "Uncertain: " + v.uncertain_details.join("; ")));
  box.append(
    node(
      "p",
      "The listing image does not confirm the purchasable variant, stock or delivery.",
    ),
  );
  return box;
}
async function compareSavedPhoto(file) {
  if (!file || !signed() || busy) return;
  if (file.size > 5 * 1024 * 1024)
    return message("Choose a photo under 5 MB.", true);
  const id = look.id;
  const editGeneration = pollGeneration;
  setBusy(true);
  saveState("Comparing component images…");
  try {
    const form = new FormData();
    form.append("file", file);
    const upload = await api("/api/uploads", form);
    if (
      look?.id !== id ||
      editGeneration !== pollGeneration ||
      !window.__auth?.user
    )
      return;
    const result = await api("/api/looks/" + id + "/assess", {
      revision: look.revision,
      image_url: upload.image_url,
    });
    if (
      look?.id !== id ||
      editGeneration !== pollGeneration ||
      !window.__auth?.user
    )
      return;
    look = result;
    render();
    saveState("Comparison finished");
    message(
      "Compared retained candidates. Review visible differences and uncertain details.",
    );
  } catch (e) {
    if (
      look?.id !== id ||
      editGeneration !== pollGeneration ||
      !window.__auth?.user
    )
      return;
    try {
      const latest = await api("/api/looks/" + id);
      if (
        look?.id !== id ||
        editGeneration !== pollGeneration ||
        !window.__auth?.user
      )
        return;
      look = latest;
    } catch {}
    if (
      look?.id !== id ||
      editGeneration !== pollGeneration ||
      !window.__auth?.user
    )
      return;
    render();
    saveState("Comparison unavailable");
    message(e.message, true);
  } finally {
    setBusy(false);
  }
}

async function recoverComponent(componentId) {
  if (!signed() || busy) return;
  const id = look.id;
  const editGeneration = pollGeneration;
  setBusy(true);
  saveState("Searching for missing pieces…");
  try {
    const result = await api("/api/looks/" + id + "/recover", {
      revision: look.revision,
      component_id: componentId,
    });
    if (
      look?.id !== id ||
      editGeneration !== pollGeneration ||
      !window.__auth?.user
    )
      return;
    look = result;
    render();
    saveState("Search finished");
    message(
      "Search finished. Review remaining missing pieces and listing details.",
    );
  } catch (e) {
    if (
      look?.id !== id ||
      editGeneration !== pollGeneration ||
      !window.__auth?.user
    )
      return;
    // The search reserves a revision even when the provider fails.
    try {
      const latest = await api("/api/looks/" + id);
      if (
        look?.id !== id ||
        editGeneration !== pollGeneration ||
        !window.__auth?.user
      )
        return;
      look = latest;
    } catch {
      /* Reopen to refresh. */
    }
    if (
      look?.id !== id ||
      editGeneration !== pollGeneration ||
      !window.__auth?.user
    )
      return;
    render();
    saveState("Search unavailable");
    message(
      e.message || "Could not search. Reopen this look to refresh it.",
      true,
    );
  } finally {
    setBusy(false);
  }
}

function showEvidence(state) {
  const searched = [
    ...new Set(
      (look.filters || [])
        .filter((f) => f.status === "searched" && f.provider)
        .map((f) => f.provider),
    ),
  ];
  state.append(
    node(
      "p",
      searched.length
        ? "Sources searched for this look: " + searched.join(", ") + "."
        : "Source search history is unavailable for this saved look.",
      "muted",
    ),
  );
  const pending = providerStatuses
    .filter((p) => p.status === "pending")
    .map((p) => p.provider);
  if (pending.length)
    state.append(
      node(
        "p",
        pending.join(", ") + ": pending approved API access; not searched.",
        "muted",
      ),
    );
  if (signed()) {
    const upload = document.createElement("input");
    upload.type = "file";
    upload.accept = "image/jpeg,image/png";
    upload.setAttribute(
      "aria-label",
      "Recompare candidates with reference photo",
    );
    upload.onchange = () => compareSavedPhoto(upload.files[0]);
    state.append(
      node(
        "p",
        "Recompare retained candidates with your reference photo. The temporary upload is deleted after comparison.",
      ),
      upload,
    );
  }
  for (const option of look.basket_options || []) {
    const title =
      option.kind === "lower_cost"
        ? "Lower-cost alternative"
        : option.visual_assessment_status === "assessed_tentative"
          ? "Closest assessed alternative within budget"
          : "Best retained basket; some image comparisons unavailable";
    state.append(
      node(
        "p",
        title +
          ": " +
          money(option.purchase_verification.item_subtotal_cents) +
          (option.uses_confirmed_owned
            ? " · uses your confirmed owned pieces"
            : ""),
      ),
    );
    for (const t of option.tradeoffs || [])
      state.append(
        node(
          "p",
          `Component ${t.component_id}: ${t.differences.join("; ")}`,
          "muted",
        ),
      );
    if (signed())
      state.append(
        button("Use " + title.toLowerCase(), () =>
          fidelityAction("/basket-choice", { kind: option.kind }),
        ),
      );
  }
  const inventoryStatus = (look.filters || []).find(
    (f) => f.independent_inventory,
  )?.independent_inventory?.status;
  if (inventoryStatus)
    state.append(
      node(
        "p",
        "Independent image inventory: " +
          inventoryStatus.replaceAll("_", " ") +
          ". Observations need review.",
        "muted",
      ),
    );
  if (signed()) {
    const add = node("details");
    add.append(node("summary", "Add a missing reference piece"));
    const type = document.createElement("select");
    type.setAttribute("aria-label", "Missing piece type");
    for (const c of categories) {
      const o = document.createElement("option");
      o.value = c;
      o.textContent = c;
      type.append(o);
    }
    const label = document.createElement("input");
    label.maxLength = 160;
    label.placeholder = "Describe the visible piece";
    label.setAttribute("aria-label", "Missing piece description");
    add.append(
      type,
      label,
      button("Add required piece", () =>
        patch(
          {
            add_components: [
              {
                id: "manual_" + Date.now(),
                category: type.value,
                label: label.value.trim() || type.value,
              },
            ],
          },
          null,
          "Piece added. Use Search again to find it.",
        ),
      ),
    );
    state.append(add);
  }
  const status = look.match_status || "similar_alternatives";
  state.append(
    node("p", "Match: " + status.replaceAll("_", " "), "status-line"),
  );
  const purchase = look.purchase_verification || {
    status: "item_subtotal_only",
  };
  state.append(
    node(
      "p",
      "Purchase verification: " +
        purchase.status.replaceAll("_", " ") +
        ". Stock, size, shipping, tax and US delivery are unconfirmed unless explicitly verified.",
      "status-line",
    ),
  );
  if (look.schema_version === 2 && look.purchases?.length) {
    const list = node("ul");
    const pool = new Map(
      look.groups.flatMap((g) => g.candidates.map((p) => [p.id, p])),
    );
    for (const line of look.purchases) {
      const p = pool.get(line.product_id);
      list.append(
        node(
          "li",
          `${line.quantity} × ${p?.name || line.product_id} · ${line.owned ? "already owned, $0 new cost" : money(line.new_purchase_cents)}${p?.bundle ? " · bundle purchased once" : ""}`,
        ),
      );
    }
    state.append(node("p", "Basket purchase lines (counted once):"), list);
  }
  const explanations = {
    not_detected: "Not detected by image search; added for reference review.",
    detected_but_not_searched: "Detected; no recovery search attempted.",
    search_failed: "The search provider failed or timed out.",
    candidates_rejected:
      "Returned listings were rejected by component or confirmed-detail checks.",
    no_eligible_match_found: "No eligible match found in the searched sources.",
    eligible_match_not_selected:
      "Eligible listings found, but no compatible complete basket was found within search bounds.",
    blocked_by_budget:
      "Eligible listings found, but no selected basket within the current budget.",
  };
  for (const m of look.missing_components || []) {
    const g = look.groups.find((g) => g.id === m.component_id);
    state.append(
      node(
        "p",
        `Missing ${m.missing_quantity} × ${m.category}. ` +
          (explanations[g?.retrieval_state] ||
            "Search details unavailable for this saved result."),
      ),
    );
    if (g?.recovery_stop_reason)
      state.append(
        node(
          "p",
          "Search stopped: " + g.recovery_stop_reason.replaceAll("_", " "),
          "muted",
        ),
      );
    if (signed() && g)
      state.append(
        button("Search again for " + g.label, () => recoverComponent(g.id)),
      );
  }
  if (look.reference_inventory) {
    state.append(
      node(
        "p",
        "Reference completeness is not verified. Review missing pieces and uncertain detections.",
        "muted",
      ),
    );
    for (const r of look.reference_inventory.relationships || []) {
      const [a, b] = r.component_ids.map((id) =>
        look.groups.find((g) => g.id === id),
      );
      if (!a || !b) continue;
      state.append(
        node(
          "p",
          `Review ${a.label} (${a.id}) and ${b.label} (${b.id}): nearby regions may be stacked items or repeated detections.`,
        ),
      );
      if (signed())
        state.append(
          button("Keep these as separate items", () =>
            patch(
              { groups: [{ id: a.id, distinct_from: [b.id] }] },
              null,
              "Kept as distinct items.",
            ),
          ),
          button("These show the same single item", () =>
            patch(
              { groups: [{ id: a.id, merge_with: b.id }] },
              null,
              "Confirmed as one visible item.",
            ),
          ),
        );
    }
  }
  for (const d of look.deviations || [])
    state.append(
      node(
        "p",
        `Component ${d.component_id}: requested ${d.attribute} “${d.requested}”; listing says “${d.found}”.`,
      ),
    );
  for (const u of look.unknown_details || [])
    state.append(
      node(
        "p",
        `Component ${u.component_id}: ${u.attribute.replaceAll("_", " ")} is unknown.`,
        "muted",
      ),
    );
  if (
    look.budget_basis === "delivered" &&
    purchase.status !== "delivered_cost_confirmed"
  )
    state.append(
      node(
        "p",
        "Delivered total is unconfirmed. The listed subtotal is not a delivered-budget guarantee.",
      ),
    );
  for (const proposal of look.optional_budget_alternatives || []) {
    state.append(
      node(
        "p",
        `Found option: +${money(proposal.extra_cents)} (${money(proposal.proposed_budget_cents)} budget). ${proposal.improvements.join(", ").replaceAll("_", " ")}. Your budget remains ${money(look.budget_cents)} until you choose it.`,
      ),
      button("Adopt " + money(proposal.proposed_budget_cents) + " budget", () =>
        acceptBudget(proposal),
      ),
    );
  }
  if (look.search_bounds?.truncated)
    state.append(
      node(
        "p",
        "Search uses a bounded shortlist; this is the best retained basket found, not a catalog-wide optimum.",
        "muted",
      ),
    );
}

// ---------- Pieces picker (look without a reference photo) ----------
const PIECES = [
  ["t-shirt", "T-shirt", "white boxy tee"],
  ["shirt", "Shirt", "light blue oxford shirt"],
  ["top", "Top", "black fitted top"],
  ["sweater", "Sweater", "cream knit sweater"],
  ["jacket", "Jacket", "oversized denim jacket"],
  ["coat", "Coat", "camel wool coat"],
  ["dress", "Dress", "black slip dress"],
  ["skirt", "Skirt", "pleated midi skirt"],
  ["pants", "Pants", "black straight jeans"],
  ["shorts", "Shorts", "denim shorts"],
  ["shoe", "Shoes", "white leather sneakers"],
  ["bag", "Bag", "small black shoulder bag"],
  ["hat", "Hat", "navy baseball cap"],
  ["belt", "Belt", "brown leather belt"],
  ["glasses", "Glasses", "tortoiseshell sunglasses"],
  ["necklace", "Necklace", "thin gold chain"],
];
const MAX_PIECES = 6;
function syncPieceChips() {
  const full = $("pieces").childElementCount >= MAX_PIECES;
  for (const b of $("piece-chips").children) b.disabled = full;
}
function addPiece([category, name, example]) {
  const row = node("div", null, "piece");
  row.dataset.category = category;
  row.dataset.name = name;
  const input = document.createElement("input");
  input.maxLength = 160;
  input.placeholder = `Describe it, e.g. ${example}`;
  input.setAttribute("aria-label", `${name} description (optional)`);
  const remove = button("✕", () => {
    row.remove();
    syncPieceChips();
  });
  remove.className = "ghost piece-remove";
  remove.setAttribute("aria-label", `Remove ${name}`);
  row.append(node("strong", name), input, remove);
  $("pieces").append(row);
  syncPieceChips();
  input.focus();
}
for (const piece of PIECES) {
  const b = button("+ " + piece[1], () => addPiece(piece));
  $("piece-chips").append(b);
}

// ---------- Inspiration page ----------
const INSPO = window.INSPO || [];
const inspoUrl = (item, width) =>
  `https://images.unsplash.com/${item.id}?w=${width}&q=80&fm=jpg&fit=max`;
let inspoFilter = "All";
function renderInspo() {
  const tags = ["All", ...new Set(INSPO.map((x) => x.aesthetic))];
  $("inspo-filters").replaceChildren(
    ...tags.map((t) => {
      const b = button(t, () => {
        inspoFilter = t;
        renderInspo();
      });
      b.classList.toggle("on", t === inspoFilter);
      b.setAttribute("aria-pressed", String(t === inspoFilter));
      return b;
    }),
  );
  $("inspo-grid").replaceChildren(
    ...INSPO.filter(
      (x) => inspoFilter === "All" || x.aesthetic === inspoFilter,
    ).map((item) => {
      const card = node("figure", null, "inspo-card");
      const pick = button("", () => useInspo(item), "inspo-pick");
      pick.setAttribute("aria-label", `Recreate this look: ${item.alt}`);
      const img = image(inspoUrl(item, 600), item.alt);
      img.width = 600;
      img.height = Math.round(600 * item.ratio);
      pick.append(img, node("span", "Recreate this look →", "inspo-cta"));
      const credit = node("a", "Photo: " + item.by);
      credit.href = `https://unsplash.com/@${item.user}?utm_source=outfit_looks&utm_medium=referral`;
      credit.target = "_blank";
      credit.rel = "noopener noreferrer";
      const cap = node("figcaption");
      cap.append(node("span", item.aesthetic, "inspo-tag"), credit);
      card.append(pick, cap);
      return card;
    }),
  );
}
function openInspo() {
  pollGeneration++;
  renderInspo();
  panel("inspo-panel");
  scrollTo(0, 0);
}
// Picking an inspiration photo starts a new look with it as the reference.
function useInspo(item) {
  $("new-look").onclick();
  $("photo").value = "";
  if (localReference) URL.revokeObjectURL(localReference);
  localReference = null;
  $("url-details").open = true;
  $("image-url").value = inspoUrl(item, 1080);
  $("image-url").oninput();
  scrollTo(0, 0);
  message("Inspiration added. Now set your budget.");
  $("budget").focus();
}
$("inspo-nav").onclick = openInspo;
$("browse-inspo").onclick = openInspo;
$("inspo-own").onclick = () => $("new-look").onclick();
