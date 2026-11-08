/* Read-only job presentation. No timers invent inventory, products or match results. */
(() => {
  const el = (tag, text, cls) => {
    const n = document.createElement(tag);
    if (text != null) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  };
  const money = (v) =>
    Number.isInteger(v)
      ? new Intl.NumberFormat("en-US", {
          style: "currency",
          currency: "USD",
        }).format(v / 100)
      : "Not available";
  const validCrop = (b) =>
    Array.isArray(b) &&
    b.length === 4 &&
    b.every(Number.isFinite) &&
    b[0] >= 0 &&
    b[1] >= 0 &&
    b[2] <= 1 &&
    b[3] <= 1 &&
    b[0] < b[2] &&
    b[1] < b[3];
  function crop(ref, bounds, label, photoFree) {
    const frame = el("div", null, "reference-crop");
    const placeholder = el(
      "span",
      !ref
        ? "Reference unavailable"
        : !validCrop(bounds)
          ? "Region unavailable"
          : "Reference crop",
      "crop-placeholder",
    );
    frame.append(placeholder);
    if (photoFree) {
      frame.classList.add("requested-reference");
      placeholder.textContent = "Requested piece · no reference photo";
      return frame;
    }
    if (!ref || !validCrop(bounds)) return frame;
    const region = el("div", null, "crop-region");
    const img = el("img");
    img.alt = "Reference region: " + label;
    img.referrerPolicy = "no-referrer";
    img.hidden = true;
    const layout = () => {
      if (!img.naturalWidth || !img.naturalHeight) return;
      const [x1, y1, x2, y2] = bounds,
        w = frame.clientWidth || 180,
        h = frame.clientHeight || 210;
      const scale = Math.min(
        w / ((x2 - x1) * img.naturalWidth),
        h / ((y2 - y1) * img.naturalHeight),
      );
      const cropWidth = (x2 - x1) * img.naturalWidth * scale;
      const cropHeight = (y2 - y1) * img.naturalHeight * scale;
      Object.assign(region.style, {
        width: cropWidth + "px",
        height: cropHeight + "px",
        left: (w - cropWidth) / 2 + "px",
        top: (h - cropHeight) / 2 + "px",
      });
      Object.assign(img.style, {
        width: img.naturalWidth * scale + "px",
        height: img.naturalHeight * scale + "px",
        left: -x1 * img.naturalWidth * scale + "px",
        top: -y1 * img.naturalHeight * scale + "px",
      });
    };
    img.onload = () => {
      placeholder.hidden = true;
      img.hidden = false;
      layout();
    };
    img.onerror = () => {
      img.hidden = true;
      placeholder.hidden = false;
      placeholder.textContent = "Reference image unavailable";
    };
    region.append(img);
    frame.append(region);
    img.src = ref;
    frame.reflow = layout;
    return frame;
  }
  function create({ edit, priority, missing }) {
    const root = el("section", null, "reference-breakdown");
    root.setAttribute("aria-label", "Reference breakdown");
    const heading = el("div", null, "breakdown-heading");
    heading.append(
      el("h3", "Reference breakdown"),
      el("p", "Tentative observations · review what is visible", "muted"),
    );
    const sheet = el("div", null, "contact-sheet"),
      empty = el(
        "p",
        "Reference components will appear when the backend returns its inventory.",
        "inventory-empty",
      );
    const note = el(
      "p",
      "Live corrections are unavailable. Correct types, add missing pieces and save priorities after this job produces a saved look.",
      "muted",
    );
    const subtotal = el(
      "p",
      "Current subtotal: awaiting assessed selections",
      "current-subtotal",
    );
    const review = el("p", null, "muted");
    const priorities = el("p", null, "saved-reference-priority");
    const other = el("details", null, "other-observations"),
      otherSheet = el("div", null, "contact-sheet");
    other.append(
      el("summary", "Other reference observations · review"),
      otherSheet,
    );
    other.hidden = true;
    root.append(
      heading,
      empty,
      sheet,
      other,
      subtotal,
      note,
      review,
      priorities,
    );
    let cards = new Map(),
      order = [],
      reference = null,
      final = false,
      resultId = null,
      priorityBox = null;
    const states = {
      MATCH: "Supported visible match",
      CONTRADICTION: "Unresolved · conflicting details",
      UNKNOWN: "Uncertain · needs review",
    };
    function update(components = [], options = {}) {
      reference = options.reference || null;
      final = !!options.final;
      empty.hidden = components.length > 0;
      empty.textContent = options.photoFree
        ? "Your requested pieces are listed above. Product matches appear only after the backend returns them."
        : "Reference components will appear when the backend returns its inventory.";
      heading.querySelector("h3").textContent = options.photoFree
        ? "Requested pieces"
        : "Reference breakdown";
      heading.querySelector("p").textContent = options.photoFree
        ? "From your request · product matches still need review"
        : "Tentative observations · review what is visible";
      for (const c of components) {
        if (!order.includes(c.id)) order.push(c.id);
        const number = String(order.indexOf(c.id) + 1).padStart(2, "0");
        const facts = {
          category: c.category,
          label: c.label,
          crop: c.crop,
          features: c.features || c.reference_features || {},
          uncertainties: c.uncertainties || c.reference_uncertainties || [],
          reference,
          photoFree: !!options.photoFree,
        };
        let card = cards.get(c.id);
        if (!card) {
          card = el("article", null, "reference-piece");
          card.dataset.componentId = c.id;
          card.append(
            el("div", null, "crop-holder"),
            el("h4"),
            el("p", null, "component-state"),
            el("details"),
            el("div", null, "reference-actions"),
          );
          cards.set(c.id, card);
          (c.required === false || c.included === false
            ? otherSheet
            : sheet
          ).append(card);
        }
        const sig = JSON.stringify(facts);
        if (card.dataset.facts !== sig) {
          card.dataset.facts = sig;
          card
            .querySelector(".crop-holder")
            .replaceChildren(
              crop(reference, c.crop, c.label || c.category, options.photoFree),
            );
          card.querySelector("h4").textContent =
            number + " / " + (c.category || "unknown").toUpperCase();
          const details = card.querySelector("details"),
            open = details.open;
          details.replaceChildren(
            el(
              "summary",
              options.photoFree ? "Requested details" : "Reference details",
            ),
            el("p", c.label || "Description unknown"),
          );
          const dl = el("dl");
          for (const [k, v] of Object.entries(facts.features)) {
            dl.append(
              el("dt", k.replaceAll("_", " ")),
              el("dd", v || "Unknown"),
            );
          }
          details.append(dl);
          if (facts.uncertainties.length)
            details.append(
              el("p", "Needs review: " + facts.uncertainties.join("; ")),
            );
          details.open = open;
        }
        const status = options.statuses?.find(
          (s) => s.component_id === c.id,
        )?.status;
        const activity =
          options.activeId === c.id
            ? {
                RETRIEVE: "Searching candidates",
                REFINE_QUERY: "Searching missing details",
                RERANK: "Comparing candidates",
                OPTIMIZE_BASKET: "Checking basket budget",
              }[options.action]
            : null;
        const text =
          (states[status] ||
            activity ||
            (final
              ? "Unverified · review result"
              : options.photoFree
                ? "Requested · awaiting comparison"
                : "Tentative · awaiting comparison")) +
          (c.included === false
            ? " · not included"
            : c.required === false
              ? " · not required in this basket"
              : "");
        if (card.querySelector(".component-state").textContent !== text)
          card.querySelector(".component-state").textContent = text;
        const actions = card.querySelector(".reference-actions");
        if (final && !actions.childElementCount) {
          const b = el("button", "Correct / review piece");
          b.type = "button";
          b.onclick = () => edit(c.id);
          actions.append(b);
        }
        if (!final) actions.replaceChildren();
        let uncertainty = card.querySelector(".visible-uncertainty");
        if (!uncertainty) {
          uncertainty = el("p", null, "visible-uncertainty");
          card.querySelector(".component-state").after(uncertainty);
        }
        uncertainty.textContent = facts.uncertainties.length
          ? "Uncertain: " + facts.uncertainties[0]
          : "";
        card.classList.toggle("needs-review", status !== "MATCH");
        card.hidden = !components.some((x) => x.id === c.id);
      }
      for (const [id, card] of cards)
        card.hidden = !components.some((c) => c.id === id);
      other.hidden = ![...otherSheet.children].some((c) => !c.hidden);
      priorities.textContent = final
        ? components
            .filter((c) => c.importance_override)
            .map(
              (c) =>
                "Saved reference priority: " +
                (c.label || c.category) +
                (c.attributes?.emblem
                  ? " · graphic: " + c.attributes.emblem
                  : ""),
            )
            .join("; ")
        : "";
      subtotal.textContent = final
        ? "Current subtotal: " +
          money(options.subtotal) +
          " · see budget and purchase status below"
        : "Current subtotal: awaiting assessed selections";
      note.textContent = final
        ? "Correct a piece below, or add a missing piece. No detection is confirmed merely because a product was found."
        : "Live corrections are unavailable. Correct types, add missing pieces and save priorities after this job produces a saved look.";
      review.textContent = (options.relationships || []).length
        ? "Some reference regions may overlap. Review suspected duplicates in the result; distinct pieces have not been merged."
        : "";
      if (
        final &&
        options.canAdd !== false &&
        !root.querySelector(".add-reference-piece")
      ) {
        const b = el(
          "button",
          "Add a missing reference piece",
          "add-reference-piece",
        );
        b.type = "button";
        b.onclick = missing;
        root.append(b);
      }
    }
    function reset() {
      cards.clear();
      order = [];
      sheet.replaceChildren();
      otherSheet.replaceChildren();
      other.hidden = true;
      root.querySelector(".add-reference-piece")?.remove();
      priorityBox?.remove();
      priorityBox = null;
      resultId = null;
      reference = null;
      subtotal.textContent = "Current subtotal: awaiting assessed selections";
      review.textContent = "";
      priorities.textContent = "";
      empty.hidden = false;
    }
    function result(look, ref) {
      if (resultId && resultId !== look.id) reset();
      resultId = look.id;
      update(look.groups || [], {
        reference: ref,
        photoFree: look.filters?.some((f) => f.status === "no_reference"),
        final: true,
        canAdd: look.schema_version === 2,
        subtotal: look.total_cents,
        statuses: look.precision_quality?.components,
        relationships: look.reference_inventory?.relationships,
      });
      if (!priorityBox && look.schema_version === 2) {
        priorityBox = el("details", null, "priority-prompt");
        priorityBox.append(el("summary", "Which detail matters most?"));
        const form = el("form"),
          label = el("label", "Piece"),
          select = el("select");
        select.setAttribute("aria-label", "Piece to prioritize");
        for (const c of look.groups || []) {
          const o = el("option", c.label || c.category);
          o.value = c.id;
          select.append(o);
        }
        label.append(select);
        const detail = el(
            "label",
            "Graphic preference (optional; describe only visible details)",
          ),
          input = el("input");
        input.maxLength = 160;
        input.setAttribute("aria-label", "Graphic preference");
        detail.append(input);
        const save = el("button", "Save priority for this look");
        save.type = "submit";
        const ack = el("p");
        ack.setAttribute("role", "status");
        form.append(
          label,
          detail,
          el(
            "p",
            "Prioritizes a reference piece, not a product lock. A graphic preference is not a must-match constraint. Use the piece details for hard constraints.",
            "muted",
          ),
          save,
          ack,
        );
        form.onsubmit = async (e) => {
          e.preventDefault();
          save.disabled = true;
          ack.textContent = "Saving priority…";
          try {
            const confirmed = await priority(select.value, input.value.trim());
            const g = confirmed?.groups?.find((g) => g.id === select.value);
            ack.textContent =
              g?.importance_override &&
              g.importance === 5 &&
              (!input.value.trim() ||
                g.attributes?.emblem === input.value.trim())
                ? "Saved priority: " +
                  g.label +
                  (input.value.trim()
                    ? " · graphic: " + input.value.trim()
                    : "") +
                  ". Future recovery will use the saved reference preference."
                : "Priority was not acknowledged. Review the latest saved look before retrying.";
          } catch {
            ack.textContent = "Priority was not saved. Try again.";
          } finally {
            save.disabled = false;
          }
        };
        priorityBox.append(form);
        root.append(priorityBox);
      }
    }
    const reflow = () =>
      root.querySelectorAll(".reference-crop").forEach((f) => f.reflow?.());
    window.addEventListener("resize", reflow);
    return { root, update, result, reset, reflow };
  }
  window.OutfitLoading = { create, validCrop };
})();
