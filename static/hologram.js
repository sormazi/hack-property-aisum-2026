/* 360° solid-mannequin outfit preview.
 *
 * app.js calls window.__hologram.update(slots, lookId) after a look is rendered.
 * Everything WebGL lives here: one renderer, one scene, procedural bodies, garment
 * shells textured from the authenticated /api/looks/{lid}/garment/{pid} endpoint.
 * If Three.js or WebGL is unavailable the same panel shows a static DOM fallback.
 */

const SPIN_SECONDS = 12;
const RESUME_MS = 3000;
const BODY_KEY = "outfitMannequinBody";
const FALLBACK_NOTE = "3D preview is unavailable here. Showing the selected pieces.";

const SLOT_LABELS = {
  head: "Hat",
  face: "Glasses",
  torso: "Top",
  outer: "Outer",
  full: "Full body",
  legs: "Bottom",
  feet: "Shoes",
};
const FALLBACK_RANK = {
  head: 0,
  face: 1,
  full: 2,
  torso: 3,
  outer: 4,
  legs: 5,
  feet: 6,
};

/* Body proportions. Both forms share the same joint heights so a garment shell can
 * be rebuilt from either without re-authoring the profile. */
const HIP_Y = 1.02;
const WAIST_Y = 1.36;
const CHEST_Y = 1.66;
const SHOULDER_Y = 1.92;
const NECK_Y = 2.0;
const HEAD_Y = 2.24;
const ANKLE_Y = 0.1;

const BODY_SPECS = {
  male: {
    hipR: 0.25,
    waistR: 0.215,
    chestR: 0.3,
    shoulderR: 0.335,
    neckR: 0.082,
    depth: 0.7,
    legOffset: 0.125,
    legTopR: 0.112,
    kneeR: 0.075,
    ankleR: 0.06,
    armR: 0.077,
    armLen: 0.71,
    shoulderX: 0.3,
    armOut: 0.1,
    footR: 0.056,
    footLen: 0.235,
    headR: 0.185,
    headScale: [0.88, 1.08, 0.92],
  },
  female: {
    hipR: 0.288,
    waistR: 0.184,
    chestR: 0.252,
    shoulderR: 0.255,
    neckR: 0.07,
    depth: 0.66,
    legOffset: 0.108,
    legTopR: 0.1,
    kneeR: 0.066,
    ankleR: 0.051,
    armR: 0.062,
    armLen: 0.69,
    shoulderX: 0.225,
    armOut: 0.115,
    footR: 0.049,
    footLen: 0.215,
    headR: 0.176,
    headScale: [0.88, 1.1, 0.92],
  },
};

/* Three.js is loaded through the import map, but asynchronously and without a
 * top-level await, so a slow CDN never delays auth.js or app.js. A blocked CDN
 * ends in the same static fallback as a browser without WebGL. */
let THREE = null;
let threeState = "idle";
let threeRequest = null;

function loadThree() {
  if (threeRequest) return threeRequest;
  threeState = "loading";
  threeRequest = import("three")
    .then((module) => {
      THREE = module;
      threeState = "ready";
      if (sceneRequested) applyScene();
    })
    .catch((error) => {
      threeState = "failed";
      console.warn(
        "[hologram] Three.js unavailable; using the static preview",
        error,
      );
      showFallback();
    });
  return threeRequest;
}

const BODY_VERT = `
  varying vec3 vLocal;
  varying vec3 vWorld;
  varying vec3 vNormalW;
  void main() {
    vLocal = position;
    vec4 world = modelMatrix * vec4(position, 1.0);
    vWorld = world.xyz;
    vNormalW = normalize(mat3(modelMatrix) * normal);
    gl_Position = projectionMatrix * viewMatrix * world;
  }
`;

