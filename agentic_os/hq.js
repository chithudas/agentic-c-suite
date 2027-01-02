// 3D HQ: the team as an office of rooms. Read-only view over ui.html's live state (org, tasks, pay, state, color, openAgent).
// Walks to the meeting room are real hand-offs; strolls by agents with nothing to do are ambience only.
(() => {
const STATUS = { working: "#4ade80", waiting: "#38bdf8", approval: "#fbbf24", done: "#a78bfa", failed: "#f87171", stopped: "#64748b", queued: "#475569", idle: "#475569" };
const view = $("hqView"), stage = $("hqStage");
let THREE, merge, RoundedBox, composer, sun, tex, renderer, scene, camera, controls, globe, floor, links, desks = new Map(), zones = new Map(), sig = "", selected = null, fly = null, raf = 0, last = 0, seen = new Set(), rooms = [], spineX = 0, span = 60, center, stroll = 0, prev = 0, card = "", listed = "";

const cut = (s, n) => s.length > n ? s.slice(0, n - 1) + "…" : s;

function panel(g, w, h, fill, stroke) {
  g.fillStyle = fill; g.strokeStyle = stroke; g.lineWidth = 4;
  g.beginPath(); g.roundRect(2, 2, w - 4, h - 4, 18); g.fill(); g.stroke();
}
// text is drawn on a canvas, so agent names can't inject markup
function canvasTex(w, h, draw) {
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
  t.redraw = (...a) => { const g = c.getContext("2d"); g.clearRect(0, 0, w, h); draw(g, w, h, ...a); t.needsUpdate = true; };
  return t;
}
function label(text, color, scale) {
  const t = canvasTex(512, 96, (g, w, h) => {
    panel(g, w, h, "rgba(1,8,40,.9)", color);
    g.fillStyle = "#fff"; g.font = "600 40px system-ui"; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(cut(text, 22), w / 2, h / 2);
  });
  t.redraw();
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, transparent: true, depthWrite: false, depthTest: false }));
  s.scale.set(scale, scale * 96 / 512, 1);
  return s;
}
const mat = (color, extra) => new THREE.MeshStandardMaterial({ color, roughness: .6, metalness: .05, envMapIntensity: .45, ...extra });
const metal = color => mat(color, { roughness: .28, metalness: .85, envMapIntensity: .9 });
// colors brighter than white are what the bloom pass picks up
const glow = (color, k = 2.2) => new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(k) });
function mesh(geo, material, x, y, z, parent) {
  const m = new THREE.Mesh(geo, material); m.position.set(x, y, z); m.castShadow = m.receiveShadow = true; parent.add(m); return m;
}
const box = (w, h, d, material, x, y, z, parent, r = .04) => mesh(new RoundedBox(w, h, d, 3, Math.min(r, w / 2.1, h / 2.1, d / 2.1)), typeof material === "string" ? mat(material) : material, x, y, z, parent);
const cyl = (rt, rb, h, material, x, y, z, parent) => mesh(new THREE.CylinderGeometry(rt, rb, h, 20), material, x, y, z, parent);
const ball = (r, material, x, y, z, parent) => mesh(new THREE.SphereGeometry(r, 24, 18), material, x, y, z, parent);

// textures made in code: no image files to ship
function noiseTex(size, draw, repeat = 1) {
  const c = document.createElement("canvas"); c.width = c.height = size; draw(c.getContext("2d"), size);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(repeat, repeat); t.anisotropy = 8; return t;
}
const speckle = (base, n) => (g, s) => { g.fillStyle = base; g.fillRect(0, 0, s, s); for (let i = 0; i < n; i++) { g.fillStyle = `rgba(${Math.random() < .5 ? "0,0,0" : "255,255,255"},${Math.random() * .09})`; g.fillRect(Math.random() * s, Math.random() * s, 2, 2); } };
const grain = (g, s) => { g.fillStyle = "#9a6134"; g.fillRect(0, 0, s, s); for (let i = 0; i < 170; i++) { g.strokeStyle = `rgba(${Math.random() < .6 ? "60,30,10" : "220,165,110"},${.08 + Math.random() * .22})`; g.lineWidth = .5 + Math.random() * 2.5; const y = Math.random() * s; g.beginPath(); g.moveTo(0, y); g.bezierCurveTo(s * .3, y + Math.random() * 14 - 7, s * .6, y + Math.random() * 14 - 7, s, y); g.stroke(); } };
// a soft dark patch under furniture, which grounds it better than the sun shadow alone
const shade = (g, s) => { const r = g.createRadialGradient(s / 2, s / 2, 0, s / 2, s / 2, s / 2); r.addColorStop(0, "rgba(0,0,0,.6)"); r.addColorStop(1, "rgba(0,0,0,0)"); g.fillStyle = r; g.fillRect(0, 0, s, s); };
function contact(w, d, x, z, parent) {
  const m = new THREE.Mesh(new THREE.PlaneGeometry(w, d), new THREE.MeshBasicMaterial({ map: tex.shade, transparent: true, depthWrite: false }));
  m.rotation.x = -Math.PI / 2; m.position.set(x, .045, z); parent.add(m);
}

function roundedShape(w, d, r) {
  const s = new THREE.Shape(), x = w / 2, z = d / 2;
  s.moveTo(-x + r, -z); s.lineTo(x - r, -z); s.quadraticCurveTo(x, -z, x, -z + r); s.lineTo(x, z - r); s.quadraticCurveTo(x, z, x - r, z);
  s.lineTo(-x + r, z); s.quadraticCurveTo(-x, z, -x, z - r); s.lineTo(-x, -z + r); s.quadraticCurveTo(-x, -z, -x + r, -z);
  return s;
}
// a department's carpet with a glowing strip around its edge
function outline(w, d, r, color, parent) {
  const shape = roundedShape(w, d, r);
  const pad = new THREE.Mesh(new THREE.ShapeGeometry(shape), mat(new THREE.Color("#262a4e").lerp(new THREE.Color(color), .12), { map: tex.carpet, roughness: 1, envMapIntensity: .1, side: THREE.DoubleSide }));
  pad.rotation.x = Math.PI / 2; pad.position.y = .025; pad.receiveShadow = true; parent.add(pad);
  const pts = shape.getSpacedPoints(160).slice(0, -1).map(p => new THREE.Vector3(p.x, .07, p.y));
  parent.add(new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts, true), 320, .045, 6, true), glow(color, 1.9)));
}

