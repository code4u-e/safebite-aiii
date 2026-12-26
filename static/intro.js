/* 3D opening, animated histogram, offline map, CSV export */
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
function intro(hero) {
  if (!window.THREE || (still && !hero)) return;
  const el = document.createElement("div");
  el.id = hero ? "herobox" : "intro";
  el.innerHTML = hero ? "" : "<button>Skip intro</button>";
  let r;
  try { r = new THREE.WebGLRenderer({ antialias: true }); } catch { return; }
  (hero || document.body).append(el);
  el.prepend(r.domElement);
  r.setPixelRatio(Math.min(devicePixelRatio, 2));
  const W = hero ? hero.clientWidth : innerWidth, H = hero ? hero.clientHeight : innerHeight;
  r.setSize(W, H);
  r.setClearColor(0xf7fff7);
  const T = THREE, scene = new T.Scene(), cam = new T.PerspectiveCamera(38, (hero ? hero.clientWidth / hero.clientHeight : innerWidth / innerHeight), 0.1, 100);
  const outline = (k) => {
    const s = new T.Shape();
    s.moveTo(0, 2.3 * k); s.lineTo(1.85 * k, 1.6 * k); s.lineTo(1.82 * k, 0);
    s.bezierCurveTo(1.7 * k, -1.2 * k, 0.9 * k, -1.95 * k, 0, -2.35 * k);
    s.bezierCurveTo(-0.9 * k, -1.95 * k, -1.7 * k, -1.2 * k, -1.82 * k, 0);
    s.lineTo(-1.85 * k, 1.6 * k); s.closePath();
    return s;
  };
  const metal = (color) => new T.MeshStandardMaterial({ color, metalness: 0.75, roughness: 0.28 });
  const slab = (k, depth, color, z) => {
    const m = new T.Mesh(new T.ExtrudeGeometry(outline(k), { depth, bevelThickness: 0.12, bevelSize: 0.09, bevelSegments: 6, curveSegments: 40 }), metal(color));
    m.position.z = z;
    return m;
  };
  const shield = new T.Group();
  shield.add(slab(1, 0.35, 0xc5dbe4, -0.3), slab(0.87, 0.2, 0x247ba0, 0.1));
  const path = new T.CurvePath();
  const pts = [[-0.85, 0.05], [-0.22, -0.6], [0.95, 0.72]].map(([x, y]) => new T.Vector3(x, y, 0.52));
  path.add(new T.LineCurve3(pts[0], pts[1])); path.add(new T.LineCurve3(pts[1], pts[2]));
  const glow = new T.MeshStandardMaterial({ color: 0xffe066, emissive: 0xffd23f, emissiveIntensity: 0 });
  shield.add(new T.Mesh(new T.TubeGeometry(path, 120, 0.13, 16), glow));
  pts.forEach((p) => { const c = new T.Mesh(new T.SphereGeometry(0.13, 16, 16), glow); c.position.copy(p); shield.add(c); });
  const edge = new T.LineBasicMaterial({ color: 0xf7fff7, transparent: true, opacity: 0 });
  [0.74, 0.62].forEach((k) => shield.add(new T.LineLoop(new T.BufferGeometry().setFromPoints(outline(k).getPoints(60).map((p) => new T.Vector3(p.x, p.y, 0.45))), edge)));
  scene.add(shield, new T.HemisphereLight(0xcfeee9, 0x0e2029, 0.6));
  const sweep = new T.PointLight(0xffffff, 1.4, 20), warm = new T.PointLight(0xe9c46a, 0.9, 20), key = new T.DirectionalLight(0xffffff, 0.9);
  warm.position.set(4, -2, 3); key.position.set(-3, 4, 5); scene.add(sweep, warm, key);
  const N = 700, base = new Float32Array(N * 3), pos = new Float32Array(N * 3);
  for (let i = 0; i < N * 3; i++) base[i] = (Math.random() - 0.5) * (i % 3 === 2 ? 8 : 16);
  const geo = new T.BufferGeometry().setAttribute("position", new T.BufferAttribute(pos, 3));
  scene.add(new T.Points(geo, new T.PointsMaterial({ color: 0x247ba0, size: 0.035, transparent: true, opacity: 0.8 })));
  const rings = [0, 1].map(() => {
    const m = new T.Mesh(new T.RingGeometry(0.98, 1, 128), new T.MeshBasicMaterial({ color: 0xf25f5c, transparent: true, opacity: 0, side: T.DoubleSide }));
    scene.add(m); return m;
  });
  let done = false, t0;
  const end = () => { if (done) return; done = true; el.classList.add("gone"); setTimeout(() => { el.remove(); r.dispose(); }, 800); };
  if (!hero) el.querySelector("button").onclick = end;
  const ease = (a, b, t) => { const x = Math.min(1, Math.max(0, (t - a) / (b - a))); return x * x * (3 - 2 * x); };
  (function frame(now) {
    if (done) return;
    t0 ??= now ?? performance.now();
    const raw = ((now ?? t0) - t0) / 1000, t = hero ? (still ? 3.3 : Math.min(raw, 3.3)) : raw, power = ease(2.1, 3.4, t), burst = ease(3.4, 4.6, t);
    shield.rotation.y = (1 - ease(0.4, 3.2, t)) * -2.4 + Math.sin((still ? 0 : raw) * 0.9) * (hero ? 0.35 : 0.08);
    shield.scale.setScalar(0.42 + 0.48 * ease(0.3, 2, t) + Math.sin(Math.min(burst * 4, 1) * Math.PI) * 0.05);
    shield.position.y = 0;
    sweep.position.set(Math.sin(t * 1.8) * 4, 1.5, 3);
    glow.emissiveIntensity = power * 1.5; edge.opacity = power;
    for (let i = 0; i < N * 3; i++) pos[i] = base[i] * (1 - 0.55 * power + 1.1 * burst);
    geo.attributes.position.needsUpdate = true;
    rings.forEach((m, i) => { const q = ease(3.4 + i * 0.3, 4.6 + i * 0.3, t); m.scale.setScalar(1 + q * 11); m.material.opacity = q ? 1 - q : 0; });
    cam.position.set(Math.sin(t * 40) * 0.03 * Math.sin(burst * Math.PI), 0, 12 - 3 * ease(0, 3.4, t));
    // The surge shakes the whole screen, gently.
    if (!hero) { const k = Math.sin(burst * Math.PI) * 6; el.style.transform = `translate(${Math.sin(t * 55) * k}px,${Math.cos(t * 47) * k}px) scale(1.02)`; }
    r.render(scene, cam);
    if (!hero && t > 5) end(); else if (!(hero && still)) requestAnimationFrame(frame);
  })();
}