const GARMENT_FRAG = `
  uniform sampler2D uMap;
  uniform vec2 uRegion;
  varying vec3 vLocal;
  varying vec3 vWorld;
  varying vec3 vNormalW;
  void main() {
    float angle = atan(vLocal.x, vLocal.z);
    float front = step(abs(angle), 1.5707963);
    float frontU = clamp(angle / 3.14159265 + 0.5, 0.0, 1.0);
    // The back half mirrors the same image around its own centre, so a 360°
    // spin never lands on an empty side.
    float shifted = angle > 0.0 ? angle - 3.14159265 : angle + 3.14159265;
    float backU = clamp(shifted / 3.14159265 + 0.5, 0.0, 1.0);
    float u = mix(backU, frontU, front);
    float span = max(uRegion.y - uRegion.x, 0.0001);
    float yN = clamp((vLocal.y - uRegion.x) / span, 0.0, 1.0);
    vec4 tex = texture2D(uMap, vec2(u, yN));
    if (tex.a < 0.06) discard;
    float diff = 0.66 + 0.34 * max(
      dot(normalize(vNormalW), normalize(vec3(0.35, 0.85, 0.55))), 0.0);
    float dim = mix(0.76, 1.0, front);
    gl_FragColor = vec4(tex.rgb * diff * dim, tex.a);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }
`;

let reducedQuery = null;
try {
  reducedQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
} catch {
  reducedQuery = null;
}

function prefersReduced() {
  return Boolean(reducedQuery && reducedQuery.matches);
}

let bodyChoice = readBody();

let mountElement = null;
let stageElement = null;
let resizeObserver = null;
let intersectionObserver = null;
let visible = false;

let renderer = null;
let scene = null;
let camera = null;
let mannequin = null;
let bodyGroup = null;
let bodyGeometries = [];
let baseGroup = null;
let bodyMaterial = null;

let currentSlots = [];
let lookId = null;
let sceneRequested = false;
let garmentCache = new Map();
let garmentMeshes = [];
let garmentMaterials = [];

let raf = 0;
let lastFrame = 0;
let dragging = false;
let dragX = 0;
let manualUntil = 0;
let fallbackPermanent = false;

function readBody() {
  try {
    return localStorage.getItem(BODY_KEY) === "female" ? "female" : "male";
  } catch {
    return "male";
  }
}

function writeBody(value) {
  try {
    localStorage.setItem(BODY_KEY, value);
  } catch {
    /* Storage can be unavailable in private windows; the default still works. */
  }
}

function buildBody(group) {
  const spec = BODY_SPECS[bodyChoice];
  const geometries = [];

  function add(geometry) {
    group.add(new THREE.Mesh(geometry, bodyMaterial));
    geometries.push(geometry);
  }

  const torsoPoints = [
    new THREE.Vector2(spec.hipR * 0.84, HIP_Y - 0.06),
    new THREE.Vector2(spec.hipR, HIP_Y + 0.02),
    new THREE.Vector2(spec.waistR, WAIST_Y),
    new THREE.Vector2(spec.chestR, CHEST_Y),
    new THREE.Vector2(spec.shoulderR, SHOULDER_Y - 0.04),
    new THREE.Vector2(spec.neckR * 1.7, SHOULDER_Y + 0.01),
  ];
  const torso = new THREE.LatheGeometry(torsoPoints, 40);
  torso.scale(1, 1, spec.depth);
  add(torso);

  const neck = new THREE.CylinderGeometry(
    spec.neckR,
    spec.neckR * 1.15,
    NECK_Y - (SHOULDER_Y - 0.03),
    16,
  );
  neck.translate(0, (SHOULDER_Y - 0.03 + NECK_Y) / 2, 0);
  add(neck);

  const head = new THREE.SphereGeometry(spec.headR, 28, 20);
  head.scale(spec.headScale[0], spec.headScale[1], spec.headScale[2]);
  head.translate(0, HEAD_Y, 0);
  add(head);

  for (const side of [-1, 1]) {
    const legLen = HIP_Y - ANKLE_Y;
    const leg = new THREE.CylinderGeometry(
      spec.legTopR,
      spec.ankleR,
      legLen,
      20,
    );
    leg.scale(1, 1, 0.92);
    leg.translate(side * spec.legOffset, ANKLE_Y + legLen / 2, 0);
    add(leg);

    const foot = new THREE.CapsuleGeometry(
      spec.footR,
      Math.max(0.01, spec.footLen - spec.footR * 2),
      4,
      10,
    );
    foot.rotateX(Math.PI / 2);
    foot.scale(1, 0.82, 1);
    foot.translate(side * spec.legOffset, 0.076, 0.052);
    add(foot);

    const angle = side * spec.armOut;
    const arm = new THREE.CapsuleGeometry(
      spec.armR,
      Math.max(0.01, spec.armLen - spec.armR * 2),
      4,
      10,
    );
    arm.rotateZ(angle);
    arm.translate(
      side * spec.shoulderX + Math.sin(angle) * spec.armLen * 0.5,
      SHOULDER_Y - Math.cos(angle) * spec.armLen * 0.5,
      0,
    );
    add(arm);

    const hand = new THREE.SphereGeometry(spec.armR * 1.15, 14, 10);
    hand.scale(0.9, 1.3, 0.85);
    hand.translate(
      side * spec.shoulderX + Math.sin(angle) * spec.armLen,
      SHOULDER_Y - Math.cos(angle) * spec.armLen,
      0,
    );
    add(hand);

    const shoulder = new THREE.SphereGeometry(spec.armR * 1.12, 16, 12);
    shoulder.translate(
      side * (spec.shoulderX - 0.012),
      SHOULDER_Y - 0.02,
      0,
    );
    add(shoulder);
  }

  return geometries;
}