function plant(x, z, parent) {
  contact(1.6, 1.6, x, z, parent);
  cyl(.36, .26, .62, mat("#d8d3c8", { roughness: .35 }), x, .31, z, parent);
  for (let i = 0; i < 11; i++) {
    const a = i * 2.4, r = .12 + (i % 3) * .11;
    const leaf = ball(.3, mat(i % 2 ? "#2f7d4f" : "#3f9a5c", { roughness: .8 }), x + Math.cos(a) * r, .85 + i * .075, z + Math.sin(a) * r, parent);
    leaf.scale.set(.75, .38, 1); leaf.rotation.set(.5, -a, .3);
  }
}
function lamp(x, z, parent) {
  contact(1.4, 1.4, x, z, parent);
  cyl(.3, .34, .07, metal("#30333f"), x, .06, z, parent); cyl(.035, .035, 2.6, metal("#c9a56a"), x, 1.35, z, parent);
  mesh(new THREE.CylinderGeometry(.28, .46, .55, 24, 1, true), mat("#ffe3b0", { emissive: "#ffb45c", emissiveIntensity: 2.4, side: THREE.DoubleSide }), x, 2.75, z, parent).castShadow = false;
}
function shelf(w, x, z, seed, parent) {
  contact(w + 1, 1.6, x, z, parent);
  const wood = mat("#6d4426", { map: tex.wood });
  box(w, 2.2, .08, wood, x, 1.1, z - .25, parent);
  for (const sx of [-w / 2, w / 2]) box(.1, 2.2, .55, wood, x + sx, 1.1, z, parent);
  for (const y of [.08, .78, 1.48, 2.18]) box(w, .08, .55, wood, x, y, z, parent);
  const books = ["#c2553f", "#3f6fc2", "#d8a63c", "#4d9a6a", "#8a5fc0", "#d9d5cc"];
  for (const y of [.12, .82, 1.52]) for (let bx = -w / 2 + .2, i = seed; bx < w / 2 - .25; bx += .17, i += 5) {
    if (i % 7 === 0) { bx += .2; continue; }
    const h = .38 + (i % 4) * .06; box(.13, h, .34, books[i % books.length], x + bx, y + h / 2, z, parent, .015);
  }
}

function chair(parent) {
  const dark = mat("#23263a", { roughness: .75 }), chrome = metal("#9aa0b4");
  box(.95, .14, .85, dark, 0, .59, 0, parent, .07);
  const back = box(.9, 1, .13, dark, 0, 1.22, -.64, parent, .07); back.rotation.x = -.1;
  cyl(.07, .07, .45, chrome, 0, .32, 0, parent);
  for (let i = 0; i < 5; i++) { const a = i / 5 * Math.PI * 2, leg = box(.55, .06, .09, chrome, Math.cos(a) * .27, .12, Math.sin(a) * .27, parent); leg.rotation.y = -a; ball(.07, dark, Math.cos(a) * .53, .07, Math.sin(a) * .53, parent); }
}
// our agent: a little round astronaut; the department's color is on its ear pods, collar, pack and boots
function person(node, seed) {
  const root = new THREE.Group(), grp = (x, y, z, parent) => { const g = new THREE.Group(); g.position.set(x, y, z); parent.add(g); return g; };
  const suit = mat("#d5d9e6", { roughness: .38, metalness: .12, envMapIntensity: .65 }), seam = mat("#a9afc4", { roughness: .45, metalness: .2 });
  const trim = mat(color(node.department), { roughness: .35, metalness: .25 }), gold = metal("#d9a64e"), ink = mat("#171923", { roughness: .25 });
  const face = mat("#f7e7da", { roughness: .65, envMapIntensity: .25 }), blush = mat("#f29a92", { roughness: .8, envMapIntensity: .2 });
  const limb = (r, len, material, y, parent) => mesh(new THREE.CapsuleGeometry(r, len, 8, 18), material, 0, y, 0, parent);
  const ringAt = (r, t, material, y, z, parent, arc = Math.PI * 2) => mesh(new THREE.TorusGeometry(r, t, 10, 32, arc), material, 0, y, z, parent);
  const hips = grp(0, .82, 0, root);
  limb(.34, .18, suit, .33, hips).scale.z = .86;
  ringAt(.3, .045, trim, .74, 0, hips).rotation.x = Math.PI / 2;
  ringAt(.325, .03, seam, .14, 0, hips).rotation.x = Math.PI / 2;
  box(.34, .28, .09, seam, 0, .42, .29, hips, .04);
  ball(.04, mat("#d8433b", { roughness: .3 }), -.08, .39, .345, hips); ball(.025, glow("#4ade80", 1.6), .08, .47, .345, hips);
  box(.56, .6, .24, suit, 0, .44, -.38, hips, .09);
  box(.4, .1, .04, trim, 0, .66, -.5, hips, .02);
  box(.09, .19, .04, glow("#3b82f6", 1.5), -.13, .45, -.5, hips, .015);
  for (const [x, y, c] of [[.04, .46, "#4ade80"], [.16, .3, "#22d3ee"], [.07, .3, "#fbbf24"], [-.13, .24, "#4ade80"]]) ball(.032, glow(c, 1.6), x, y, -.505, hips);
  const head = grp(0, 1.14, 0, hips);
  ball(.44, suit, 0, 0, 0, head);
  ball(.3, face, 0, -.03, .24, head).scale.set(1, .82, .72);
  ringAt(.3, .055, seam, -.03, .36, head).scale.y = .82;
  for (const x of [-.095, .095]) ball(.032, ink, x, 0, .452, head);
  for (const x of [-.18, .18]) ball(.045, blush, x, -.08, .42, head).scale.set(1, .65, .4);
  ringAt(.045, .012, ink, -.07, .458, head, Math.PI).rotation.z = Math.PI;
  for (const side of [-1, 1]) {
    cyl(.15, .15, .1, trim, side * .44, 0, 0, head).rotation.z = Math.PI / 2;
    cyl(.085, .085, .06, gold, side * .51, 0, 0, head).rotation.z = Math.PI / 2;
  }
  const arms = [-1, 1].map(side => {
    const shoulder = grp(side * .4, .6, 0, hips); ball(.14, suit, 0, 0, 0, shoulder); limb(.125, .1, suit, -.13, shoulder);
    const elbow = grp(0, -.26, 0, shoulder); limb(.115, .1, suit, -.11, elbow);
    ringAt(.115, .025, seam, -.17, 0, elbow).rotation.x = Math.PI / 2; ball(.13, suit, 0, -.27, 0, elbow);
    return { shoulder, elbow };
  });
  const legs = [-1, 1].map(side => {
    const hip = grp(side * .18, 0, 0, hips); limb(.16, .1, suit, -.13, hip);
    const knee = grp(0, -.28, 0, hip); limb(.145, .1, suit, -.11, knee);
    box(.31, .15, .4, suit, 0, -.305, .05, knee, .07); box(.32, .05, .41, trim, 0, -.36, .05, knee, .02);
    return { hip, knee };
  });
  for (const a of arms) { bake(a.elbow); bake(a.shoulder, [a.elbow]); }
  for (const l of legs) { bake(l.knee); bake(l.hip, [l.knee]); }
  bake(head); bake(hips, [head, ...arms.map(a => a.shoulder), ...legs.map(l => l.hip)]);
  // shadows are only redrawn when the floor is rebuilt, so agents carry their own contact shadow
  root.traverse(o => { o.castShadow = false; });
  contact(1.3, 1.3, 0, 0, root);
  const tag = label(node.name, color(node.department), 2.6); tag.position.set(0, 2.75, 0); tag.visible = false; root.add(tag);
  root.traverse(o => o.userData.agent = node.name);
  return { root, hips, head, arms, legs, tag };
}

