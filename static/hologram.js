/* 360° hologram mannequin with parametric garments.
 *
 * app.js calls window.__hologram.update(slots, lookId) after a look is rendered.
 * The body is one merged, smoothed surface built from a shared landmark skeleton;
 * garments are template shells fitted to the same landmarks. Colour comes from the
 * detection label first, then a k-means dominant colour of the sanitized product
 * image, then neutral grey. No MCP or LLM call is made here.
 */

import { colorFromLabel, templateForCategory } from "./garment-templates.js";

const SPIN_SECONDS = 12;
const RESUME_MS = 3000;
const BODY_KEY = "outfitMannequinBody";
const FALLBACK_NOTE = "3D preview is unavailable here. Showing the selected pieces.";
const NEUTRAL = 0x8a8a86;
const BODY_COLOR = 0x3fe7dc;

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

/* One shared skeleton for both bodies. Garment templates read these same heights
 * and radii, so every crafted layer fits either mannequin. */
const SKELETON = {
  baseTop: 0.1,
  ankleY: 0.2,
  kneeY: 0.74,
  hipY: 1.3,
  waistY: 1.58,
  chestY: 1.9,
  shoulderY: 2.16,
  neckY: 2.25,
  headCenterY: 2.44,
  headTopY: 2.61,
};

const BODY_SPECS = {
  male: {
    shoulderR: 0.36,
    chestR: 0.3,
    waistR: 0.25,
    hipR: 0.27,
    neckR: 0.078,
    depth: 0.72,
    shoulderX: 0.375,
    shoulderCapR: 0.09,
    armTopR: 0.082,
    wristR: 0.047,
    armLen: 0.8,
    armOut: 0.17,
    legTopR: 0.12,
    kneeR: 0.082,
    ankleR: 0.06,
    legOffset: 0.15,
    headR: 0.152,
    headScale: [1.0, 1.1, 0.94],
    footW: 0.115,
    footL: 0.27,
  },
  female: {
    shoulderR: 0.28,
    chestR: 0.27,
    waistR: 0.185,
    hipR: 0.315,
    neckR: 0.068,
    depth: 0.66,
    shoulderX: 0.3,
    shoulderCapR: 0.075,
    armTopR: 0.066,
    wristR: 0.04,
    armLen: 0.78,
    armOut: 0.19,
    legTopR: 0.11,
    kneeR: 0.073,
    ankleR: 0.052,
    legOffset: 0.135,
    headR: 0.148,
    headScale: [1.0, 1.1, 0.94],
    footW: 0.105,
    footL: 0.25,
  },
};

let THREE = null;
let mergeGeometries = null;
let threeState = "idle";
let threeRequest = null;
let sceneRequested = false;