function torsoShell(spec, inflation, extraDown) {
  const bottom = HIP_Y - extraDown;
  const points = [
    new THREE.Vector2(spec.hipR * inflation * 0.96, bottom),
    new THREE.Vector2(spec.hipR * inflation, HIP_Y + 0.02),
    new THREE.Vector2(spec.waistR * inflation, WAIST_Y),
    new THREE.Vector2(spec.chestR * inflation, CHEST_Y),
    new THREE.Vector2(spec.shoulderR * inflation, SHOULDER_Y - 0.05),
    new THREE.Vector2(spec.neckR * 1.9, SHOULDER_Y - 0.01),
  ];
  const geometry = new THREE.LatheGeometry(points, 44);
  geometry.scale(1, 1, spec.depth);
  return { geometries: [geometry], region: [bottom, SHOULDER_Y - 0.01] };
}

/* A cropped outer layer: it covers the chest and shoulders but leaves the
 * lower shirt visible, so both selected pieces read on the mannequin. */
function outerShell(spec) {
  const bottom = WAIST_Y - 0.04;
  const points = [
    new THREE.Vector2(spec.waistR * 1.17, bottom),
    new THREE.Vector2(spec.waistR * 1.18, WAIST_Y),
    new THREE.Vector2(spec.chestR * 1.17, CHEST_Y),
    new THREE.Vector2(spec.shoulderR * 1.14, SHOULDER_Y - 0.05),
    new THREE.Vector2(spec.neckR * 2.0, SHOULDER_Y - 0.01),
  ];
  const geometry = new THREE.LatheGeometry(points, 44);
  geometry.scale(1, 1, spec.depth);
  return { geometries: [geometry], region: [bottom, SHOULDER_Y - 0.01] };
}

function legsShell(spec, inflation) {
  const top = HIP_Y + 0.02;
  const bottom = ANKLE_Y;
  const length = top - bottom;
  const geometry = new THREE.CylinderGeometry(
    spec.legTopR * inflation,
    spec.ankleR * inflation * 1.05,
    length,
    22,
  );
  geometry.scale(1, 1, 0.93);
  geometry.translate(spec.legOffset, bottom + length / 2, 0);
  const other = geometry.clone();
  other.translate(-2 * spec.legOffset, 0, 0);
  return { geometries: [geometry, other], region: [bottom, top] };
}

function feetShell(spec, inflation) {
  const radius = spec.footR * inflation;
  const length = spec.footLen * inflation;
  const geometry = new THREE.CapsuleGeometry(
    radius,
    Math.max(0.01, length - radius * 2),
    4,
    12,
  );
  geometry.rotateX(Math.PI / 2);
  geometry.scale(1, 0.95, 1);
  geometry.translate(spec.legOffset, 0.078, 0.052);
  const other = geometry.clone();
  other.translate(-2 * spec.legOffset, 0, 0);
  return {
    geometries: [geometry, other],
    region: [0.078 - radius * 0.95, 0.078 + radius * 0.95],
  };
}

function headShell(spec) {
  const radius = spec.headR * 1.1;
  const geometry = new THREE.SphereGeometry(
    radius,
    26,
    14,
    0,
    Math.PI * 2,
    0,
    Math.PI * 0.46,
  );
  geometry.scale(spec.headScale[0], spec.headScale[1], spec.headScale[2]);
  geometry.translate(0, HEAD_Y, 0);
  const top = HEAD_Y + radius * spec.headScale[1];
  const bottom =
    HEAD_Y + radius * spec.headScale[1] * Math.cos(Math.PI * 0.46);
  return { geometries: [geometry], region: [bottom, top] };
}