function pose(d, walking, s) {
  const p = d.p, busy = d.st === "working", phase = s * 9 + d.seed;
  p.hips.position.y = walking ? .66 + Math.abs(Math.cos(phase)) * .06 : d.walk ? .66 : .82;
  const standing = walking || !!d.walk;
  p.legs.forEach((l, i) => {
    const w = Math.sin(phase + i * Math.PI);
    l.hip.rotation.x = walking ? w * .55 : standing ? 0 : -1.52;
    l.knee.rotation.x = walking ? Math.max(0, Math.cos(phase + i * Math.PI)) * .9 : standing ? 0 : 1.52;
  });
  p.arms.forEach((a, i) => {
    a.shoulder.rotation.x = walking ? -Math.sin(phase + i * Math.PI) * .45 : standing ? 0 : -.55;
    a.elbow.rotation.x = walking ? -.35 : standing ? -.12 : -1.15 + (busy ? Math.sin(s * 15 + i * Math.PI + d.seed) * .09 : 0);
  });
  p.head.rotation.y = s && !walking ? Math.sin(s * (busy ? 1.2 : .3) + d.seed) * (busy ? .12 : .45) : 0;
}

// one mesh per material instead of one per part: thousands of draw calls would crawl
function bake(root, skip = []) {
  root.updateMatrixWorld(true);
  const inv = root.matrixWorld.clone().invert(), by = new Map(), gone = [];
  (function walk(o) {
    if (skip.includes(o)) return;
    if (o.isMesh) {
      const m = o.material, key = [m.type, m.color.getHexString(), m.color.r, m.roughness, m.metalness, m.envMapIntensity, m.emissive?.getHex(), m.map?.uuid, m.side, m.transparent, m.opacity, o.castShadow].join();
      if (!by.has(key)) by.set(key, { material: m, cast: o.castShadow, parts: [] });
      const geo = o.geometry.index ? o.geometry.toNonIndexed() : o.geometry.clone();
      by.get(key).parts.push(geo.applyMatrix4(inv.clone().multiply(o.matrixWorld))); gone.push(o);
    }
    o.children.forEach(walk);
  })(root);
  gone.forEach(o => { o.removeFromParent(); o.geometry.dispose(); });
  for (const { material, cast, parts } of by.values()) {
    const m = new THREE.Mesh(merge(parts), material); m.castShadow = cast; m.receiveShadow = true; root.add(m);
    parts.forEach(g => g.dispose());
  }
}

// a name badge that keeps its size on screen, so it reads from across the floor
function badge(name) {
  const t = canvasTex(512, 132, (g, w, h, tint, note) => {
    g.fillStyle = tint; g.beginPath(); g.roundRect(0, 0, w, 108, 26); g.fill();
    g.beginPath(); g.moveTo(w / 2 - 22, 106); g.lineTo(w / 2, h); g.lineTo(w / 2 + 22, 106); g.fill();
    g.textAlign = "center"; g.fillStyle = "#010828"; g.font = "700 46px system-ui"; g.fillText(cut(name, 20), w / 2, 52); g.font = "600 30px system-ui"; g.fillText(note, w / 2, 92);
  });
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, transparent: true, depthWrite: false, depthTest: false, sizeAttenuation: false }));
  s.center.set(.5, 0); s.scale.set(.1, .1 * 132 / 512, 1); s.position.y = 2.7; s.visible = false; s.renderOrder = 2;
  return s;
}

function desk(node) {
  const g = new THREE.Group(), c = color(node.department), seed = [...node.name].reduce((a, ch) => a + ch.charCodeAt(0), 0);
  contact(4, 3.4, 0, -.4, g);
  box(2.7, .12, 1.35, mat("#ffffff", { map: tex.wood, roughness: .38 }), 0, 1.01, 0, g, .05);
  const steel = metal("#2d3040");
  for (const x of [-1.2, 1.2]) { for (const z of [-.52, .52]) cyl(.05, .045, .95, steel, x, .48, z, g); box(.08, .07, 1.1, steel, x, .92, 0, g); }
  box(2.35, .45, .05, steel, 0, .62, .5, g);
  const screen = canvasTex(384, 224, (g2, w, h, st, task) => {
    panel(g2, w, h, "#0d1028", STATUS[st.s] || "#475569");
    g2.textAlign = "left"; g2.fillStyle = "#fff"; g2.font = "600 34px system-ui"; g2.fillText(cut(node.name, 19), 22, 52);
    g2.fillStyle = "#9aa3c7"; g2.font = "26px system-ui"; g2.fillText(cut(node.role || "", 26), 22, 92);
    g2.fillStyle = STATUS[st.s] || "#94a3b8"; g2.font = "600 30px system-ui"; g2.fillText("● " + st.label, 22, 142);
    g2.fillStyle = "#6f789e"; g2.font = "22px system-ui"; g2.fillText(cut(task, 32), 22, 188);
  });
  // two monitors, one either side so the agent stays visible; managers get a third, stacked
  const side = canvasTex(384, 224, (g2, w, h, st, model, tokens, prog) => {
    panel(g2, w, h, "#0d1028", "#343864"); g2.textAlign = "left";
    g2.fillStyle = "#6f789e"; g2.font = "600 24px system-ui"; g2.fillText("MODEL", 22, 40); g2.fillText("TOKENS", 22, 118);
    g2.fillStyle = "#fff"; g2.font = "600 28px system-ui"; g2.fillText(cut(model, 24), 22, 76); g2.fillText(tokens, 22, 154);
    g2.fillStyle = "#2a2e55"; g2.fillRect(22, 180, 340, 18); g2.fillStyle = STATUS[st.s] || "#475569"; g2.fillRect(22, 180, 340 * prog, 18);
  });
  const monitor = (x, y, turn, map) => {
    const mon = new THREE.Group(); mon.position.set(x, 1.07, .02); mon.rotation.y = turn; g.add(mon);
    if (!y) { box(.44, .04, .3, steel, 0, .02, 0, mon); cyl(.04, .04, .34, steel, 0, .19, -.04, mon); }
    else cyl(.035, .035, y, steel, 0, .6 + y / 2, -.08, mon);
    box(1.08, .68, .06, mat("#14162a", { roughness: .3, metalness: .6 }), 0, .64 + y, 0, mon);
    const face = new THREE.Mesh(new THREE.PlaneGeometry(1.01, .61), new THREE.MeshBasicMaterial({ map }));
    face.position.set(0, .64 + y, .035); mon.add(face); faces.push(face);
  };
  const faces = [];
  monitor(1.2, 0, -.42, screen); monitor(-1.2, 0, .42, side);
  if (node.manages?.length) monitor(1.2, .72, -.42, side);
  box(.85, .045, .3, mat("#d5d8e4", { roughness: .4, metalness: .4 }), -.12, 1.09, -.34, g, .02);
  box(.12, .05, .18, "#d5d8e4", .46, 1.095, -.34, g, .025);
  cyl(.085, .075, .2, mat(c, { roughness: .25 }), -.75, 1.17, .42, g);
  if (seed % 2) { box(.5, .025, .4, "#ece9df", .6, 1.085, .4, g, .008).rotation.y = .25; }
  else { cyl(.12, .09, .16, mat("#c9774f"), .75, 1.15, .42, g); ball(.17, mat("#3f9a5c", { roughness: .85 }), .75, 1.35, .42, g); }
  const seat = new THREE.Group(); seat.position.set(-.15, 0, -1.05); g.add(seat);
  chair(seat);
  const ring = new THREE.Mesh(new THREE.TorusGeometry(1.85, .03, 8, 64), new THREE.MeshBasicMaterial({ color: STATUS.idle, transparent: true }));
  ring.rotation.x = Math.PI / 2; ring.position.set(0, .07, -.35); g.add(ring);
  bake(g, [ring, ...faces]);
  // a column of light over a desk where work is happening
  const beam = new THREE.Mesh(new THREE.CylinderGeometry(.5, 1.5, 6, 32, 1, true), new THREE.MeshBasicMaterial({ color: STATUS.working, transparent: true, opacity: .16, blending: THREE.AdditiveBlending, side: THREE.DoubleSide, depthWrite: false }));
  beam.position.set(0, 3, -.35); beam.visible = false; g.add(beam);
  g.traverse(o => o.userData.agent = node.name);
  const p = person(node, seed), flag = badge(node.name);
  flag.userData.agent = node.name; p.root.add(flag);
  return { g, ring, screen, side, sideKey: "", seed, p, beam, flag, walk: null, st: "", drawn: "" };
}

