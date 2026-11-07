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
  n.onerror = () => {
    n.alt = "Product image unavailable";
  };
  return n;
}
function message(text, isError = false) {
  $("notice").textContent = text;
  $("notice").hidden = false;
  $("notice").className = isError ? "notice error" : "notice";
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
    throw new Error(
      typeof v?.detail === "string"
        ? v.detail
        : `Request failed (${r.status}). Please try again.`,
    );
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
  for (const n of [
    "input-panel",
    "progress",
    "look-panel",
    "library-panel",
    "shared-panel",
  ])
    $(n).hidden = n !== id;
}
function setBusy(on) {
  busy = on;
  $("create").disabled = on;
  $("look-panel").inert = on;
}
async function patch(data) {
  if (!signed() || busy) return;
  setBusy(true);
  try {
    look = await api(
      "/api/looks/" + look.id,
      { revision: look.revision, ...data },
      "PATCH",
    );
    render();
    message("Changes saved.");
  } finally {
    setBusy(false);
  }
}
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
function render() {
  panel("look-panel");
  $("look-name").value = look.name;
  $("look-budget").value = (look.budget_cents / 100).toFixed(2);
  $("revoke").hidden = !look.share_hash;
  $("share-box").hidden = true;
  $("reference").hidden = true;
  const ref = localReference || look.reference_url;
  if (ref) {
    $("reference").src = ref;
    $("reference").hidden = false;
    $("reference-note").textContent =
      "Reference stays private and is omitted from view links.";
  } else
    $("reference-note").textContent =
      "The uploaded reference was deleted after processing. The saved product selections remain available.";
  const t = $("totals");
  t.replaceChildren(
    node("span", "New-purchase subtotal"),
    node("strong", money(look.total_cents)),
    node(
      "p",
      look.feasible
        ? `${money(look.budget_cents - look.total_cents)} remaining`
        : `Budget: ${money(look.budget_cents)}`,
    ),
    node("p", "Listed prices · excludes shipping and taxes", "muted"),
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
    state.append(node("h2", "A complete look does not fit yet"));
    state.append(
      node(
        "p",
        look.minimum_cents == null
          ? "At least one included category has no usable priced product, or products conflict. Exclude that category or try another photo."
          : `Minimum complete subtotal found: ${money(look.minimum_cents)} — ${money(Math.max(0, look.minimum_cents - look.budget_cents))} above budget. Raise the budget, exclude a category, or mark a selected piece as already owned.`,
      ),
    );
  } else {
    state.append(
      node("h2", "Your selected look"),
      node(
        "p",
        "Review the detected categories below. Correct or exclude any item before saving or sharing.",
      ),
    );
  }
  for (const w of look.warnings || []) state.append(node("p", w, "muted"));
  $("groups").replaceChildren();
  for (const g of look.groups) {
    const section = node("section", null, "category");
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
      patch({ groups: [{ id: g.id, category: cat.value }] }).catch(error);
    head.append(
      check("Include", g.included, (v) =>
        patch({ groups: [{ id: g.id, included: v }] }),
      ),
      cat,
    );
    section.append(head, node("p", g.label, "muted"));
    const p = g.candidates.find((p) => p.id === g.selected_id);
    if (p) {
      const { card, info } = product(p, g.owned);
      const actions = node("div", null, "actions");
      actions.append(
        check("Lock this piece", g.locked, (v) =>
          patch({ groups: [{ id: g.id, locked: v }] }),
        ),
        check("Already own this", g.owned, (v) =>
          patch({ groups: [{ id: g.id, owned: v }] }),
        ),
      );
      const list = node("div", null, "candidates");
      list.hidden = true;
      const replace = button("Replace", () => {
        list.hidden = !list.hidden;
        replace.textContent = list.hidden ? "Replace" : "Hide alternatives";
      });
      replace.disabled = g.locked || g.owned;
      if (g.locked || g.owned)
        replace.title = "Unlock and unmark owned to replace this piece";
      actions.append(
        replace,
        button("Use in a new look", () => {
          seed = { lookId: look.id, groupId: g.id };
          $("seed-label").textContent = `Starting with: ${p.name}`;
          $("seed-label").hidden = false;
          panel("input-panel");
        }),
      );
      info.append(actions);
      section.append(card);
      for (const alt of g.candidates.filter((x) => x.id !== p.id)) {
        const c = node("div", null, "candidate");
        c.append(
          image(alt.image_url, alt.name),
          node("p", alt.name),
          node("strong", money(alt.price_cents)),
        );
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
        const duplicate = other.some((x) => x.selected_id === alt.id);
        const choose = button(
          duplicate
            ? "Already selected"
            : cost > look.budget_cents
              ? "Over budget"
              : "Choose this",
          () => patch({ groups: [{ id: g.id, selected_id: alt.id }] }),
        );
        choose.disabled =
          duplicate || cost > look.budget_cents || g.locked || g.owned;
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
          "No usable selected product. Exclude this category or raise the budget.",
        ),
      );
    $("groups").append(section);
  }
  $("filters").textContent = JSON.stringify(look.filters, null, 2);
  $("share").disabled = !look.feasible;
}
async function openLook(id) {
  if (!signed()) return;
  look = await api("/api/looks/" + id);
  localReference = null;
  sessionStorage.setItem("lastLook", id);
  render();
}
async function poll(id) {
  const generation = ++pollGeneration;
  panel("progress");
  $("stage").textContent = "Finding visually similar fashion products…";
  sessionStorage.setItem("activeJob", id);
  while (generation === pollGeneration && window.__auth?.user) {
    const job = await api("/api/jobs/" + id);
    $("stage").textContent =
      {
        queued: "Waiting to search…",
        searching: "Finding similar fashion products…",
        selecting: "Checking categories and budget…",
        refining: "Checking the budget and searching lower-price alternatives…",
      }[job.stage] || job.stage;
    if (job.stage === "complete") {
      sessionStorage.removeItem("activeJob");
      look = await api("/api/looks/" + job.look_id);
      sessionStorage.setItem("lastLook", look.id);
      render();
      message("Look created and saved. Review the detected categories.");
      return;
    }
    if (job.stage === "failed") {
      sessionStorage.removeItem("activeJob");
      panel("input-panel");
      throw new Error(job.error);
    }
    await new Promise((r) => setTimeout(r, 1500));
  }
}
$("create-form").onsubmit = async (e) => {
  e.preventDefault();
  if (!signed() || busy) return;
  setBusy(true);
  try {
    let url = $("image-url").value.trim();
    const file = $("photo").files[0];
    const signature = JSON.stringify({
      url,
      file: file ? [file.name, file.size, file.lastModified] : null,
      budget: $("budget").value,
      occasion: $("occasion").value,
      seed,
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
        message("Uploading photo with temporary access…");
        url = (await api("/api/uploads", data)).image_url;
      }
      if (!url)
        throw new Error(
          "Choose a reference photo or provide a direct image URL.",
        );
      pending = {
        signature,
        body: {
          image_url: url,
          budget: $("budget").value,
          occasion: $("occasion").value,
          request_key: crypto.randomUUID(),
          ...(seed
            ? { seed_look_id: seed.lookId, seed_group_id: seed.groupId }
            : {}),
        },
      };
      sessionStorage.setItem("pendingCreate", JSON.stringify(pending));
    }
    const job = await api("/api/looks", pending.body);
    sessionStorage.setItem("activeJob", job.id);
    sessionStorage.removeItem("pendingCreate");
    await poll(job.id);
  } catch (e) {
    error(e);
  } finally {
    setBusy(false);
  }
};
$("photo").onchange = () => {
  const file = $("photo").files[0];
  if (localReference) URL.revokeObjectURL(localReference);
  localReference = file ? URL.createObjectURL(file) : null;
  $("input-preview").hidden = !file;
  if (file) $("input-preview").src = localReference;
};
$("apply-budget").onclick = () =>
  patch({ budget: $("look-budget").value }).catch(error);