function glassesShell(spec) {
  const radius = spec.headR * 1.18;
  const geometry = new THREE.CylinderGeometry(
    radius,
    radius,
    0.065,
    32,
    1,
    true,
    -Math.PI * 0.42,
    Math.PI * 0.84,
  );
  geometry.scale(spec.headScale[0], 1, spec.headScale[2]);
  geometry.translate(0, HEAD_Y + 0.02, 0);
  return {
    geometries: [geometry],
    region: [HEAD_Y - 0.012, HEAD_Y + 0.053],
  };
}

function fullShell(spec) {
  const hem = HIP_Y - 0.52;
  const points = [
    new THREE.Vector2(spec.hipR * 1.36, hem),
    new THREE.Vector2(spec.hipR * 1.2, HIP_Y - 0.12),
    new THREE.Vector2(spec.hipR * 1.12, HIP_Y + 0.02),
    new THREE.Vector2(spec.waistR * 1.14, WAIST_Y),
    new THREE.Vector2(spec.chestR * 1.1, CHEST_Y),
    new THREE.Vector2(spec.shoulderR * 1.06, SHOULDER_Y - 0.05),
    new THREE.Vector2(spec.neckR * 1.9, SHOULDER_Y - 0.01),
  ];
  const geometry = new THREE.LatheGeometry(points, 48);
  geometry.scale(1, 1, spec.depth * 1.02);
  return { geometries: [geometry], region: [hem, SHOULDER_Y - 0.01] };
}

function shellFor(slot) {
  const spec = BODY_SPECS[bodyChoice];
  if (slot === "torso") return torsoShell(spec, 1.075, 0.02);
  if (slot === "outer") return outerShell(spec);
  if (slot === "legs") return legsShell(spec, 1.14);
  if (slot === "feet") return feetShell(spec, 1.16);
  if (slot === "head") return headShell(spec);
  if (slot === "face") return glassesShell(spec);
  if (slot === "full") return fullShell(spec);
  return null;
}

function makeGarmentMaterial(texture, region) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uMap: { value: texture },
      uRegion: { value: new THREE.Vector2(region[0], region[1]) },
    },
    vertexShader: BODY_VERT,
    fragmentShader: GARMENT_FRAG,
    transparent: false,
    depthWrite: true,
    side: THREE.FrontSide,
  });
}

function clearGarments() {
  for (const mesh of garmentMeshes) {
    if (mannequin) mannequin.remove(mesh);
    mesh.geometry.dispose();
  }
  garmentMeshes = [];
  for (const material of garmentMaterials) material.dispose();
  garmentMaterials = [];
}

function rebuildGarments() {
  if (!mannequin) return;
  clearGarments();
  for (const slot of currentSlots) {
    const entry = garmentCache.get(slot.productId);
    if (!entry || entry.status !== "ready" || !entry.texture) continue;
    const shell = shellFor(slot.slot);
    if (!shell) continue;
    const material = makeGarmentMaterial(entry.texture, shell.region);
    for (const geometry of shell.geometries) {
      const mesh = new THREE.Mesh(geometry, material);
      mannequin.add(mesh);
      garmentMeshes.push(mesh);
    }
    garmentMaterials.push(material);
  }
}

function rebuildBody() {
  if (!mannequin || !bodyMaterial) return;
  if (bodyGroup) {
    mannequin.remove(bodyGroup);
    for (const geometry of bodyGeometries) geometry.dispose();
  }
  bodyGroup = new THREE.Group();
  bodyGeometries = buildBody(bodyGroup);
  mannequin.add(bodyGroup);
}

function clearGarmentCache() {
  for (const entry of garmentCache.values()) {
    if (entry.texture) entry.texture.dispose();
  }
  garmentCache.clear();
}

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("Product image failed to load"));
    image.src = url;
  });
}

/* When a retailer only provides a model shot, crop to the body region and drop
 * skin-coloured pixels (face, hands, legs) after the background flood-fill. The
 * mannequin then shows the garment itself instead of a photo of a person. */
const SLOT_CROPS = {
  torso: [0.08, 0.12, 0.92, 0.82],
  outer: [0.05, 0.1, 0.95, 0.82],
  legs: [0.1, 0.38, 0.9, 0.98],
  feet: [0.05, 0.62, 0.95, 1],
  head: [0.1, 0, 0.9, 0.48],
  face: [0.05, 0.12, 0.95, 0.55],
  full: [0.05, 0.03, 0.95, 0.99],
};