// a wall: solid to waist height, glass above, a rail on top
function wall(len, x, z, turn, tint, parent, low) {
  const g = new THREE.Group(); g.position.set(x, 0, z); g.rotation.y = turn; parent.add(g);
  box(len, low ? .35 : .85, .16, mat(tint, { roughness: .8 }), 0, low ? .175 : .425, 0, g);
  if (low) return;
  box(len, .95, .05, mat("#9fc4ff", { transparent: true, opacity: .13, roughness: .05, metalness: .3, envMapIntensity: 1.2, depthWrite: false }), 0, 1.33, 0, g, .01).castShadow = false;
  box(len, .07, .19, metal("#8a90a8"), 0, 1.84, 0, g);
  for (let i = 0, n = Math.max(1, Math.round(len / 2.6)); i <= n; i++) box(.07, 1, .1, metal("#8a90a8"), -len / 2 + i * len / n, 1.33, 0, g);
}
function breakRoom(w, d, parent) {
  const white = mat("#e7e4dc", { roughness: .35 }), fabric = mat("#48618f", { roughness: .95 }), dark = mat("#20222e", { roughness: .3, metalness: .5 });
  contact(4.4, 1.8, w / 2 - 2.4, -d / 2 + .8, parent);
  box(3.2, 1, .8, mat("#6d4426", { map: tex.wood }), w / 2 - 2.4, .5, -d / 2 + .65, parent); box(3.35, .08, .9, white, w / 2 - 2.4, 1.04, -d / 2 + .65, parent);
  box(.75, .8, .55, dark, w / 2 - 1.6, 1.48, -d / 2 + .6, parent, .1); ball(.04, glow("#4ade80", 2), w / 2 - 1.4, 1.65, -d / 2 + .9, parent);
  for (const i of [0, 1, 2]) cyl(.08, .07, .18, white, w / 2 - 3.5 + i * .3, 1.17, -d / 2 + .75, parent);
  contact(4, 2, -w / 2 + 2.6, d / 2 - 1.4, parent);
  box(3.2, .45, 1.1, fabric, -w / 2 + 2.6, .38, d / 2 - 1.3, parent, .2); box(3.2, .9, .35, fabric, -w / 2 + 2.6, .75, d / 2 - .75, parent, .17);
  for (const x of [-1.75, 1.75]) box(.35, .75, 1.15, fabric, -w / 2 + 2.6 + x, .52, d / 2 - 1.3, parent, .16);
  cyl(.75, .75, .07, mat("#ffffff", { map: tex.wood }), -w / 2 + 2.6, .55, d / 2 - 2.9, parent); cyl(.07, .25, .52, metal("#2d3040"), -w / 2 + 2.6, .27, d / 2 - 2.9, parent);
}

// who gets a desk: the open run's own team (it may not be the team picked on the page), plus anyone hired or copied since
function team() {
  const page = inRunNodes(), known = new Set(page.map(n => n.name));
  const other = currentRun && runSetup?.roles && tasks.some(t => !org.nodes.some(n => n.name === t.agent));
  const nodes = other ? [...runSetup.roles] : page, have = other ? new Set(nodes.map(n => n.name)) : known;
  for (const t of tasks) if (!have.has(t.agent)) { have.add(t.agent); nodes.push(personNode(t.agent)); }
  return { nodes, top: nodes.find(n => other ? n.name === runSetup.top : n.key === org.top) };
}