function loadThree() {
  if (threeRequest) return threeRequest;
  threeState = "loading";
  threeRequest = import("three")
    .then(async (three) => {
      THREE = three;
      try {
        const utils = await import(
          "three/addons/utils/BufferGeometryUtils.js"
        );
        mergeGeometries = utils.mergeGeometries;
      } catch (error) {
        console.warn(
          "[hologram] geometry merge helper unavailable; drawing parts",
          error,
        );
      }
      threeState = "ready";
      if (sceneRequested) applyScene();
    })
    .catch((error) => {
      threeState = "failed";
      console.warn("[hologram] Three.js unavailable; using the static preview", error);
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

const BODY_FRAG = `
  uniform vec3 uColor;
  uniform float uTime;
  uniform float uFlicker;
  uniform float uOpacity;
  varying vec3 vLocal;
  varying vec3 vWorld;
  varying vec3 vNormalW;
  void main() {
    vec3 viewDir = normalize(cameraPosition - vWorld);
    float facing = abs(dot(normalize(vNormalW), viewDir));
    float fres = pow(1.0 - clamp(facing, 0.0, 1.0), 2.2);
    float scan = 0.84 + 0.16 * sin(vLocal.y * 110.0 - uTime * 4.0);
    float flick = mix(
      1.0,
      0.94 + 0.04 * sin(uTime * 17.0) + 0.02 * sin(uTime * 7.0),
      uFlicker
    );
    vec3 col = uColor * (0.20 + 1.5 * fres) * scan * flick;
    float alpha = (0.07 + 0.50 * fres) * uOpacity;
    gl_FragColor = vec4(col, alpha);
  }
`;

const GARMENT_FRAG = `
  uniform vec3 uColor;
  uniform float uTime;
  uniform float uFlicker;
  uniform float uOpacity;
  uniform float uTint;
  varying vec3 vLocal;
  varying vec3 vWorld;
  varying vec3 vNormalW;
  void main() {
    vec3 viewDir = normalize(cameraPosition - vWorld);
    float facing = abs(dot(normalize(vNormalW), viewDir));
    float fres = pow(1.0 - clamp(facing, 0.0, 1.0), 2.0);
    float scan = 0.975 + 0.025 * sin(vLocal.y * 150.0 - uTime * 3.5);
    float flick = mix(1.0, 0.98 + 0.02 * sin(uTime * 13.0), uFlicker);
    vec3 tinted = mix(uColor, vec3(0.55, 0.95, 0.92), uTint);
    vec3 col = tinted * (0.72 + 0.35 * fres) * scan * flick;
    gl_FragColor = vec4(col, uOpacity);
  }
`;

const BASE_VERT = `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const BASE_FRAG = `
  varying vec2 vUv;
  uniform float uTime;
  void main() {
    float d = length(vUv - vec2(0.5)) * 2.0;
    float glow = smoothstep(1.0, 0.15, d) * 0.32;
    float ring = smoothstep(0.55, 0.66, d) * (1.0 - smoothstep(0.74, 0.88, d));
    float pulse = 0.8 + 0.2 * sin(uTime * 2.0);
    vec3 col = vec3(0.18, 0.95, 0.90) * (glow + ring * 1.5) * pulse;
    gl_FragColor = vec4(col, (glow + ring) * pulse);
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
let baseGroup = null;
let bodyGroup = null;
let bodyGeometries = [];
let bodySolidMaterial = null;
let bodyGlowMaterial = null;
let sharedTime = null;
let sharedFlicker = null;

let currentSlots = [];
let lookId = null;
let garmentMeshes = [];
let garmentMaterials = [];
const colorCache = new Map();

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
    /* Private windows can disable storage; the default still works. */
  }
}

/* ---------- geometry helpers ---------- */

function smoothProfile(points, samples = 36) {
  const curve = new THREE.CatmullRomCurve3(
    points.map(
      ([radius, y]) =>
        new THREE.Vector3(Math.max(0.002, radius), y, 0),
    ),
  );
  const out = [];
  for (let i = 0; i <= samples; i += 1) {
    const p = curve.getPoint(i / samples);
    out.push(new THREE.Vector2(Math.max(0.002, p.x), p.y));
  }
  return out;
}

function lathe(points, segments = 48, phiStart = 0, phiLength = Math.PI * 2) {
  const geometry = new THREE.LatheGeometry(
    smoothProfile(points),
    segments,
    phiStart,
    phiLength,
  );
  geometry.computeVertexNormals();
  return geometry;
}

function legProfile(spec, bottomY, inflation) {
  if (bottomY <= SKELETON.kneeY + 0.02) {
    return [
      [spec.ankleR * inflation, bottomY],
      [spec.ankleR * inflation * 1.5, SKELETON.ankleY + 0.08],
      [spec.kneeR * inflation * 1.12, SKELETON.kneeY - 0.12],
      [spec.kneeR * inflation, SKELETON.kneeY],
      [spec.legTopR * inflation * 0.9, SKELETON.hipY - 0.22],
      [spec.legTopR * inflation, SKELETON.hipY - 0.01],
      [spec.legTopR * inflation * 0.94, SKELETON.hipY + 0.08],
    ];
  }
  return [
    [spec.legTopR * inflation * 1.12, bottomY],
    [spec.legTopR * inflation * 1.05, bottomY + 0.06],
    [spec.legTopR * inflation, SKELETON.hipY - 0.01],
    [spec.legTopR * inflation * 0.94, SKELETON.hipY + 0.08],
  ];
}

/* ---------- body ---------- */

function buildBodyParts(spec) {
  const parts = [];
  const push = (geometry) => {
    geometry.computeVertexNormals();
    parts.push(geometry);
  };

  const torso = lathe(
    [
      [spec.hipR * 0.9, SKELETON.hipY - 0.08],
      [spec.hipR, SKELETON.hipY + 0.04],
      [spec.waistR, SKELETON.waistY],
      [spec.chestR, SKELETON.chestY],
      [spec.shoulderR, SKELETON.shoulderY - 0.04],
      [spec.shoulderR * 0.93, SKELETON.shoulderY],
      [spec.neckR * 1.8, SKELETON.shoulderY + 0.03],
    ],
    56,
  );
  torso.scale(1, 1, spec.depth);
  push(torso);

  const neck = lathe(
    [
      [spec.neckR * 1.15, SKELETON.shoulderY - 0.02],
      [spec.neckR, SKELETON.neckY],
      [spec.neckR * 0.95, SKELETON.headCenterY - spec.headR * 0.45],
    ],
    24,
  );
  push(neck);

  const head = new THREE.SphereGeometry(spec.headR, 32, 24);
  head.scale(spec.headScale[0], spec.headScale[1], spec.headScale[2]);
  head.translate(0, SKELETON.headCenterY, 0);
  push(head);

  for (const side of [-1, 1]) {
    const leg = lathe(legProfile(spec, SKELETON.ankleY, 1), 36);
    leg.scale(1, 1, 0.94);
    leg.translate(side * spec.legOffset, 0, 0);
    push(leg);

    const foot = new THREE.CapsuleGeometry(
      spec.footW * 0.5,
      Math.max(0.01, spec.footL - spec.footW),
      6,
      12,
    );
    foot.rotateX(Math.PI / 2);
    foot.scale(1, 0.62, 1);
    foot.translate(
      side * spec.legOffset,
      SKELETON.baseTop + spec.footW * 0.55,
      0.055,
    );
    push(foot);

    const sole = new THREE.BoxGeometry(spec.footW * 0.95, 0.035, spec.footL * 0.92);
    sole.translate(side * spec.legOffset, SKELETON.baseTop + 0.0175, 0.055);
    push(sole);

    const arm = lathe(
      [
        [spec.wristR, -spec.armLen],
        [spec.wristR * 1.2, -spec.armLen + 0.06],
        [spec.armTopR * 0.92, -spec.armLen * 0.55],
        [spec.armTopR, -0.03],
        [spec.armTopR * 0.96, 0],
      ],
      28,
    );
    arm.rotateZ(side * spec.armOut);
    arm.translate(side * spec.shoulderX, SKELETON.shoulderY, 0);
    push(arm);

    const hand = new THREE.SphereGeometry(spec.wristR * 1.35, 16, 12);
    hand.scale(0.9, 1.35, 0.85);
    hand.translate(
      side * spec.shoulderX + side * Math.sin(spec.armOut) * spec.armLen,
      SKELETON.shoulderY - Math.cos(spec.armOut) * spec.armLen,
      0,
    );
    push(hand);

    const shoulder = new THREE.SphereGeometry(spec.shoulderCapR, 20, 14);
    shoulder.scale(1.1, 0.9, 1);
    shoulder.translate(side * spec.shoulderX, SKELETON.shoulderY - 0.03, 0);
    push(shoulder);
  }
  return parts;
}

function rebuildBody() {
  if (!mannequin) return;
  if (bodyGroup) {
    mannequin.remove(bodyGroup);
    for (const geometry of bodyGeometries) geometry.dispose();
  }
  bodyGroup = new THREE.Group();
  bodyGeometries = [];
  const parts = buildBodyParts(BODY_SPECS[bodyChoice]);
  let merged = null;
  if (mergeGeometries) {
    try {
      merged = mergeGeometries(parts, false);
    } catch (error) {
      console.warn("[hologram] body merge failed; drawing parts", error);
    }
  }
  if (merged) {
    for (const geometry of parts) geometry.dispose();
    bodyGeometries.push(merged);
    addBodyMesh(merged);
  } else {
    for (const geometry of parts) {
      bodyGeometries.push(geometry);
      addBodyMesh(geometry);
    }
  }
  mannequin.add(bodyGroup);
}

function addBodyMesh(geometry) {
  const solid = new THREE.Mesh(geometry, bodySolidMaterial);
  solid.renderOrder = 0;
  const glow = new THREE.Mesh(geometry, bodyGlowMaterial);
  glow.renderOrder = 1;
  bodyGroup.add(solid, glow);
}

/* ---------- parametric garments ---------- */

function torsoShell(spec, inflation, bottomY, openFront) {
  const points =
    bottomY < SKELETON.hipY - 0.02
      ? [
          [spec.hipR * inflation * 0.95, bottomY],
          [spec.hipR * inflation, SKELETON.hipY + 0.03],
          [spec.waistR * inflation, SKELETON.waistY],
          [spec.chestR * inflation, SKELETON.chestY],
          [spec.shoulderR * inflation, SKELETON.shoulderY - 0.05],
          [spec.shoulderR * inflation * 0.94, SKELETON.shoulderY],
          [spec.neckR * 1.9, SKELETON.shoulderY + 0.02],
        ]
      : [
          [spec.waistR * inflation * 1.02, bottomY],
          [spec.waistR * inflation, SKELETON.waistY],
          [spec.chestR * inflation, SKELETON.chestY],
          [spec.shoulderR * inflation, SKELETON.shoulderY - 0.05],
          [spec.shoulderR * inflation * 0.94, SKELETON.shoulderY],
          [spec.neckR * 1.9, SKELETON.shoulderY + 0.02],
        ];
  const geometry = lathe(
    points,
    52,
    openFront ? 0.25 : 0,
    openFront ? Math.PI * 2 - 0.5 : Math.PI * 2,
  );
  geometry.scale(1, 1, spec.depth);
  return geometry;
}

function coatShell(spec, openFront = true) {
  const geometry = lathe(
    [
      [spec.hipR * 1.28, SKELETON.kneeY + 0.02],
      [spec.hipR * 1.18, SKELETON.hipY],
      [spec.waistR * 1.12, SKELETON.waistY],
      [spec.chestR * 1.08, SKELETON.chestY],
      [spec.shoulderR * 1.05, SKELETON.shoulderY - 0.05],
      [spec.shoulderR * 1.05 * 0.94, SKELETON.shoulderY],
      [spec.neckR * 1.9, SKELETON.shoulderY + 0.02],
    ],
    56,
    openFront ? 0.25 : 0,
    openFront ? Math.PI * 2 - 0.5 : Math.PI * 2,
  );
  geometry.scale(1, 1, spec.depth);
  return geometry;
}

function sleeve(spec, side, length, inflation = 1.12) {
  const geometry = lathe(
    [
      [spec.wristR * inflation, -length],
      [spec.wristR * inflation * 1.18, -length + 0.05],
      [spec.armTopR * inflation * 1.02, -length * 0.55],
      [spec.armTopR * inflation, -0.02],
      [spec.armTopR * inflation * 0.97, 0],
    ],
    24,
  );
  geometry.rotateZ(side * spec.armOut);
  geometry.translate(side * spec.shoulderX, SKELETON.shoulderY, 0);
  return geometry;
}

function cuff(spec, side, length, inflation = 1.12) {
  const radius = spec.wristR * inflation * 1.1;
  const geometry = new THREE.CylinderGeometry(radius, radius, 0.045, 18, 1, true);
  geometry.translate(0, -length, 0);
  geometry.rotateZ(side * spec.armOut);
  geometry.translate(side * spec.shoulderX, SKELETON.shoulderY, 0);
  return geometry;
}

function collar(spec) {
  const geometry = new THREE.TorusGeometry(
    spec.neckR * 1.55,
    spec.neckR * 0.28,
    8,
    24,
  );
  geometry.rotateX(Math.PI / 2);
  geometry.translate(0, SKELETON.shoulderY + 0.01, 0);
  return geometry;
}

function lapels(spec) {
  const parts = [];
  for (const side of [-1, 1]) {
    const geometry = new THREE.BoxGeometry(0.06, 0.3, 0.025);
    geometry.rotateZ(side * 0.22);
    geometry.translate(
      side * spec.chestR * 0.55,
      SKELETON.chestY + 0.05,
      spec.depth * spec.chestR * 0.92,
    );
    parts.push(geometry);
  }
  return parts;
}

function legGarment(spec, side, inflation, bottomY) {
  const geometry = lathe(legProfile(spec, bottomY, inflation), 28);
  geometry.scale(1, 1, 0.94);
  geometry.translate(side * spec.legOffset, 0, 0);
  return geometry;
}

function hipShell(spec, inflation, topY = SKELETON.waistY + 0.02) {
  const geometry = lathe(
    [
      [spec.hipR * inflation * 0.95, SKELETON.hipY - 0.04],
      [spec.hipR * inflation, SKELETON.hipY + 0.04],
      [spec.waistR * inflation, topY],
    ],
    32,
  );
  geometry.scale(1, 1, spec.depth);
  return geometry;
}

function skirtShell(spec, inflation, topY, bottomY) {
  const geometry = lathe(
    [
      [spec.hipR * 1.55 * inflation, bottomY],
      [spec.hipR * 1.25 * inflation, SKELETON.hipY],
      [spec.waistR * 1.1 * inflation, topY],
    ],
    48,
  );
  geometry.scale(1, 1, spec.depth * 1.05);
  return geometry;
}

function shoeParts(spec, side) {
  const parts = [];
  const foot = new THREE.CapsuleGeometry(
    spec.footW * 0.55,
    Math.max(0.01, spec.footL * 0.8 - spec.footW * 1.1),
    6,
    12,
  );
  foot.rotateX(Math.PI / 2);
  foot.scale(1, 0.9, 1);
  foot.translate(
    side * spec.legOffset,
    SKELETON.baseTop + spec.footW * 0.62,
    0.065,
  );
  parts.push(foot);
  const sole = new THREE.BoxGeometry(spec.footW * 1.05, 0.04, spec.footL * 0.95);
  sole.translate(side * spec.legOffset, SKELETON.baseTop + 0.02, 0.06);
  parts.push(sole);
  return parts;
}

function hatParts(spec) {
  const parts = [];
  const brimY = SKELETON.headCenterY + spec.headR * spec.headScale[1] * 0.55;
  const brim = new THREE.CylinderGeometry(
    spec.headR * 1.55,
    spec.headR * 1.55,
    0.02,
    32,
  );
  brim.translate(0, brimY, 0);
  parts.push(brim);
  const crownH = spec.headR * 0.85;
  const crown = new THREE.CylinderGeometry(
    spec.headR * 0.88,
    spec.headR * 1.02,
    crownH,
    28,
  );
  crown.translate(0, brimY + crownH / 2, 0);
  parts.push(crown);
  return parts;
}

function glassesParts(spec) {
  const parts = [];
  const radius = spec.headR * 0.26;
  const y = SKELETON.headCenterY + spec.headR * 0.08;
  const z = spec.headR * spec.headScale[2] * 0.92;
  for (const side of [-1, 1]) {
    const lens = new THREE.TorusGeometry(radius, 0.009, 8, 20);
    lens.translate(side * spec.headR * 0.38, y, z);
    parts.push(lens);
  }
  const bridge = new THREE.CylinderGeometry(0.008, 0.008, spec.headR * 0.34, 8);
  bridge.rotateZ(Math.PI / 2);
  bridge.translate(0, y, z);
  parts.push(bridge);
  for (const side of [-1, 1]) {
    const temple = new THREE.CylinderGeometry(0.007, 0.007, spec.headR * 0.55, 8);
    temple.rotateX(Math.PI / 2);
    temple.translate(side * spec.headR * 0.62, y, z - spec.headR * 0.25);
    parts.push(temple);
  }
  return parts;
}

function buildTemplate(template, spec) {
  const parts = [];
  const addSleeves = (ratio, inflation = 1.12, withCuff = false) => {
    for (const side of [-1, 1]) {
      parts.push(sleeve(spec, side, spec.armLen * ratio, inflation));
      if (withCuff) parts.push(cuff(spec, side, spec.armLen * ratio, inflation));
    }
  };
  switch (template) {
    case "tshirt":
      parts.push(torsoShell(spec, 1.06, SKELETON.hipY - 0.02, false));
      addSleeves(0.3);
      parts.push(collar(spec));
      break;
    case "shirt":
      parts.push(torsoShell(spec, 1.06, SKELETON.hipY - 0.02, false));
      addSleeves(0.98);
      parts.push(collar(spec));
      break;
    case "sweater":
      parts.push(torsoShell(spec, 1.07, SKELETON.hipY - 0.02, false));
      addSleeves(0.98, 1.13, true);
      parts.push(collar(spec));
      break;
    case "cardigan":
      parts.push(torsoShell(spec, 1.07, SKELETON.waistY - 0.04, true));
      addSleeves(0.98, 1.13);
      break;
    case "jacket":
      parts.push(torsoShell(spec, 1.09, SKELETON.waistY - 0.05, true));
      addSleeves(0.98, 1.14);
      parts.push(...lapels(spec));
      break;
    case "coat":
      parts.push(coatShell(spec, true));
      addSleeves(0.98, 1.14);
      parts.push(...lapels(spec));
      break;
    case "vest":
      parts.push(torsoShell(spec, 1.07, SKELETON.hipY - 0.02, false));
      parts.push(collar(spec));
      break;
    case "tank":
      parts.push(torsoShell(spec, 1.06, SKELETON.hipY - 0.02, false));
      break;
    case "dress":
      parts.push(torsoShell(spec, 1.06, SKELETON.hipY - 0.02, false));
      parts.push(skirtShell(spec, 1.06, SKELETON.waistY, SKELETON.kneeY));
      break;
    case "jumpsuit":
      parts.push(torsoShell(spec, 1.06, SKELETON.hipY - 0.02, false));
      addSleeves(0.98, 1.12);
      for (const side of [-1, 1]) {
        parts.push(legGarment(spec, side, 1.08, SKELETON.ankleY));
      }
      break;
    case "pants":
      parts.push(hipShell(spec, 1.07));
      for (const side of [-1, 1]) {
        parts.push(legGarment(spec, side, 1.08, SKELETON.ankleY));
      }
      break;
    case "shorts":
      parts.push(hipShell(spec, 1.07));
      for (const side of [-1, 1]) {
        parts.push(legGarment(spec, side, 1.1, SKELETON.hipY - 0.3));
      }
      break;
    case "skirt":
      parts.push(skirtShell(spec, 1.08, SKELETON.waistY, SKELETON.kneeY));
      break;
    case "leggings":
      parts.push(hipShell(spec, 1.03));
      for (const side of [-1, 1]) {
        parts.push(legGarment(spec, side, 1.03, SKELETON.ankleY));
      }
      break;
    case "shoe":
      for (const side of [-1, 1]) parts.push(...shoeParts(spec, side));
      break;
    case "hat":
      parts.push(...hatParts(spec));
      break;
    case "glasses":
      parts.push(...glassesParts(spec));
      break;
    default:
      return [];
  }
  for (const geometry of parts) geometry.computeVertexNormals();
  return parts;
}

/* ---------- colour ---------- */

function makeGarmentMaterial(color) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uColor: { value: new THREE.Color(color) },
      uTime: sharedTime,
      uFlicker: sharedFlicker,
      uOpacity: { value: 0.94 },
      uTint: { value: 0.12 },
    },
    vertexShader: BODY_VERT,
    fragmentShader: GARMENT_FRAG,
    transparent: true,
    depthWrite: true,
    side: THREE.DoubleSide,
    polygonOffset: true,
    polygonOffsetFactor: -1,
    polygonOffsetUnits: -1,
  });
}

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("Product image failed to load"));
    image.src = url;
  });
}