function skinLike(r, g, b) {
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const delta = max - min;
  if (delta === 0 || max === 0) return false;
  let hue;
  if (max === r) hue = ((g - b) / delta) % 6;
  else if (max === g) hue = (b - r) / delta + 2;
  else hue = (r - g) / delta + 4;
  hue *= 60;
  if (hue < 0) hue += 360;
  const saturation = delta / max;
  const value = max / 255;
  return (
    (hue <= 50 || hue >= 335) &&
    saturation >= 0.1 &&
    saturation <= 0.72 &&
    value >= 0.14
  );
}

function borderColour(data, width, height) {
  const points = [
    [0, 0],
    [width - 1, 0],
    [0, height - 1],
    [width - 1, height - 1],
    [width >> 1, 0],
    [width >> 1, height - 1],
    [0, height >> 1],
    [width - 1, height >> 1],
  ];
  let r = 0;
  let g = 0;
  let b = 0;
  let n = 0;
  for (const [x, y] of points) {
    const o = (y * width + x) * 4;
    if (data[o + 3] < 8) continue;
    r += data[o];
    g += data[o + 1];
    b += data[o + 2];
    n += 1;
  }
  return n ? [r / n, g / n, b / n] : null;
}

function keyedTexture(image, slot) {
  const sourceWidth = image.naturalWidth;
  const sourceHeight = image.naturalHeight;

  // Model/lifestyle shots contain visible skin; flat product shots do not.
  const sample = document.createElement("canvas");
  sample.width = 64;
  sample.height = 64;
  const sampleCtx = sample.getContext("2d", { willReadFrequently: true });
  sampleCtx.drawImage(image, 0, 0, 64, 64);
  const sampleData = sampleCtx.getImageData(0, 0, 64, 64).data;
  let sampleFg = 0;
  let sampleSkin = 0;
  for (let i = 0; i < sampleData.length; i += 4) {
    if (sampleData[i + 3] < 8) continue;
    sampleFg += 1;
    if (skinLike(sampleData[i], sampleData[i + 1], sampleData[i + 2])) {
      sampleSkin += 1;
    }
  }
  const modelShot = sampleFg > 0 && sampleSkin / sampleFg > 0.06;
  const crop = modelShot ? SLOT_CROPS[slot] : null;

  const width = crop
    ? Math.max(1, Math.round(sourceWidth * (crop[2] - crop[0])))
    : sourceWidth;
  const height = crop
    ? Math.max(1, Math.round(sourceHeight * (crop[3] - crop[1])))
    : sourceHeight;
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (crop) {
    ctx.drawImage(
      image,
      sourceWidth * crop[0],
      sourceHeight * crop[1],
      sourceWidth * (crop[2] - crop[0]),
      sourceHeight * (crop[3] - crop[1]),
      0,
      0,
      width,
      height,
    );
  } else {
    ctx.drawImage(image, 0, 0);
  }

  const pixels = ctx.getImageData(0, 0, width, height);
  const data = pixels.data;
  const background = borderColour(data, width, height);
  const seen = new Uint8Array(width * height);
  const stack = new Int32Array(width * height);
  let top = 0;

  const keyable = (i) => {
    const o = i * 4;
    if (data[o + 3] < 8) return true;
    const r = data[o];
    const g = data[o + 1];
    const b = data[o + 2];
    const max = Math.max(r, g, b);
    if (max >= 215 && max - Math.min(r, g, b) <= 30) return true;
    if (background) {
      const dr = r - background[0];
      const dg = g - background[1];
      const db = b - background[2];
      if (dr * dr + dg * dg + db * db <= 42 * 42) return true;
    }
    return false;
  };
  const push = (x, y) => {
    const i = y * width + x;
    if (!seen[i] && keyable(i)) {
      seen[i] = 1;
      stack[top++] = i;
    }
  };

  for (let x = 0; x < width; x += 1) {
    push(x, 0);
    push(x, height - 1);
  }
  for (let y = 0; y < height; y += 1) {
    push(0, y);
    push(width - 1, y);
  }
  while (top > 0) {
    const i = stack[--top];
    data[i * 4 + 3] = 0;
    const x = i % width;
    const y = (i / width) | 0;
    if (x > 0) push(x - 1, y);
    if (x + 1 < width) push(x + 1, y);
    if (y > 0) push(x, y - 1);
    if (y + 1 < height) push(x, y + 1);
  }

  // Remove visible skin only when it is a minority of the foreground, so a
  // skin-toned garment is not erased with the model.
  let foreground = 0;
  let skin = 0;
  for (let i = 0; i < data.length; i += 4) {
    if (data[i + 3] < 8) continue;
    foreground += 1;
    if (skinLike(data[i], data[i + 1], data[i + 2])) skin += 1;
  }
  if (
    foreground > 0 &&
    skin / foreground >= 0.08 &&
    skin / foreground <= 0.58
  ) {
    for (let i = 0; i < data.length; i += 4) {
      if (
        data[i + 3] >= 8 &&
        skinLike(data[i], data[i + 1], data[i + 2])
      ) {
        data[i + 3] = 0;
      }
    }
  }
  ctx.putImageData(pixels, 0, 0);

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.generateMipmaps = false;
  texture.minFilter = THREE.LinearFilter;
  return texture;
}