let board, boardKey = "";
function meetingRoom(r, zone, props) {
  contact(6.4, 3.4, 0, .2, props);
  box(5.2, .12, 2.1, mat("#ffffff", { map: tex.wood, roughness: .3 }), 0, 1.02, .2, props, .06);
  for (const x of [-1.9, 1.9]) { cyl(.1, .1, .95, metal("#2d3040"), x, .48, .2, props); cyl(.5, .55, .06, metal("#2d3040"), x, .05, .2, props); }
  for (const x of [-1.5, 0, 1.5]) { const lap = box(.6, .03, .42, metal("#9aa0b4"), x, 1.1, -.2, props, .01); lap.rotation.y = x * .1; box(.6, .38, .025, "#20222e", x, 1.29, .0, props, .01).rotation.x = .25; }
  // the wall screens either side of the door
  board = canvasTex(1024, 384, (g, w, h, rows) => {
    panel(g, w, h, "#06102e", "#38bdf8"); g.textAlign = "left";
    g.fillStyle = "#6FFF00"; g.font = "700 44px system-ui"; g.fillText("HAND-OFFS", 34, 62);
    if (!rows.length) { g.fillStyle = "#6f789e"; g.font = "34px system-ui"; g.fillText("None yet in this run", 34, 140); }
    rows.forEach((x, i) => {
      g.fillStyle = "#fff"; g.font = "600 34px system-ui"; g.fillText(cut(x.from + "  →  " + x.to, 52), 34, 125 + i * 68);
      g.fillStyle = "#8b91b8"; g.font = "26px system-ui"; g.fillText(cut(x.text, 72), 34, 158 + i * 68);
    });
  });
  boardKey = ""; board.redraw([]);
  const side = (r.w - 2.4) / 2, w = side - .3;
  for (const k of [-1, 1]) {
    const x = k * (1.2 + side / 2), map = k < 0 ? board : canvasTex(512, 192, (g, cw, ch) => {
      panel(g, cw, ch, "#06102e", "#38bdf8"); g.textAlign = "center"; g.fillStyle = "#fff"; g.font = "700 52px system-ui"; g.fillText("MEETING ROOM", cw / 2, 90);
      g.fillStyle = "#8b91b8"; g.font = "28px system-ui"; g.fillText("Work is handed over here", cw / 2, 140);
    });
    if (k > 0) map.redraw();
    box(w + .12, w * .375 + .12, .08, metal("#2d3040"), x, 2.1, -r.d / 2 + .02, props);
    const face = new THREE.Mesh(new THREE.PlaneGeometry(w, w * .375), new THREE.MeshBasicMaterial({ map }));
    face.position.set(x, 2.1, -r.d / 2 + .08); zone.add(face);
  }
}
// a free place to stand around the table
function seat() {
  const r = rooms.find(x => x.meet), spots = [[-1.7, -1.55], [1.7, -1.55], [0, -1.55], [-1.7, 1.9], [1.7, 1.9], [0, 1.9], [-3.5, .2], [3.5, .2], [-3.4, 1.9], [3.4, 1.9]];
  const taken = new Set([...desks.values()].filter(d => d.walk?.spot != null).map(d => d.walk.spot));
  let i = spots.findIndex((_, n) => !taken.has(n)); if (i < 0) i = Math.floor(Math.random() * spots.length);
  const [dx, dz] = spots[i];
  return { spot: i, room: r, x: r.x + dx, z: r.z + dz, aisle: r.x + (dx < 0 ? -4.6 : 4.6), look: new THREE.Vector3(r.x, 0, r.z + .2) };
}
// both sides walk to the meeting room; whoever is already there waits for the newcomer
function meet(from, to) {
  for (const d of [from, to]) {
    if (d.walk?.spot != null) { d.walk.wait = Math.max(d.walk.wait, 7); continue; }
    if (d.walk) continue;  // mid-stroll: let them get back to their desk
    const s = seat(); walkTo(d, s, true); d.walk.spot = s.spot; d.walk.wait = 9;
  }
}

function build() {
  if (floor) { scene.remove(floor); floor.traverse(o => { o.geometry?.dispose(); o.material?.map?.dispose(); o.material?.dispose(); }); }
  floor = new THREE.Group(); scene.add(floor); desks = new Map(); zones = new Map(); seen = new Set(tasks.filter(t => t.status !== "working" || Date.now() - t.t > 45000).map(t => t.id));
  const { nodes, top } = team(), by = new Map();
  for (const n of nodes) if (n !== top) { const d = n.department || "Team"; if (!by.has(d)) by.set(d, []); by.get(d).push(n); }
  const dept = [...by].map(([name, list]) => ({ name, list, tint: color(name) }));
  rooms = [...(top ? [{ name: "Leadership", list: [top], tint: "#e3a64a", min: 10 }] : []), { name: "Meeting room", list: [], tint: "#38bdf8", min: 12, deep: 9.4, meet: true }, ...dept, { name: "Break room", list: [], tint: "#c9875a", min: 10, lounge: true }];
  for (const r of rooms) {
    r.cols = Math.max(1, Math.ceil(Math.sqrt(r.list.length))); r.rows = Math.max(1, Math.ceil(r.list.length / r.cols));
    r.w = Math.max(r.min || 8, r.cols * 4.6 + 2); r.d = Math.max(r.deep || 7.6, r.rows * 5 + 2.6);
  }
  // rooms in rows, each row with a corridor behind it, all joined by one hallway down the left
  const perRow = Math.ceil(Math.sqrt(rooms.length * 1.3)), HALL = 4.5;
  let z0 = 0, widest = 0;
  for (let i = 0; i < rooms.length; i += perRow) {
    const row = rooms.slice(i, i + perRow), width = row.reduce((a, r) => a + r.w + 1.2, -1.2), depth = Math.max(...row.map(r => r.d));
    let x = -width / 2;
    for (const r of row) { r.x = x + r.w / 2; r.z = z0 + r.d / 2; r.back = z0; r.lane = z0 + 1.35; r.hall = z0 - HALL / 2; x += r.w + 1.2; }
    z0 += depth + HALL; widest = Math.max(widest, width);
  }
  spineX = -widest / 2 - 2.5; center = new THREE.Vector3(0, 0, (z0 - HALL) / 2); span = Math.max(widest * .72, z0);
  rooms.forEach((r, i) => {
    const z = new THREE.Group(); z.position.set(r.x, 0, r.z); floor.add(z);
    outline(r.w, r.d, .5, r.tint, z);
    const l = label(r.name, r.tint, 4.6); l.position.set(0, .6, r.d / 2 + .2); z.add(l);
    const props = new THREE.Group(); z.add(props);
    const trim = new THREE.Color("#2e3260").lerp(new THREE.Color(r.tint), .25), side = (r.w - 2.4) / 2;
    for (const k of [-1, 1]) {
      wall(side, k * (1.2 + side / 2), -r.d / 2, 0, trim, props);  // back wall, with a doorway in the middle
      wall(r.d, k * r.w / 2, 0, Math.PI / 2, trim, props);
      wall(side + .3, k * (1.05 + side / 2), r.d / 2, 0, trim, props, true);
      box(.16, 2.3, .22, metal("#c9a56a"), k * 1.2, 1.15, -r.d / 2, props);
    }
    box(2.55, .16, .22, metal("#c9a56a"), 0, 2.3, -r.d / 2, props);
    plant(r.w / 2 - .8, -r.d / 2 + .8, props);
    if (r.meet) meetingRoom(r, z, props);
    else if (r.lounge) breakRoom(r.w, r.d, props);
    else {
      shelf(Math.min(2.8, side - .6), -r.w / 2 + Math.min(2.8, side - .6) / 2 + .35, -r.d / 2 + .45, i * 3 + 1, props);
      lamp(-r.w / 2 + .7, r.d / 2 - .8, props);
    }
    bake(props);
    r.list.forEach((n, j) => {
      const d = desk(n), x = (j % r.cols - (r.cols - 1) / 2) * 4.6, dz = -r.d / 2 + 4.2 + Math.floor(j / r.cols) * 5;
      d.g.position.set(x, 0, dz); z.add(d.g); desks.set(n.name, d);
      d.node = n; d.room = r; d.home = new THREE.Vector3(r.x + x - .15, 0, r.z + dz - 1.05); d.aisle = r.x + x - 2.3;
      d.p.root.position.copy(d.home); floor.add(d.p.root);
    });
    zones.set(r.name, { pos: z.position, size: Math.max(r.w, r.d) });
  });
  const left = spineX - 2, right = widest / 2 + 2, near = z0 - HALL + 2, far = -HALL - .5;
  box(right - left, .7, near - far, mat("#0a1240", { map: tex.ground, roughness: .35, metalness: .45 }), (left + right) / 2, -.37, (near + far) / 2, floor, .3);
  const edge = roundedShape(right - left, near - far, .6).getSpacedPoints(200).slice(0, -1).map(q => new THREE.Vector3((left + right) / 2 + q.x, -.02, (near + far) / 2 + q.y));
  floor.add(new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(edge, true), 400, .07, 6, true), glow("#6FFF00", 1.5)));
  const lead = rooms[0];
  globe = new THREE.Group(); globe.position.set(lead.x + 3, 2, lead.z + .5); floor.add(globe);
  globe.add(new THREE.Mesh(new THREE.SphereGeometry(.7, 32, 24), mat("#3b4fd8", { emissive: "#2436c8", emissiveIntensity: 1.3, roughness: .15, metalness: .5 })));
  globe.add(new THREE.Mesh(new THREE.IcosahedronGeometry(.85, 2), new THREE.MeshBasicMaterial({ color: "#8b9cff", wireframe: true, transparent: true, opacity: .35 })));
  cyl(.3, .45, 1.1, metal("#c9a56a"), lead.x + 3, .55, lead.z + .5, floor);
  const name = label(projectName(), "#e3a64a", 4); name.position.set(lead.x + 3, 3.5, lead.z + .5); floor.add(name);
  Object.assign(sun.shadow.camera, { left: -span, right: span, top: span, bottom: -span, far: 260 }); sun.shadow.camera.updateProjectionMatrix();
  sun.position.set(center.x + 22, 38, center.z + 20); sun.target.position.copy(center); sun.target.updateMatrixWorld();
  links = new THREE.Group(); floor.add(links);
  renderer.shadowMap.needsUpdate = true;  // furniture only moves when the floor is rebuilt
  $("hqNav").replaceChildren(...[["Whole floor", null], ...rooms.map(r => [r.name, r.name])].map(([text, key]) => {
    const b = el("button"); b.textContent = text; if (key) b.style.setProperty("--c", zones.get(key) && rooms.find(r => r.name === key).tint); b.onclick = () => focusZone(key); return b;
  }));
}