$("save").onclick = () => patch({ name: $("look-name").value }).catch(error);
$("share").onclick = async () => {
  if (!signed()) return;
  try {
    const s = await api("/api/looks/" + look.id + "/share", {});
    look.share_hash = "active";
    $("share-box").hidden = false;
    $("share-url").value = location.origin + s.url;
    $("revoke").hidden = false;
    message("View link created. Only the selected outfit is public.");
  } catch (e) {
    error(e);
  }
};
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
$("new-look").onclick = () => {
  pollGeneration++;
  seed = null;
  $("seed-label").hidden = true;
  panel("input-panel");
};
$("library").onclick = async () => {
  if (!signed()) return;
  try {
    panel("library-panel");
    $("saved-list").replaceChildren(node("p", "Loading saved looks…"));
    const list = await api("/api/me/looks");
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
    pollGeneration++;
    look = null;
    $("groups").replaceChildren();
    $("saved-list").replaceChildren();
    panel(sharedToken ? "shared-panel" : "input-panel");
    return;
  }
  if (sharedToken) return;
  try {
    const job = sessionStorage.getItem("activeJob");
    const last = sessionStorage.getItem("lastLook");
    if (job) await poll(job);
    else if (last) await openLook(last);
  } catch (e) {
    error(e);
  }
});
(async () => {
  try {
    const c = await api("/api/capabilities");
    categories = c.categories;
    if (look) render();
    if (!c.uploads) {
      $("photo").disabled = true;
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
        card.append(node("h2", p.category), product(p.product).card);
        $("shared-pieces").append(card);
      }
      $("shared-total").textContent =
        "Listed item subtotal: " + money(s.listed_total_cents);
    }
  } catch (e) {
    error(e);
  }
})();