async function loadTexture(slot, entry) {
  let blobUrl = null;
  try {
    const token = await window.__auth?.token?.();
    if (!token) throw new Error("No signed-in user");
    if (!lookId) throw new Error("No look loaded");
    const response = await fetch(
      `/api/looks/${encodeURIComponent(lookId)}/garment/${encodeURIComponent(slot.productId)}`,
      { headers: { Authorization: `Bearer ${token}` } },
    );
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const blob = await response.blob();
    blobUrl = URL.createObjectURL(blob);
    const image = await loadImage(blobUrl);
    if (garmentCache.get(slot.productId) !== entry) return;
    const texture = keyedTexture(image, slot.slot);
    texture.anisotropy = Math.min(
      4,
      renderer?.capabilities?.getMaxAnisotropy?.() || 1,
    );
    entry.texture = texture;
    entry.status = "ready";
    if (currentSlots.some((s) => s.productId === slot.productId)) {
      rebuildGarments();
    }
  } catch {
    /* A broken product photo leaves the bare mannequin in place. */
    if (garmentCache.get(slot.productId) === entry) entry.status = "failed";
  } finally {
    if (blobUrl) URL.revokeObjectURL(blobUrl);
    renderOnce();
  }
}

function ensureTexture(slot) {
  const existing = garmentCache.get(slot.productId);
  if (existing) return existing;
  const entry = { status: "loading", texture: null };
  garmentCache.set(slot.productId, entry);
  loadTexture(slot, entry);
  return entry;
}

function buildBase() {
  const group = new THREE.Group();
  const pedestal = new THREE.Mesh(
    new THREE.CylinderGeometry(0.56, 0.62, 0.06, 48),
    new THREE.MeshStandardMaterial({
      color: 0x3c4247,
      roughness: 0.78,
      metalness: 0.12,
    }),
  );
  pedestal.position.y = 0;
  group.add(pedestal);

  const shadow = new THREE.Mesh(
    new THREE.CircleGeometry(0.5, 48),
    new THREE.MeshBasicMaterial({
      color: 0x000000,
      transparent: true,
      opacity: 0.22,
    }),
  );
  shadow.rotation.x = -Math.PI / 2;
  shadow.position.y = 0.031;
  group.add(shadow);
  return group;
}

function resize() {
  if (!renderer || !camera || !mountElement) return;
  const width = mountElement.clientWidth || stageElement?.clientWidth || 1;
  const height = mountElement.clientHeight || stageElement?.clientHeight || 1;
  renderer.setSize(width, height, false);
  camera.aspect = width / Math.max(1, height);
  camera.updateProjectionMatrix();
  renderOnce();
}

function renderOnce() {
  if (renderer && scene && camera) renderer.render(scene, camera);
}