const COLOR_CROPS = {
  head: [0.08, 0, 0.92, 0.55],
  face: [0.05, 0.1, 0.95, 0.58],
  torso: [0.08, 0.12, 0.92, 0.8],
  outer: [0.05, 0.1, 0.95, 0.82],
  full: [0.05, 0.03, 0.95, 0.99],
  legs: [0.1, 0.35, 0.9, 0.99],
  feet: [0.05, 0.6, 0.95, 1],
};

function dominantColor(image, slot) {
  const size = 64;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  const crop = COLOR_CROPS[slot] || null;
  if (crop) {
    const sourceWidth = image.naturalWidth;
    const sourceHeight = image.naturalHeight;
    ctx.drawImage(
      image,
      Math.floor(sourceWidth * crop[0]),
      Math.floor(sourceHeight * crop[1]),
      Math.max(1, Math.floor(sourceWidth * (crop[2] - crop[0]))),
      Math.max(1, Math.floor(sourceHeight * (crop[3] - crop[1]))),
      0,
      0,
      size,
      size,
    );
  } else {
    ctx.drawImage(image, 0, 0, size, size);
  }
  const data = ctx.getImageData(0, 0, size, size).data;

  const borderColours = [];
  for (let i = 0; i < size; i += 8) {
    for (const [x, y] of [
      [i, 0],
      [i, size - 1],
      [0, i],
      [size - 1, i],
    ]) {
      const o = (y * size + x) * 4;
      if (data[o + 3] >= 128) {
        borderColours.push([data[o], data[o + 1], data[o + 2]]);
      }
    }
  }

  const nearBackground = (i) => {
    const o = i * 4;
    if (data[o + 3] < 128) return true;
    const r = data[o];
    const g = data[o + 1];
    const b = data[o + 2];
    const max = Math.max(r, g, b);
    if (max >= 225 && max - Math.min(r, g, b) <= 28) return true;
    // A dark/uniform studio backdrop is not white; sample the border too.
    for (const [br, bg, bb] of borderColours) {
      const dr = r - br;
      const dg = g - bg;
      const db = b - bb;
      if (dr * dr + dg * dg + db * db <= 40 * 40) return true;
    }
    return false;
  };

  // Flood-fill only the background connected to the image border. A white
  // product enclosed by its outline is foreground, unlike a global white key.
  const seen = new Uint8Array(size * size);
  const stack = [];
  const push = (x, y) => {
    const i = y * size + x;
    if (!seen[i] && nearBackground(i)) {
      seen[i] = 1;
      stack.push(i);
    }
  };
  for (let x = 0; x < size; x += 1) {
    push(x, 0);
    push(x, size - 1);
  }
  for (let y = 0; y < size; y += 1) {
    push(0, y);
    push(size - 1, y);
  }
  while (stack.length) {
    const i = stack.pop();
    const x = i % size;
    const y = (i / size) | 0;
    if (x > 0) push(x - 1, y);
    if (x + 1 < size) push(x + 1, y);
    if (y > 0) push(x, y - 1);
    if (y + 1 < size) push(x, y + 1);
  }

  let pixels = [];
  for (let y = 0; y < size; y += 1) {
    for (let x = 0; x < size; x += 1) {
      const i = y * size + x;
      if (seen[i]) continue;
      const o = i * 4;
      if (data[o + 3] < 128) continue;
      pixels.push([data[o], data[o + 1], data[o + 2]]);
    }
  }
  if (pixels.length < 12) {
    // A white product can merge into the white border; inspect the centre,
    // including near-white pixels, rather than losing the item entirely.
    pixels = [];
    for (let y = 16; y < 48; y += 1) {
      for (let x = 16; x < 48; x += 1) {
        const o = (y * size + x) * 4;
        if (data[o + 3] >= 128) {
          pixels.push([data[o], data[o + 1], data[o + 2]]);
        }
      }
    }
  }
  if (pixels.length < 8) {
    for (let i = 0; i < data.length; i += 4) {
      if (data[i + 3] >= 128) {
        pixels.push([data[i], data[i + 1], data[i + 2]]);
      }
    }
  }
  if (pixels.length < 8) return null;

  // k-means, k=3; the largest cluster is the garment's dominant colour.
  const k = 3;
  const centers = [];
  for (let c = 0; c < k; c += 1) {
    const pick = pixels[Math.floor((c * pixels.length) / k)];
    centers.push([pick[0], pick[1], pick[2]]);
  }
  const counts = new Array(k).fill(0);
  const sums = Array.from({ length: k }, () => [0, 0, 0]);
  for (let round = 0; round < 8; round += 1) {
    counts.fill(0);
    for (const s of sums) {
      s[0] = 0;
      s[1] = 0;
      s[2] = 0;
    }
    for (const [r, g, b] of pixels) {
      let best = 0;
      let bestDistance = Infinity;
      for (let c = 0; c < k; c += 1) {
        const dr = r - centers[c][0];
        const dg = g - centers[c][1];
        const db = b - centers[c][2];
        const distance = dr * dr + dg * dg + db * db;
        if (distance < bestDistance) {
          bestDistance = distance;
          best = c;
        }
      }
      counts[best] += 1;
      sums[best][0] += r;
      sums[best][1] += g;
      sums[best][2] += b;
    }
    for (let c = 0; c < k; c += 1) {
      if (counts[c]) {
        centers[c] = [
          sums[c][0] / counts[c],
          sums[c][1] / counts[c],
          sums[c][2] / counts[c],
        ];
      }
    }
  }
  let best = 0;
  for (let c = 1; c < k; c += 1) {
    if (counts[c] > counts[best]) best = c;
  }
  const [r, g, b] = centers[best].map((v) =>
    Math.max(0, Math.min(255, Math.round(v))),
  );
  return (r << 16) | (g << 8) | b;
}