// ---------- walking ----------
// from your chair: out to the aisle, to the door, along the corridors, and in to the destination
function route(d, to) {
  const V = (x, z) => new THREE.Vector3(x, 0, z), a = d.room, b = to.room;
  const path = [d.home.clone(), V(d.aisle, d.home.z), V(d.aisle, a.lane)];
  if (a !== b) {
    path.push(V(a.x, a.lane), V(a.x, a.hall));
    if (a.hall !== b.hall) path.push(V(spineX, a.hall), V(spineX, b.hall));
    path.push(V(b.x, b.hall), V(b.x, b.lane));
  }
  path.push(V(to.aisle, b.lane), V(to.aisle, to.z), V(to.x, to.z));
  return path;
}
const beside = t => ({ room: t.room, x: t.home.x - 1.6, z: t.home.z + .15, aisle: t.aisle });
const coffee = () => { const r = rooms.at(-1), x = r.x + r.w / 2 - 4 + Math.random() * 2.4; return { room: r, x, z: r.back + 2 + Math.random() * .8, aisle: x }; };
function walkTo(d, to, real) { d.walk = { path: route(d, to), i: 1, dir: 1, wait: 2.5 + Math.random() * 2, real, face: to }; }
function step(d, dt) {
  const w = d.walk, root = d.p.root, next = w.path[w.i], dx = next.x - root.position.x, dz = next.z - root.position.z, dist = Math.hypot(dx, dz), move = (w.real ? 4.6 : 3) * dt;
  if (dist > move) {
    root.position.x += dx / dist * move; root.position.z += dz / dist * move;
    const turn = Math.atan2(dx, dz) - root.rotation.y; root.rotation.y += Math.atan2(Math.sin(turn), Math.cos(turn)) * Math.min(1, dt * 10);
    return true;
  }
  root.position.copy(next);
  if (w.dir > 0 && w.i === w.path.length - 1) {
    const look = w.face.look; if (look) root.rotation.y = Math.atan2(look.x - root.position.x, look.z - root.position.z);
    if ((w.wait -= dt) <= 0) { w.dir = -1; w.i--; }
    return false;
  }
  w.i += w.dir;
  if (w.i < 0) { d.walk = null; root.rotation.y = 0; }
  return true;
}
function recall(d) { const w = d.walk; if (w.dir > 0) { w.dir = -1; w.i = Math.max(0, w.i - 1); } }
function ambient() {
  const all = [...desks.values()], free = all.filter(d => !d.walk && !["working", "waiting", "approval"].includes(d.st));
  if (!free.length || all.filter(d => d.walk).length >= Math.min(5, Math.ceil(all.length / 5))) return;
  const d = free[Math.floor(Math.random() * free.length)], mates = all.filter(m => m !== d && m.room === d.room);
  walkTo(d, mates.length && Math.random() < .45 ? beside(mates[Math.floor(Math.random() * mates.length)]) : coffee(), false);
}