function ensureScene() {
  if (renderer) return true;
  if (fallbackPermanent) return false;
  if (!mountElement) return false;
  if (!THREE) {
    if (threeState === "failed") {
      showFallback();
      return false;
    }
    loadThree();
    return false;
  }
  try {
    renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      powerPreference: "low-power",
    });
  } catch (error) {
    console.warn("[hologram] WebGL is unavailable; using the static preview", error);
    showFallback();
    return false;
  }

  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(0x000000, 0);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.domElement.className = "hologram-canvas";
  renderer.domElement.setAttribute("role", "img");
  renderer.domElement.addEventListener("webglcontextlost", (event) => {
    event.preventDefault();
    console.warn("[hologram] WebGL context lost; using the static preview");
    showFallback();
  });
  mountElement.replaceChildren(renderer.domElement);

  scene = new THREE.Scene();
  camera = new THREE.PerspectiveCamera(34, 1, 0.1, 20);
  camera.position.set(0, 1.26, 4.65);
  camera.lookAt(0, 1.24, 0);

  scene.add(new THREE.HemisphereLight(0xf5f7ff, 0x2b2f33, 1.15));
  const keyLight = new THREE.DirectionalLight(0xffffff, 2.2);
  keyLight.position.set(3, 6, 4);
  scene.add(keyLight);
  const fillLight = new THREE.DirectionalLight(0xdfe8ff, 1.0);
  fillLight.position.set(-4, 3, 2);
  scene.add(fillLight);
  const rimLight = new THREE.DirectionalLight(0xffffff, 0.8);
  rimLight.position.set(0, 4, -5);
  scene.add(rimLight);

  bodyMaterial = new THREE.MeshStandardMaterial({
    color: 0xd8d4cc,
    roughness: 0.86,
    metalness: 0.0,
  });

  mannequin = new THREE.Group();
  scene.add(mannequin);
  baseGroup = buildBase();
  scene.add(baseGroup);
  rebuildBody();
  resize();
  updateAria();
  return true;
}

function disposeScene() {
  stopLoop();
  clearGarments();
  if (bodyGroup) {
    if (mannequin) mannequin.remove(bodyGroup);
    for (const geometry of bodyGeometries) geometry.dispose();
  }
  bodyGroup = null;
  bodyGeometries = [];
  if (baseGroup) {
    if (scene) scene.remove(baseGroup);
    baseGroup.traverse((object) => {
      object.geometry?.dispose();
      object.material?.dispose();
    });
  }
  baseGroup = null;
  if (bodyMaterial) bodyMaterial.dispose();
  bodyMaterial = null;
  if (renderer) {
    renderer.dispose();
    renderer.domElement.remove();
  }
  renderer = null;
  scene = null;
  camera = null;
  mannequin = null;
}

function renderFallbackStack() {
  const box = document.getElementById("hologram-fallback");
  if (!box) return;
  box.hidden = false;
  box.replaceChildren();

  const figure = document.createElement("div");
  figure.className = "hologram-figure " + bodyChoice;

  const silhouette = document.createElement("div");
  silhouette.className = "hologram-silhouette";
  silhouette.setAttribute("aria-hidden", "true");

  const stack = document.createElement("div");
  stack.className = "hologram-stack";
  const ordered = [...currentSlots].sort(
    (a, b) => (FALLBACK_RANK[a.slot] ?? 9) - (FALLBACK_RANK[b.slot] ?? 9),
  );
  for (const slot of ordered) {
    if (!slot.imageUrl) continue;
    const img = document.createElement("img");
    img.src = slot.imageUrl;
    img.alt = `${SLOT_LABELS[slot.slot] || slot.slot}: ${slot.name}`;
    img.loading = "lazy";
    img.referrerPolicy = "no-referrer";
    img.onerror = () => img.remove();
    stack.append(img);
  }

  figure.append(silhouette, stack);
  box.append(figure);
  const note = document.createElement("p");
  note.className = "hologram-fallback-note";
  note.textContent = FALLBACK_NOTE;
  box.append(note);
}

function showFallback() {
  fallbackPermanent = true;
  disposeScene();
  clearGarmentCache();
  if (mountElement) mountElement.replaceChildren();
  renderFallbackStack();
}

function updateAria() {
  if (!renderer) return;
  const label = currentSlots.length
    ? "3D mannequin wearing " +
      currentSlots
        .map((slot) => `${SLOT_LABELS[slot.slot] || slot.slot}: ${slot.name}`)
        .join("; ")
    : "3D mannequin with no selected pieces";
  renderer.domElement.setAttribute("aria-label", label);
}

