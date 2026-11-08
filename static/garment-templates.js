/* Parametric garment templates and label-colour hints.
 *
 * Pure, browser/Node importable. The hologram module fits these templates to the
 * shared male/female skeleton; app.js's slot mapping chooses which pieces wear them.
 */

export const TEMPLATE_BY_CATEGORY = {
  "t-shirt": "tshirt",
  shirt: "shirt",
  blouse: "shirt",
  top: "tshirt",
  "tank top": "tank",
  dress: "dress",
  skirt: "skirt",
  pants: "pants",
  shorts: "shorts",
  leggings: "leggings",
  tights: "leggings",
  jumpsuit: "jumpsuit",
  jacket: "jacket",
  coat: "coat",
  cape: "coat",
  cardigan: "cardigan",
  sweater: "sweater",
  sweatshirt: "sweater",
  vest: "vest",
  tracksuit: "jumpsuit",
  swimsuit: "jumpsuit",
  rashguard: "shirt",
  "sports bra": "tank",
  shoe: "shoe",
  sock: null,
  bag: null,
  wallet: null,
  necklace: null,
  earring: null,
  bracelet: null,
  ring: null,
  anklet: null,
  pendant: null,
  brooch: null,
  watch: null,
  cufflink: null,
  hat: "hat",
  headband: null,
  "hair accessory": null,
  glasses: "glasses",
  scarf: null,
  belt: null,
  glove: null,
  tie: null,
  keyring: null,
};

export const GARMENT_TEMPLATES = [
  "tshirt",
  "shirt",
  "sweater",
  "cardigan",
  "jacket",
  "coat",
  "vest",
  "tank",
  "dress",
  "jumpsuit",
  "pants",
  "shorts",
  "skirt",
  "leggings",
  "shoe",
  "hat",
  "glasses",
];

/* About forty common fashion colour words. Values are intentionally matte so the
 * hologram tint and lighting read on the garment rather than blowing out. */
export const COLOR_HEX = {
  black: 0x17181a,
  white: 0xf4f2ec,
  ivory: 0xeee8d8,
  cream: 0xe9ddc3,
  beige: 0xcdbb9b,
  tan: 0xbc9a6d,
  camel: 0xb28556,
  brown: 0x6d4a33,
  chocolate: 0x4a2f24,
  taupe: 0x8c7f70,
  grey: 0x858784,
  gray: 0x858784,
  charcoal: 0x3a3d3c,
  silver: 0xc2c7ca,
  navy: 0x202b47,
  blue: 0x315d9c,
  "royal blue": 0x2449a1,
  "sky blue": 0x8bb7d8,
  "light blue": 0xa8c4dd,
  teal: 0x227a77,
  turquoise: 0x36b1ab,
  mint: 0x9fceb7,
  green: 0x3d7346,
  olive: 0x62653a,
  khaki: 0xad9a72,
  sage: 0x93a68c,
  emerald: 0x1f7449,
  lime: 0x8fbe3d,
  yellow: 0xd8bd45,
  mustard: 0xab7c2e,
  gold: 0xbe9b33,
  orange: 0xc87531,
  rust: 0x9d4b2d,
  coral: 0xd57969,
  peach: 0xe3a98d,
  red: 0xa92822,
  crimson: 0x961d2c,
  burgundy: 0x5b2030,
  maroon: 0x551f22,
  wine: 0x642033,
  pink: 0xd894aa,
  blush: 0xdcbcc1,
  magenta: 0xa42b72,
  purple: 0x64398a,
  lavender: 0xae96cf,
  violet: 0x72449a,
  plum: 0x573456,
  lilac: 0xbda9d6,
  denim: 0x3d5c8c,
  indigo: 0x2c3b63,
};

const COLOR_KEYS = Object.keys(COLOR_HEX).sort(
  (a, b) => b.length - a.length,
);

export function templateForCategory(category) {
  const key = String(category == null ? "" : category)
    .trim()
    .toLowerCase();
  return Object.prototype.hasOwnProperty.call(TEMPLATE_BY_CATEGORY, key)
    ? TEMPLATE_BY_CATEGORY[key]
    : null;
}

export function colorFromLabel(label) {
  const text = String(label == null ? "" : label).toLowerCase();
  if (!text) return null;
  const words = text.match(/[a-z]+/g) || [];
  // Prefer a two-word shade ("royal blue", "sky blue") over its second word.
  for (let i = 0; i < words.length - 1; i += 1) {
    const pair = words[i] + " " + words[i + 1];
    if (Object.prototype.hasOwnProperty.call(COLOR_HEX, pair)) {
      return COLOR_HEX[pair];
    }
  }
  for (const word of words) {
    if (Object.prototype.hasOwnProperty.call(COLOR_HEX, word)) {
      return COLOR_HEX[word];
    }
  }
  return null;
}

// The browser does not need this, but the Node test harness reads the table.
export const COLOR_NAMES = COLOR_KEYS;