// ---------- the card for the agent you clicked ----------
function info() {
  const box2 = $("hqInfo"), d = selected && desks.get(selected);
  box2.hidden = !d; if (!d) return;
  const name = selected, n = d.node, st = state(name), mine = tasks.filter(t => t.agent === name), t = mine.at(-1);
  const done = mine.filter(x => x.status === "done").length, prog = t && tkProgress(t), pct = prog && prog.p != null ? Math.round(prog.p * 100) : null;
  const models = [...new Set(mine.map(x => x.model).filter(Boolean))].map(short), role = (runSetup || CFG.setup || {}).roles?.find(r => r.name === name || (n.key && r.key === n.key));
  const time = t?.t ? fmtDHMS(((t.end || (t.status === "working" ? Date.now() : lastTs)) - t.t) / 1000) : "–";
  const where = d.walk ? (d.walk.spot != null ? "In a hand-off meeting" : "Taking a short break") : "At their desk";
  const dd = (k, v) => `<dt>${k}</dt><dd>${esc(String(v))}</dd>`;
  const html = `<button data-hq="close" aria-label="Close">×</button><div class="hq-name"><b>${esc(name)}</b><span style="color:${STATUS[st.s] || "#94a3b8"}">● ${esc(st.label)}</span><small>${esc(n.role || "")}</small></div>
    <h5>${t?.status === "working" ? "Working on" : "Last task"}</h5><p>${t ? esc(cut(String(t.full || t.text || ""), 420)) : "No task yet in this run."}</p>
    <h5>Progress</h5><div class="hq-prog"><i style="width:${pct ?? 0}%"></i></div><p>${!t ? "–" : pct == null ? `In progress for ${time}. A single task has no percentage until it finishes.` : `<b>${pct}%</b> · ${esc(prog.txt)}`}</p>
    <dl>${dd("Model", t?.model ? short(t.model) : "not used yet")}${models.length > 1 ? dd("All models", models.join(", ")) : ""}${dd("Tokens", pay[name] ? fmtTok(pay[name]) : "–")}${dd("Time on task", time)}${dd("Tasks done", `${done} of ${mine.length}`)}${dd("Department", n.department || "Leadership")}${dd("Skills", (role?.skills || []).join(", ") || "–")}${dd("Right now", where)}</dl>
    <button class="hq-more" data-hq="more">Full details ›</button>`;
  if (html !== card) box2.innerHTML = card = html;  // rewriting it every tick would swallow clicks
}
function pick(name) {
  if (selected && desks.has(selected)) desks.get(selected).p.tag.visible = false;
  selected = name; info();
}

function flyTo(target, dist) {
  const dir = new THREE.Vector3(0, .66, .75).normalize();
  fly = { t: target.clone(), p: target.clone().addScaledVector(dir, dist) };
}
function focusZone(key) {
  const z = key && zones.get(key);
  if (z) flyTo(z.pos, z.size * 1.4 + 7);
  else flyTo(center, span * 1.55);
}

const worldOf = d => d.p.root.position.clone();

// ponytail: rebuilds by polling twice a second; hook renderNow() if this ever shows in a profile
function sync() {
  const s = JSON.stringify([projectName(), team().nodes.map(n => [n.name, n.role, n.department])]);
  if (s !== sig) { sig = s; build(); focusZone(null); }
  for (const [name, d] of desks) {
    const st = state(name), mine = tasks.filter(t => t.agent === name), task = String(mine.at(-1)?.text || "").split("\n")[0];
    d.st = st.s;
    if (d.walk && !d.walk.real && st.s === "working") recall(d);
    const key = st.s + st.label + task;
    const t = mine.at(-1), pr = t && tkProgress(t).p, model = t?.model ? short(t.model) : "–", tokens = pay[name] ? fmtTok(pay[name]) : "–";
    const sideKey = [st.s, model, tokens, pr].join();
    if (sideKey !== d.sideKey) { d.sideKey = sideKey; d.side.redraw(st, model, tokens, pr ?? (st.s === "working" ? .5 : 0)); }
    d.beam.visible = st.s === "working";
    d.flag.visible = ["working", "waiting", "approval"].includes(st.s);
    if (key !== d.drawn) { d.drawn = key; d.screen.redraw(st, task); d.flag.material.map.redraw(STATUS[st.s] || STATUS.idle, st.s === "working" ? "▶ WORKING" : st.label.toUpperCase()); d.ring.material.color.set(STATUS[st.s] || STATUS.idle).multiplyScalar(st.s === "working" || st.s === "approval" ? 2.5 : 1); }
  }
  for (const t of tasks) {
    if (seen.has(t.id)) continue;
    seen.add(t.id);
    const from = desks.get(tasks.find(x => x.id === t.parent)?.agent), to = desks.get(t.agent);
    if (!replaying && t.status === "working" && from && to && from !== to) meet(from, to);
  }
  const rows = tasks.filter(t => t.parent).slice(-4).reverse().map(t => ({ from: tasks.find(x => x.id === t.parent)?.agent || "?", to: t.agent, text: String(t.text || "").split("\n")[0] }));
  const key = JSON.stringify(rows);
  if (board && key !== boardKey) { boardKey = key; board.redraw(rows); }
  // hand-offs: an arc from whoever delegated to each agent working right now
  links.children.forEach(l => { l.geometry.dispose(); l.material.dispose(); }); links.clear();
  const working = tasks.filter(t => t.status === "working");
  for (const t of working) {
    const from = desks.get(tasks.find(x => x.id === t.parent)?.agent), to = desks.get(t.agent);
    if (!from || !to) continue;
    const a = worldOf(from), b = worldOf(to), mid = a.clone().add(b).multiplyScalar(.5); a.y = b.y = 2.6; mid.y = 8;
    const curve = new THREE.QuadraticBezierCurve3(a, mid, b);
    links.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(curve.getPoints(40)), new THREE.LineBasicMaterial({ color: "#f6c168", transparent: true, opacity: .6 })));
    const dot = new THREE.Mesh(new THREE.SphereGeometry(.18, 10, 8), new THREE.MeshBasicMaterial({ color: "#ffd98a" }));
    dot.userData.curve = curve; links.add(dot);
  }
  hud(working);
}

function hud(working) {
  const done = tasks.filter(t => t.status === "done"), hand = tasks.filter(t => t.parent), spent = Object.values(pay).reduce((a, b) => a + b, 0);
  // bars: tasks started in each seventh of the run so far
  const times = tasks.map(t => t.t).filter(Boolean), t0 = Math.min(...times), span = Math.max(1, Math.max(...times) - t0);
  const bars = list => { const n = Array(7).fill(0); for (const t of list) n[Math.min(6, Math.floor((t.t - t0) / span * 7)) || 0]++; const m = Math.max(1, ...n); return `<span class="hq-bars">${n.map(v => `<i style="height:${8 + v / m * 92}%"></i>`).join("")}</span>`; };
  const row = (name, value, list) => `<div class="hq-row"><div><small>${name}</small><b>${value}</b></div>${list ? bars(list) : ""}</div>`;
  const busy = [...desks.keys()].map(name => ({ name, st: state(name), t: tasks.filter(t => t.agent === name).at(-1) }))
    .filter(a => ["working", "waiting", "approval"].includes(a.st.s)).sort((a, b) => (b.st.s === "working") - (a.st.s === "working"));
  const who = busy.map(a => `<button class="hq-who" data-who="${esc(a.name)}" style="--c:${STATUS[a.st.s]}"><i></i><span>${esc(a.name)}<small>${esc(a.st.label)}${a.t?.t && a.st.s === "working" ? " · " + fmtDHMS((Date.now() - a.t.t) / 1000) : ""}</small></span></button>`).join("");
  const stats = `<div class="hq-h">Who's working (${busy.filter(a => a.st.s === "working").length})</div>${who || `<small class="hq-none">Nobody right now</small>`}<div class="hq-h hq-sep">Run so far</div>${row("Tasks done", done.length, done)}${row("Hand-offs", hand.length, hand)}${row("Tokens", spent ? fmtTok(spent) : "–")}`;
  if (stats !== listed) $("hqStats").innerHTML = listed = stats;
  const w = working.at(-1);
  $("hqLive").textContent = w ? `${working.length} live  |  ${w.agent}: ${cut(String(w.text || "").split("\n")[0], 70)}` : awaiting ? `Waiting for your approval (${awaiting.agent})` : "Nobody is working right now";
  info();
}