function applyScene() {
  if (fallbackPermanent) {
    renderFallbackStack();
    return;
  }
  if (!renderer && !ensureScene()) {
    if (fallbackPermanent) renderFallbackStack();
    return;
  }

  const wanted = new Set(currentSlots.map((s) => s.productId));
  for (const [productId, entry] of garmentCache) {
    if (!wanted.has(productId)) {
      if (entry.texture) entry.texture.dispose();
      garmentCache.delete(productId);
    }
  }
  for (const slot of currentSlots) ensureTexture(slot);
  rebuildGarments();
  renderOnce();
  updateLoop();
}

function update(slots, id) {
  currentSlots = Array.isArray(slots) ? slots.filter((s) => s && s.productId) : [];
  sceneRequested = true;
  const next = id
    ? String(id)
    : window.__hologramLookId
      ? String(window.__hologramLookId)
      : lookId;
  if (next && lookId !== next) {
    lookId = next;
    clearGarments();
    clearGarmentCache();
  }
  updateAria();
  applyScene();
}

function setBody(choice) {
  if (choice !== "male" && choice !== "female") return;
  bodyChoice = choice;
  writeBody(choice);
  if (fallbackPermanent || !renderer) {
    if (fallbackPermanent) renderFallbackStack();
    return;
  }
  rebuildBody();
  rebuildGarments();
  renderOnce();
  updateLoop();
}

function destroy() {
  disposeScene();
  clearGarmentCache();
  currentSlots = [];
  lookId = null;
  sceneRequested = false;
  window.__hologramSlots = null;
  window.__hologramLookId = null;
  const box = document.getElementById("hologram-fallback");
  if (box) {
    box.hidden = true;
    box.replaceChildren();
  }
  updateAria();
}

function shouldRun() {
  return Boolean(renderer && visible && !document.hidden && !fallbackPermanent);
}

function startLoop() {
  if (raf || !renderer) return;
  lastFrame = performance.now();
  raf = requestAnimationFrame(tick);
}

function stopLoop() {
  if (raf) cancelAnimationFrame(raf);
  raf = 0;
}

function updateLoop() {
  if (shouldRun()) startLoop();
  else stopLoop();
}

function tick(now) {
  raf = 0;
  if (!renderer) return;
  const dt = Math.min(0.06, Math.max(0, (now - lastFrame) / 1000));
  lastFrame = now;

  if (!prefersReduced() && mannequin && !dragging && now >= manualUntil) {
    mannequin.rotation.y += ((Math.PI * 2) / SPIN_SECONDS) * dt;
  }

  renderer.render(scene, camera);
  if (shouldRun()) raf = requestAnimationFrame(tick);
}

function onPointerDown(event) {
  if (!renderer || fallbackPermanent || event.button > 0) return;
  dragging = true;
  dragX = event.clientX;
  manualUntil = Infinity;
  if (stageElement) stageElement.classList.add("dragging");
}

function onPointerMove(event) {
  if (!dragging || !mannequin) return;
  const dx = event.clientX - dragX;
  dragX = event.clientX;
  mannequin.rotation.y += dx * 0.012;
}

function onPointerUp() {
  if (!dragging) return;
  dragging = false;
  manualUntil = performance.now() + RESUME_MS;
  if (stageElement) stageElement.classList.remove("dragging");
}

function mount(element) {
  if (!element || mountElement === element) return;
  mountElement = element;
  stageElement = element.closest(".hologram-stage") || element;

  if (typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver(() => resize());
    resizeObserver.observe(stageElement);
  }
  if (typeof IntersectionObserver !== "undefined") {
    intersectionObserver = new IntersectionObserver(
      (entries) => {
        visible = entries.some((entry) => entry.isIntersecting);
        updateLoop();
      },
      { threshold: 0.01 },
    );
    intersectionObserver.observe(stageElement);
  } else {
    visible = true;
  }

  document.addEventListener("visibilitychange", updateLoop);
  stageElement.addEventListener("pointerdown", onPointerDown);
  window.addEventListener("pointermove", onPointerMove);
  window.addEventListener("pointerup", onPointerUp);
  window.addEventListener("pointercancel", onPointerUp);

  if (reducedQuery?.addEventListener) {
    reducedQuery.addEventListener("change", () => {
      updateLoop();
      renderOnce();
    });
  }
}

window.__hologram = { mount, update, setBody, destroy };

const initialMount = document.getElementById("hologram-mount");
if (initialMount) mount(initialMount);
if (Array.isArray(window.__hologramSlots)) {
  update(window.__hologramSlots, window.__hologramLookId);
}