async function loadDominantColor(piece, entry) {
  const productId = piece.productId;
  const active = () =>
    currentSlots.some(
      (s) => s.productId === productId && s.slot === piece.slot,
    );
  let blobUrl = null;
  try {
    const token = await window.__auth?.token?.();
    if (!token || !lookId) throw new Error("No look");
    const response = await fetch(
      `/api/looks/${encodeURIComponent(lookId)}/garment/${encodeURIComponent(productId)}`,
      { headers: { Authorization: `Bearer ${token}` } },
    );
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const blob = await response.blob();
    blobUrl = URL.createObjectURL(blob);
    const image = await loadImage(blobUrl);
    const color = dominantColor(image, piece.slot);
    entry.hex = color;
    entry.loading = false;
    entry.failed = color == null;
    if (active()) {
      rebuildGarments();
      renderOnce();
    }
  } catch {
    entry.failed = true;
    entry.loading = false;
    if (active()) {
      rebuildGarments();
      renderOnce();
    }
  } finally {
    if (blobUrl) URL.revokeObjectURL(blobUrl);
  }
}

function resolvedColor(piece) {
  const labelColor = colorFromLabel(piece.label);
  // Shoes are often tiny or occluded in a full-body product photo; the
  // detection label is more reliable than an image cluster for that slot.
  if (piece.slot === "feet" && labelColor != null) return labelColor;
  const key = `${piece.productId}:${piece.slot || ""}`;
  let entry = colorCache.get(key);
  if (!entry) {
    entry = { hex: null, loading: true, failed: false };
    colorCache.set(key, entry);
    loadDominantColor(piece, entry);
  }
  if (entry.hex != null) return entry.hex;
  if (entry.failed) {
    // The detection label is only a fallback. In a multi-item reference photo
    // the detector can label every item with the look's dominant colour.
    return labelColor == null ? NEUTRAL : labelColor;
  }
  return NEUTRAL;
}

