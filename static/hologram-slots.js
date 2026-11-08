/* Pure slot mapping for the 360° outfit preview.
 *
 * No DOM, no network. app.js passes the loaded `look` object; the result is the
 * at-most-six selected pieces the mannequin can wear, in head-to-toe slot order.
 * Mirrored nowhere else: the browser is the only consumer.
 */

const SLOT_BY_CATEGORY = {
  // head
  hat: "head",
  headband: "head",
  "hair accessory": "head",
  glasses: "face",
  // torso
  "t-shirt": "torso",
  shirt: "torso",
  blouse: "torso",
  top: "torso",
  "tank top": "torso",
  sweater: "torso",
  sweatshirt: "torso",
  cardigan: "torso",
  vest: "torso",
  "sports bra": "torso",
  // outer
  jacket: "outer",
  coat: "outer",
  cape: "outer",
  // full
  dress: "full",
  jumpsuit: "full",
  tracksuit: "full",
  swimsuit: "full",
  // legs
  pants: "legs",
  shorts: "legs",
  skirt: "legs",
  leggings: "legs",
  tights: "legs",
  // feet
  shoe: "feet",
  sock: "feet",
};

export function slotForCategory(category) {
  const key = String(category == null ? "" : category)
    .trim()
    .toLowerCase();
  return Object.prototype.hasOwnProperty.call(SLOT_BY_CATEGORY, key)
    ? SLOT_BY_CATEGORY[key]
    : null;
}

function selectedProduct(group) {
  if (!group || group.included !== true || group.selected_id == null) return null;
  const candidates = Array.isArray(group.candidates) ? group.candidates : [];
  const product = candidates.find(
    (p) => p && p.id != null && String(p.id) === String(group.selected_id),
  );
  return product || null;
}

function pieceFrom(group, product, slot) {
  return {
    slot,
    groupId: String(group.id),
    productId: String(product.id),
    name: String(product.name == null ? "" : product.name),
    imageUrl: product.image_url == null ? null : String(product.image_url),
    category: String(group.category == null ? "" : group.category),
    label: String(group.label == null ? "" : group.label),
  };
}

/* All eligible body slots before the six-piece cap, in head-to-toe order:
 * head (hat/headband), face (glasses), torso/full, outer, legs, feet.
 * A full piece therefore displaces a separate bottom. */
function eligibleSlots(look) {
  const groups = Array.isArray(look && look.groups) ? look.groups : [];
  const found = {};
  let body = null;

  for (const group of groups) {
    const product = selectedProduct(group);
    if (!product) continue;
    const slot = slotForCategory(group.category);
    if (!slot) continue; // bag, jewelry, watch, belt, scarf, etc.
    if (slot === "torso" || slot === "full") {
      // "torso/full" is one priority tier: the earliest detected piece wins.
      if (!body) body = pieceFrom(group, product, slot);
      continue;
    }
    if (!found[slot]) found[slot] = pieceFrom(group, product, slot);
  }

  const pieces = [];
  if (found.head) pieces.push(found.head);
  if (found.face) pieces.push(found.face);
  if (body) pieces.push(body);
  if (found.outer) pieces.push(found.outer);
  if (!(body && body.slot === "full") && found.legs) pieces.push(found.legs);
  if (found.feet) pieces.push(found.feet);
  return pieces;
}

export function eligiblePieceCount(look) {
  return eligibleSlots(look).length;
}

export function outfitSlots(look) {
  return eligibleSlots(look).slice(0, 6);
}

// app.js is a classic script, so the module hangs the two pure functions where it
// can call them. Node's test harness imports the named exports directly.
if (typeof window !== "undefined") {
  window.outfitSlots = outfitSlots;
  window.outfitEligibleCount = eligiblePieceCount;
}