function frame(now) {
  if (view.hidden) { raf = 0; return; }
  raf = requestAnimationFrame(frame);
  // fill what's left of the window, whatever banners sit above
  const tall = Math.max(420, innerHeight - Math.max(0, stage.getBoundingClientRect().top) - 44) + "px";
  if (stage.style.height !== tall && scrollY < 5) stage.style.height = tall;
  const w = stage.clientWidth, h = stage.clientHeight, size = renderer.getSize(new THREE.Vector2());
  if (size.x !== w || size.y !== h) { renderer.setSize(w, h, false); composer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix(); }
  if (now - last > 500) { last = now; sync(); }
  if (fly) { camera.position.lerp(fly.p, .09); controls.target.lerp(fly.t, .09); if (camera.position.distanceTo(fly.p) < .1) fly = null; }
  const s = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : now / 1000, dt = Math.min(.1, (now - prev) / 1000 || 0); prev = now;
  if (s && (stroll -= dt) <= 0) { stroll = 1.6; ambient(); }
  globe.rotation.y = s * .4;
  for (const [name, d] of desks) {
    if (d.walk && !s) { d.walk = null; d.p.root.position.copy(d.home); d.p.root.rotation.y = 0; }
    const moving = d.walk ? step(d, dt) : false;
    pose(d, moving, s);
    d.p.tag.visible = !d.flag.visible && (!!d.walk || name === selected);
    d.ring.material.opacity = d.st === "working" || d.st === "approval" ? .65 + Math.sin(s * 4) * .35 : .5;
  }
  for (const o of links.children) if (o.userData.curve) o.position.copy(o.userData.curve.getPoint(s * .7 % 1));
  controls.update(); composer.render();
}

async function init() {
  THREE = await import("three");
  const addon = path => import("three/addons/" + path);
  const [{ OrbitControls }, { RoundedBoxGeometry }, { RoomEnvironment }, { EffectComposer }, { RenderPass }, { UnrealBloomPass }, { OutputPass }, { mergeGeometries }] = await Promise.all(
    ["controls/OrbitControls.js", "geometries/RoundedBoxGeometry.js", "environments/RoomEnvironment.js", "postprocessing/EffectComposer.js", "postprocessing/RenderPass.js", "postprocessing/UnrealBloomPass.js", "postprocessing/OutputPass.js", "utils/BufferGeometryUtils.js"].map(addon));
  RoundedBox = RoundedBoxGeometry; merge = mergeGeometries;
  renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap; renderer.shadowMap.autoUpdate = false;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.1;
  stage.prepend(renderer.domElement);
  tex = { wood: noiseTex(256, grain), carpet: noiseTex(256, speckle("#ffffff", 9000), .35), ground: noiseTex(512, speckle("#ffffff", 26000), 6), shade: noiseTex(128, shade) };
  scene = new THREE.Scene(); scene.background = new THREE.Color("#010828");
  document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href: "https://fonts.googleapis.com/css2?family=Anton&family=Condiment&display=swap" }));
  camera = new THREE.PerspectiveCamera(34, 1, .5, 500); camera.position.set(0, 40, 45);
  scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(renderer), .04).texture;
  composer = new EffectComposer(renderer, new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 4 }));
  composer.setPixelRatio(renderer.getPixelRatio());
  composer.addPass(new RenderPass(scene, camera));
  composer.addPass(new UnrealBloomPass(new THREE.Vector2(512, 512), .4, .45, 1.35));
  composer.addPass(new OutputPass());
  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.maxPolarAngle = 1.35; controls.minDistance = 7; controls.maxDistance = 220;
  controls.addEventListener("start", () => fly = null);
  scene.add(new THREE.HemisphereLight("#9aa6ff", "#1a1030", .7));
  sun = new THREE.DirectionalLight("#ffd2a0", 2.1); sun.position.set(22, 38, 20); sun.castShadow = true;
  sun.shadow.mapSize.set(4096, 4096); sun.shadow.bias = -.0002; sun.shadow.normalBias = .02; scene.add(sun);
  const fill = new THREE.DirectionalLight("#6f7dff", .6); fill.position.set(-25, 18, -15); scene.add(fill);
  scene.add(sun.target);
  const warm = new THREE.PointLight("#ffb45c", 70, 28); warm.position.set(0, 7, 2); scene.add(warm);
  let down = [0, 0];
  renderer.domElement.addEventListener("pointerdown", e => down = [e.clientX, e.clientY]);
  renderer.domElement.addEventListener("pointerup", e => {
    if (Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;  // that was a drag
    const r = renderer.domElement.getBoundingClientRect(), ray = new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2), camera);
    const name = ray.intersectObject(floor, true).find(h => h.object.userData.agent && h.object !== desks.get(h.object.userData.agent).beam && (!h.object.isSprite || h.object.visible))?.object.userData.agent;
    if (!name) return;
    pick(name); flyTo(worldOf(desks.get(name)).setY(1.5), 13);
  });
}

let ready;
async function open() {
  try { await (ready ||= init()); }
  catch (e) { ready = null; $("hqLive").textContent = "Couldn't start the 3D view (it needs WebGL and internet access for Three.js): " + e.message; return; }
  if (!raf) { last = 0; sig = ""; sync(); raf = requestAnimationFrame(frame); }
}
// pointerdown, not click: the list is redrawn as the timers tick
$("hqStats").onpointerdown = e => {
  const name = e.target.closest("[data-who]")?.dataset.who;
  if (name && desks.has(name)) { pick(name); flyTo(worldOf(desks.get(name)).setY(1.5), 13); }
};
$("hqInfo").onclick = e => {
  const act = e.target.closest("[data-hq]")?.dataset.hq;
  if (act === "close") pick(null);
  if (act === "more") openAgent(selected);
};
new MutationObserver(() => { if (!view.hidden) open(); }).observe(view, { attributes: true, attributeFilter: ["hidden"] });
})();