/* ---------- scene and garments ---------- */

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
  const spec = BODY_SPECS[bodyChoice];
  for (const piece of currentSlots) {
    const template = templateForCategory(piece.category);
    if (!template) continue;
    const color = resolvedColor(piece);
    const geometries = buildTemplate(template, spec);
    if (!geometries.length) continue;
    const material = makeGarmentMaterial(color);
    for (const geometry of geometries) {
      const mesh = new THREE.Mesh(geometry, material);
      mesh.renderOrder = 2;
      mannequin.add(mesh);
      garmentMeshes.push(mesh);
    }
    garmentMaterials.push(material);
  }
}

function buildBase() {
  const group = new THREE.Group();
  const plinth = new THREE.Mesh(
    new THREE.BoxGeometry(1.15, 0.1, 1.15),
    new THREE.MeshStandardMaterial({
      color: 0x20262a,
      roughness: 0.78,
      metalness: 0.12,
    }),
  );
  plinth.position.y = 0.05;
  group.add(plinth);

  const glow = new THREE.Mesh(
    new THREE.CircleGeometry(0.52, 64),
    new THREE.ShaderMaterial({
      uniforms: { uTime: sharedTime },
      vertexShader: BASE_VERT,
      fragmentShader: BASE_FRAG,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    }),
  );
  glow.rotation.x = -Math.PI / 2;
  glow.position.y = 0.102;
  glow.renderOrder = 0;
  group.add(glow);

  const ring = new THREE.Mesh(
    new THREE.RingGeometry(0.43, 0.47, 64),
    new THREE.MeshBasicMaterial({
      color: 0x58f5e8,
      transparent: true,
      opacity: 0.65,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      side: THREE.DoubleSide,
    }),
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = 0.104;
  ring.renderOrder = 1;
  group.add(ring);
  return group;
}

function frameCamera() {
  if (!renderer || !camera || !mountElement) return;
  const width = mountElement.clientWidth || stageElement?.clientWidth || 1;
  const height = mountElement.clientHeight || stageElement?.clientHeight || 1;
  camera.aspect = width / Math.max(1, height);
  const halfHeight = SKELETON.headTopY / 2;
  const centerY = halfHeight;
  const halfWidth = 0.66; // square base half-width plus a little air
  const verticalFov = THREE.MathUtils.degToRad(camera.fov);
  const padding = 1.16; // about 8% clear on each side of the figure and base
  const distanceV = (halfHeight * padding) / Math.tan(verticalFov / 2);
  const distanceH =
    (halfWidth * padding) / (Math.tan(verticalFov / 2) * camera.aspect);
  const distance = Math.max(distanceV, distanceH);
  camera.position.set(0, centerY, distance);
  camera.lookAt(0, centerY, 0);
  camera.updateProjectionMatrix();
}

function resize() {
  if (!renderer || !camera || !mountElement) return;
  const width = mountElement.clientWidth || stageElement?.clientWidth || 1;
  const height = mountElement.clientHeight || stageElement?.clientHeight || 1;
  renderer.setSize(width, height, false);
  frameCamera();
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
    console.warn("[hologram] WebGL unavailable; using the static preview", error);
    showFallback();
    return false;
  }

  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(0x000000, 0);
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
  scene.add(new THREE.HemisphereLight(0xf5f7ff, 0x2b2f33, 1.0));
  const key = new THREE.DirectionalLight(0xffffff, 1.8);
  key.position.set(3, 6, 4);
  scene.add(key);
  const fill = new THREE.DirectionalLight(0xdfe8ff, 0.7);
  fill.position.set(-4, 3, 2);
  scene.add(fill);

  sharedTime = { value: 0 };
  sharedFlicker = { value: prefersReduced() ? 0 : 1 };
  bodySolidMaterial = new THREE.MeshBasicMaterial({
    color: 0x0b3a3e,
    transparent: true,
    opacity: 0.14,
    depthWrite: false,
    side: THREE.DoubleSide,
  });
  bodyGlowMaterial = new THREE.ShaderMaterial({
    uniforms: {
      uColor: { value: new THREE.Color(BODY_COLOR) },
      uTime: sharedTime,
      uFlicker: sharedFlicker,
      uOpacity: { value: 0.9 },
    },
    vertexShader: BODY_VERT,
    fragmentShader: BODY_FRAG,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    side: THREE.DoubleSide,
  });

  mannequin = new THREE.Group();
  scene.add(mannequin);
  baseGroup = buildBase();
  scene.add(baseGroup);
  rebuildBody();
  rebuildGarments();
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
  if (bodySolidMaterial) bodySolidMaterial.dispose();
  bodySolidMaterial = null;
  if (bodyGlowMaterial) bodyGlowMaterial.dispose();
  bodyGlowMaterial = null;
  if (renderer) {
    renderer.dispose();
    renderer.domElement.remove();
  }
  renderer = null;
  scene = null;
  camera = null;
  mannequin = null;
}

/* ---------- fallback and lifecycle ---------- */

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
  frameCamera();
  renderOnce();
  updateLoop();
}

function destroy() {
  disposeScene();
  currentSlots = [];
  lookId = null;
  sceneRequested = false;
  colorCache.clear();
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
  sharedTime.value += dt;
  sharedFlicker.value = prefersReduced() ? 0 : 1;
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
