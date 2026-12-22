/* Texturas procedurais com relevo (cor + normal + rugosidade), desenhadas no navegador */
{
'use strict';
const T = THREE;
const cache = new Map();
let ANISO = 8;

/* ruído de valor repetível (tileable) */
function hash(i, j, s) { let h = Math.imul(i, 374761393) + Math.imul(j, 668265263) + Math.imul(s, 1442695041) | 0; h = Math.imul(h ^ (h >>> 13), 1274126177); return ((h ^ (h >>> 16)) >>> 0) / 4294967296; }
function vnoise(x, y, P, s) {
  const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi;
  const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
  const w = i => ((i % P) + P) % P;
  const a = hash(w(xi), w(yi), s), b = hash(w(xi + 1), w(yi), s), c = hash(w(xi), w(yi + 1), s), d = hash(w(xi + 1), w(yi + 1), s);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}
// ruído com repetição diferente em x e y (para riscos e escorridos)
function vn2(x, y, Px, Py, s) {
  const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi;
  const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
  const wx = i => ((i % Px) + Px) % Px, wy = i => ((i % Py) + Py) % Py;
  const a = hash(wx(xi), wy(yi), s), b = hash(wx(xi + 1), wy(yi), s), c = hash(wx(xi), wy(yi + 1), s), d = hash(wx(xi + 1), wy(yi + 1), s);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}
// x,y em [0,1); P = frequência base (inteiro) para repetir sem emenda
function fbm(x, y, P, oct = 4, s = 1, gain = 0.5) {
  let sum = 0, amp = 1, norm = 0, f = P;
  for (let o = 0; o < oct; o++) { sum += amp * vnoise(x * f, y * f, f, s + o * 17); norm += amp; amp *= gain; f *= 2; }
  return sum / norm;
}
function rng(seed) { let a = seed >>> 0; return () => { a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
const hex = h => { const n = parseInt(String(h).slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
const cl = v => v < 0 ? 0 : v > 255 ? 255 : v;

function mkCanvas(w, h) { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; }
function toTex(canvas, srgb, repeat = true) {
  const t = new T.CanvasTexture(canvas);
  if (repeat) t.wrapS = t.wrapT = T.RepeatWrapping;
  t.anisotropy = ANISO; if (srgb) t.encoding = T.sRGBEncoding;
  return t;
}
// gera textura de cor e de normal a partir de funções por pixel
// fn(x, y, u, v) deve preencher out = {h, r, g, b, ro}
function build(w, h, fn, strength = 2, opts = {}) {
  const H = new Float32Array(w * h), C = new Uint8ClampedArray(w * h * 4), R = opts.rough ? new Uint8ClampedArray(w * h * 4) : null;
  const o = { h: 0, r: 0, g: 0, b: 0, a: 255, ro: 0.9 };
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    o.a = 255; fn(x, y, x / w, y / h, o); const i = y * w + x;
    H[i] = o.h; C[i * 4] = o.r; C[i * 4 + 1] = o.g; C[i * 4 + 2] = o.b; C[i * 4 + 3] = o.a;
    if (R) { const r = cl(o.ro * 255); R[i * 4] = r; R[i * 4 + 1] = r; R[i * 4 + 2] = r; R[i * 4 + 3] = 255; }
  }
  const cc = mkCanvas(w, h); cc.getContext('2d').putImageData(new ImageData(C, w, h), 0, 0);
  const res = { map: toTex(cc, true) };
  if (strength > 0) {
    const N = new Uint8ClampedArray(w * h * 4);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const xl = (x - 1 + w) % w, xr = (x + 1) % w, yu = (y - 1 + h) % h, yd = (y + 1) % h;
      const dx = (H[y * w + xr] - H[y * w + xl]) * strength, dy = (H[yd * w + x] - H[yu * w + x]) * strength;
      const l = Math.hypot(dx, dy, 1), i = (y * w + x) * 4;
      N[i] = (-dx / l * 0.5 + 0.5) * 255; N[i + 1] = (dy / l * 0.5 + 0.5) * 255; N[i + 2] = (1 / l * 0.5 + 0.5) * 255; N[i + 3] = 255;
    }
    const nc = mkCanvas(w, h); nc.getContext('2d').putImageData(new ImageData(N, w, h), 0, 0);
    res.normalMap = toTex(nc, false);
  }
  if (R) { const rc = mkCanvas(w, h); rc.getContext('2d').putImageData(new ImageData(R, w, h), 0, 0); res.roughnessMap = toTex(rc, false); }
  return res;
}
function memo(key, f) { if (!cache.has(key)) cache.set(key, f()); return cache.get(key); }

const TEX = {
  // reboco pintado: grão, marcas de desempenadeira, poros, escorridos de chuva e rugosidade variável
  reboco: (cor, forte = false, S = 512) => memo('reb' + cor + forte + S, () => {
    const [R, G, B] = hex(cor);
    return build(S, S, (x, y, u, v, o) => {
      const grain = fbm(u, v, 64, 3, 3), low = fbm(u, v, 3, 3, 5), mid = fbm(u, v, 12, 2, 9), trow = fbm(u, v, 6, 3, 13);
      const est = vn2(u * 40, v * 3, 40, 3, 15) * 0.65 + vn2(u * 90, v * 7, 90, 7, 17) * 0.35;
      const esc = Math.max(0, est - 0.58) * 2.2 * (fbm(u, v, 4, 2, 19) > 0.45 ? 1 : 0.3);
      const pit = hash(x, y, 7) > (forte ? 0.985 : 0.993) ? 1 : 0;
      const k = 0.9 + 0.11 * low + 0.07 * (grain - 0.5) + 0.035 * (trow - 0.5) - (mid > 0.72 ? (mid - 0.72) * 0.35 : 0) - esc * 0.16 - pit * 0.12;
      o.h = grain * (forte ? 1.7 : 0.85) + trow * 0.35 + mid * 0.2 - pit * 0.9;
      o.r = cl(R * k * (1 - 0.03 * esc)); o.g = cl(G * k * (1 - 0.05 * esc)); o.b = cl(B * k * (1 - 0.09 * esc));
      o.ro = Math.min(1, 0.86 + 0.12 * grain - 0.06 * esc);
    }, forte ? 5 : 2.8, { rough: true });
  }),
  // telha cerâmica colonial: 1 m (6 canais) x 0,8 m (2 fiadas)
  ceramica: (cor = '#b5562d') => memo('cer' + cor, () => {
    const [R, G, B] = hex(cor), cols = 6, rows = 2;
    return build(512, 410, (x, y, u, v, o) => {
      const cu = u * cols, ci = Math.floor(cu), t = cu - ci, rv = v * rows, ri = Math.floor(rv), tv = rv - ri;
      const capa = ci % 2 === 0, s = Math.sin(Math.PI * t);
      let h = capa ? 0.55 + 0.45 * Math.pow(s, 0.6) : 0.35 - 0.3 * Math.pow(s, 0.9);
      h += tv * 0.22;
      const edge = tv > 0.95 ? (tv - 0.95) * 6 : 0; h += edge * 0.15;
      const id = hash(ci, ri, 77), n = fbm(u, v, 24, 3, 11), lich = fbm(u, v, 9, 4, 21), queima = fbm(u, v, 48, 2, 23 + ci);
      const lasca = tv > 0.9 && hash(ci, ri, 25) > 0.7 && Math.abs(t - hash(ci, ri, 27)) < 0.07 ? 1 : 0;
      let k = 0.8 + 0.27 * id + 0.12 * (n - 0.5) - 0.1 * Math.max(0, queima - 0.6);
      k *= capa ? 0.84 + 0.26 * s : 0.58 + 0.2 * (1 - s);
      k *= tv < 0.06 ? 0.5 + tv * 8.3 : 1;
      const dirt = lich > 0.64 ? Math.min(1, (lich - 0.64) * 4) * (0.5 + tv * 0.5) : 0;
      const hue = 0.93 + 0.14 * hash(ci, ri, 5);
      o.h = h + n * 0.06 - lasca * 0.25;
      o.r = cl(R * k * hue * (1 - 0.5 * dirt) + 28 * dirt + lasca * 25); o.g = cl(G * k * (1 - 0.32 * dirt) + 30 * dirt + lasca * 18); o.b = cl(B * k * (1 - 0.3 * dirt) + 18 * dirt + lasca * 10);
      o.ro = Math.min(1, 0.78 + 0.14 * n + 0.1 * dirt);
    }, 7, { rough: true });
  }),
  // fibrocimento ondulado: 1,06 m com 6 ondas, escorridos de chuva e limo
  fibro: (cor = '#a3a39c') => memo('fib' + cor, () => {
    const [R, G, B] = hex(cor);
    return build(512, 512, (x, y, u, v, o) => {
      const w = Math.sin(u * 6 * Math.PI * 2), n = fbm(u, v, 20, 3, 31), lich = fbm(u, v, 6, 4, 51);
      const streak = vn2(u * 60, v * 2, 60, 2, 41) * 0.7 + vn2(u * 140, v * 5, 140, 5, 43) * 0.3;
      const esc = Math.max(0, streak - 0.52) * 1.6 * (0.6 + 0.4 * (1 - w) * 0.5);
      let k = 0.86 + 0.07 * w + 0.08 * (n - 0.5) - esc * 0.5;
      const dirt = lich > 0.6 ? Math.min(1, (lich - 0.6) * 3) : 0;
      o.h = w * 0.5 + n * 0.05; o.r = cl(R * k * (1 - 0.32 * dirt)); o.g = cl(G * k * (1 - 0.2 * dirt)); o.b = cl(B * k * (1 - 0.34 * dirt));
      o.ro = Math.min(1, 0.86 + 0.1 * n + 0.06 * dirt);
    }, 9, { rough: true });
  }),
  // telha metálica trapezoidal: nervuras a cada 25 cm, riscos e poeira
  metal: (cor = '#c9ced2') => memo('met' + cor, () => {
    const [R, G, B] = hex(cor);
    return build(512, 256, (x, y, u, v, o) => {
      const p = (u * 4) % 1; let h;
      if (p < 0.1) h = p / 0.1; else if (p < 0.2) h = 1; else if (p < 0.3) h = 1 - (p - 0.2) / 0.1; else h = 0;
      const n = fbm(u, v, 30, 2, 61), mic = Math.sin(u * 160 * Math.PI) * 0.02, po = fbm(u, v, 6, 3, 63);
      const risco = vn2(u * 256, v * 2, 256, 2, 65) > 0.86 ? 1 : 0;
      const k = 0.9 + 0.06 * (n - 0.5) + (p > 0.3 && p < 0.32 ? -0.15 : 0) + risco * 0.06 - Math.max(0, po - 0.55) * 0.25;
      o.h = h + mic; o.r = cl(R * k); o.g = cl(G * k); o.b = cl(B * k * 1.01);
      o.ro = 0.75 + 0.25 * n + Math.max(0, po - 0.5) * 0.8 - risco * 0.15;
    }, 6, { rough: true });
  }),
  // cimentado com juntas a cada 1 m, poros, fissuras e manchas
  concreto: () => memo('conc', () => build(320, 320, (x, y, u, v, o) => {
    const n = fbm(u, v, 16, 4, 71), low = fbm(u, v, 2, 3, 73), sp = hash(x, y, 75), man = fbm(u, v, 5, 3, 79);
    const j = u < 0.005 || v < 0.005 ? 1 : 0;
    const fis = Math.abs(fbm(u, v, 3, 5, 77) - 0.5) < 0.0045 ? 1 : 0;
    const k = (0.85 + 0.15 * low + 0.07 * (n - 0.5) + (sp > 0.985 ? -0.14 : sp < 0.01 ? 0.08 : 0) - Math.max(0, man - 0.6) * 0.4 - fis * 0.25) * (j ? 0.58 : 1);
    o.h = n * 0.45 - j * 1.2 - fis * 0.6 - (sp > 0.985 ? 0.5 : 0); o.r = cl(178 * k); o.g = cl(173 * k); o.b = cl(163 * k);
    o.ro = Math.min(1, 0.84 + 0.14 * n - Math.max(0, man - 0.6) * 0.2);
  }, 3.5, { rough: true })),
  // piso intertravado (blocos 20 x 10 cm) com chanfro, desgaste e limo nas juntas
  paver: () => memo('paver', () => build(400, 400, (x, y, u, v, o) => {
    const rows = 10, ri = Math.floor(v * rows), off = ri % 2 ? 0.5 : 0, cu = u * 5 + off, ci = Math.floor(cu);
    const tu = cu - ci, tv = v * rows - ri, gap = tu < 0.025 || tu > 0.975 || tv < 0.05 || tv > 0.95;
    const id = hash(ci, ri, 81), n = fbm(u, v, 32, 3, 83), des = fbm(u, v, 4, 3, 87), limo = fbm(u, v, 10, 3, 89);
    const bev = Math.min(tu, 1 - tu, tv * 0.5, (1 - tv) * 0.5) * 12;
    const red = hash(ci, ri, 85) > 0.82;
    if (gap) {
      const m = limo > 0.5 ? Math.min(1, (limo - 0.5) * 3) : 0;
      o.h = 0; o.r = cl(70 - 20 * m); o.g = cl(68 + 6 * m); o.b = cl(60 - 18 * m); o.ro = 1;
    } else {
      const sombra = Math.min(1, bev) * 0.12 + 0.88;
      const k = (0.76 + 0.24 * id + 0.09 * (n - 0.5) + 0.06 * (des - 0.5)) * sombra;
      o.h = Math.min(1, bev) + n * 0.1;
      o.r = cl((red ? 170 : 150) * k); o.g = cl((red ? 120 : 146) * k); o.b = cl((red ? 104 : 138) * k);
      o.ro = Math.min(1, 0.82 + 0.14 * n - 0.1 * des);
    }
  }, 5, { rough: true })),
  // porcelanato 60 x 60 cm acetinado com veios suaves (textura cobre 1,2 m)
  porcelanato: () => memo('porc', () => build(768, 768, (x, y, u, v, o) => {
    const tu = (u * 2) % 1, tv = (v * 2) % 1, g = tu < 0.006 || tv < 0.006 || tu > 0.996 || tv > 0.996;
    const ti = Math.floor(u * 2), tj = Math.floor(v * 2), id = hash(ti, tj, 91);
    const n = fbm(u, v, 6, 5, 93), wq = fbm(u, v, 3, 3, 97);
    const ve = Math.abs(fbm((u + 0.35 * wq + id) % 1, v, 4, 5, 95) - 0.5), vein = ve < 0.018 ? (1 - ve / 0.018) : 0;
    const bord = Math.min(tu, 1 - tu, tv, 1 - tv);
    const k = g ? 0.72 : 0.94 + 0.04 * id + 0.05 * (n - 0.5) - vein * 0.1;
    o.h = g ? 0 : Math.min(1, bord * 140); o.r = cl(226 * k); o.g = cl(218 * k); o.b = cl(204 * k);
    o.ro = g ? 1 : 0.5 + 0.15 * n;
  }, 2, { rough: true })),
  // grama: base com tons misturados, folhas desenhadas uma a uma e manchas secas (textura cobre 2 m)
  grama: () => memo('grama', () => {
    const r = rng(101), w = 512, h = 512; // metade do original: aqui a grama é vista de longe e o celular agradece
    const res = build(w, h, (x, y, u, v, o) => {
      const n1 = fbm(u, v, 8, 4, 103), n2 = fbm(u, v, 64, 2, 105), dry = fbm(u, v, 3, 4, 107), clo = fbm(u, v, 20, 3, 109);
      const d = Math.max(0, dry - 0.6) * 2.0, sh = 0.55 + 0.45 * n1;
      o.h = n2 * 0.6 + n1 * 0.4;
      o.r = cl(((46 + 30 * n2) * (1 - d) + (128 + 26 * n2) * d) * sh + (clo > 0.7 ? 8 : 0));
      o.g = cl(((80 + 40 * n2) * (1 - d) + (120 + 18 * n2) * d) * sh + (clo > 0.7 ? 14 : 0));
      o.b = cl(((28 + 14 * n2) * (1 - d) + (64 + 10 * n2) * d) * sh);
    }, 3);
    const ctx = res.map.image.getContext('2d');
    // folhas finas em camadas: escuras embaixo, claras por cima
    for (let pass = 0; pass < 3; pass++) {
      const N = pass === 0 ? 4200 : pass === 1 ? 3800 : 1700;
      for (let i = 0; i < N; i++) {
        const x = r() * w, y = r() * h, l = (pass === 2 ? 4 : 5) + r() * 8, a = -Math.PI / 2 + (r() - 0.5) * 1.5, li = r();
        const dry = fbm(x / w, y / h, 3, 4, 107) > 0.62 && r() > 0.4;
        let cr, cg, cb, al;
        if (pass === 0) { cr = 22 + li * 20; cg = 44 + li * 30; cb = 14 + li * 10; al = 0.55; }
        else if (pass === 1) { cr = 52 + li * 50; cg = 88 + li * 50; cb = 26 + li * 22; al = 0.6; }
        else { cr = 110 + li * 60; cg = 140 + li * 50; cb = 54 + li * 30; al = 0.5; }
        if (dry) { cr = 140 + li * 50; cg = 128 + li * 40; cb = 70 + li * 20; }
        const bend = (r() - 0.5) * 0.9, x2 = x + Math.cos(a) * l, y2 = y + Math.sin(a) * l;
        ctx.strokeStyle = `rgba(${cr | 0},${cg | 0},${cb | 0},${al})`; ctx.lineWidth = 0.9 + r() * 1.1; ctx.lineCap = 'round';
        ctx.beginPath(); ctx.moveTo(x, y); ctx.quadraticCurveTo((x + x2) / 2 + bend * l * 0.4, (y + y2) / 2, x2, y2); ctx.stroke();
      }
    }
    // trevos e folhinhas largas espalhadas
    for (let i = 0; i < 160; i++) {
      const x = r() * w, y = r() * h, k = 0.7 + r() * 0.5;
      ctx.fillStyle = `rgba(${60 * k | 0},${110 * k | 0},${40 * k | 0},0.8)`;
      for (let j = 0; j < 3; j++) { const a = j * 2.1 + r(); ctx.beginPath(); ctx.ellipse(x + Math.cos(a) * 3, y + Math.sin(a) * 3, 3.2, 2.4, a, 0, Math.PI * 2); ctx.fill(); }
    }
    res.map.needsUpdate = true; return res;
  }),
  // asfalto com brita aparente, remendos e fissuras (textura cobre 3 m)
  asfalto: () => memo('asf', () => build(768, 768, (x, y, u, v, o) => {
    const n = fbm(u, v, 64, 2, 111), low = fbm(u, v, 3, 4, 113), sp = hash(x, y, 115), rem = fbm(u, v, 2, 3, 117);
    const fis = Math.abs(fbm(u, v, 3, 5, 119) - 0.5) < 0.004 ? 1 : 0, remendo = rem > 0.66 ? 1 : 0;
    let k = 0.68 + 0.3 * low + 0.15 * (n - 0.5) - remendo * 0.12 - fis * 0.3; if (sp > 0.965) k += 0.35 * hash(x, y, 116) + 0.1; else if (sp < 0.02) k -= 0.2;
    o.h = n + (sp > 0.965 ? 0.6 : 0) - fis * 0.8; o.r = cl(66 * k); o.g = cl(67 * k); o.b = cl(70 * k);
    o.ro = Math.min(1, 0.86 + 0.12 * n - (sp > 0.965 ? 0.15 : 0));
  }, 3, { rough: true })),
  terra: () => memo('terra', () => build(768, 768, (x, y, u, v, o) => {
    const n = fbm(u, v, 12, 5, 121), sp = hash(x, y, 123), pb = fbm(u, v, 60, 2, 125), um = fbm(u, v, 3, 3, 127);
    const pedra = pb > 0.72 ? Math.min(1, (pb - 0.72) * 5) : 0;
    const k = (0.74 + 0.36 * n + (sp > 0.985 ? 0.25 : 0)) * (1 - 0.18 * Math.max(0, um - 0.55) * 2);
    o.h = n + pedra * 0.8;
    o.r = cl(150 * k * (1 - pedra) + 168 * pedra * (0.8 + 0.2 * n)); o.g = cl(116 * k * (1 - pedra) + 160 * pedra * (0.8 + 0.2 * n)); o.b = cl(82 * k * (1 - pedra) + 148 * pedra * (0.8 + 0.2 * n));
    o.ro = Math.min(1, 0.9 + 0.1 * n - pedra * 0.15);
  }, 4.5, { rough: true })),
  madeira: (cor = '#8a5a34') => memo('mad' + cor, () => {
    const [R, G, B] = hex(cor);
    return build(256, 512, (x, y, u, v, o) => {
      const ring = Math.sin((u * 18 + fbm(u, v, 3, 3, 131) * 4) * Math.PI * 2) * 0.5 + 0.5, n = fbm(u, v * 0.1, 30, 3, 133);
      const k = 0.78 + 0.18 * ring + 0.1 * (n - 0.5);
      o.h = ring * 0.3 + n * 0.3; o.r = cl(R * k); o.g = cl(G * k); o.b = cl(B * k);
    }, 1.5);
  }),
  casca: () => memo('casca', () => build(256, 512, (x, y, u, v, o) => {
    const g = fbm(u, v * 0.25, 10, 4, 141), d = Math.pow(Math.abs(Math.sin((u * 9 + g * 2) * Math.PI)), 0.4);
    const k = 0.45 + 0.5 * d + 0.15 * (fbm(u, v, 20, 2, 143) - 0.5);
    o.h = d; o.r = cl(118 * k); o.g = cl(98 * k); o.b = cl(80 * k);
  }, 6)),
  cascaCoqueiro: () => memo('cascaC', () => build(256, 256, (x, y, u, v, o) => {
    const ring = (v * 4) % 1, rr = ring < 0.12 ? ring / 0.12 : 1, n = fbm(u, v, 16, 3, 151);
    const k = 0.62 + 0.3 * n - (ring < 0.12 ? 0.2 * (1 - rr) : 0);
    o.h = rr * 0.6 + n * 0.3; o.r = cl(150 * k); o.g = cl(136 * k); o.b = cl(118 * k);
  }, 5)),
  granito: () => memo('gran', () => build(256, 256, (x, y, u, v, o) => {
    const sp = hash(x, y, 161), n = fbm(u, v, 30, 3, 163);
    const k = sp > 0.8 ? 0.45 : sp < 0.1 ? 1.15 : 0.82 + 0.1 * n;
    o.h = 0; o.r = cl(180 * k); o.g = cl(176 * k); o.b = cl(170 * k); o.ro = 0.35;
  }, 0, { rough: true })),
  // forro de PVC em réguas de 20 cm com frisos
  forro: () => memo('forro', () => build(256, 256, (x, y, u, v, o) => {
    const t = (u * 5) % 1, gr = t < 0.025, bev = Math.min(t, 1 - t);
    o.h = gr ? 0 : Math.min(1, bev * 25); const k = gr ? 0.72 : 0.97 - 0.025 * fbm(u, v, 8, 2, 171) - (bev < 0.06 ? 0.04 : 0);
    o.r = cl(244 * k); o.g = cl(243 * k); o.b = cl(238 * k); o.ro = gr ? 0.9 : 0.55 + 0.1 * fbm(u, v, 16, 2, 173);
  }, 2.5, { rough: true })),
  // portão de lâminas metálicas
  laminas: (cor = '#3b3d40') => memo('lam' + cor, () => {
    const [R, G, B] = hex(cor);
    return build(256, 256, (x, y, u, v, o) => {
      const t = (v * 8) % 1, h = t < 0.12 ? 0 : t < 0.2 ? (t - 0.12) / 0.08 : 1, n = fbm(u, v, 16, 2, 181);
      const k = (0.85 + 0.15 * h) * (0.95 + 0.08 * (n - 0.5));
      o.h = h; o.r = cl(R * k); o.g = cl(G * k); o.b = cl(B * k); o.ro = 0.45;
    }, 3, { rough: true });
  }),
  // fachada de prédio: 1 pavimento (3 m) x 4 vãos (textura cobre 12 m x 3 m)
  fachada: (cor = '#d9d2c4') => memo('fach' + cor, () => {
    const [R, G, B] = hex(cor);
    return build(512, 128, (x, y, u, v, o) => {
      const cu = (u * 4) % 1, win = cu > 0.15 && cu < 0.85 && v > 0.22 && v < 0.78, frame = win && (cu < 0.18 || cu > 0.82 || v < 0.25 || v > 0.75 || Math.abs(cu - 0.5) < 0.012);
      const slab = v > 0.88, n = fbm(u, v, 16, 3, 191);
      if (win && !frame) { const refl = 0.6 + 0.5 * (1 - v) + 0.2 * fbm(u, v, 2, 2, 193); o.r = cl(48 * refl); o.g = cl(62 * refl); o.b = cl(74 * refl); o.h = 0.2; o.ro = 0.05; }
      else if (frame) { o.r = 70; o.g = 72; o.b = 74; o.h = 0.6; o.ro = 0.4; }
      else { const k = (slab ? 0.88 : 1) * (0.92 + 0.1 * n); o.r = cl(R * k); o.g = cl(G * k); o.b = cl(B * k); o.h = slab ? 1 : 0.8 + n * 0.1; o.ro = 0.9; }
    }, 3, { rough: true });
  }),
  // células de módulo monocristalino meia-célula
  celulas: (cols, rows) => memo('cel' + cols + 'x' + rows, () => {
    const W = cols * 56, H = rows * 56, c = mkCanvas(W, H), x = c.getContext('2d'), r = rng(201);
    x.fillStyle = '#c9ced6'; x.fillRect(0, 0, W, H);
    const cw = W / cols, ch = H / rows, port = cols < rows, ch2 = 5;
    for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) {
      const x0 = i * cw + 1.2, y0 = j * ch + 1.2, w = cw - 2.4, h = ch - 2.4, k = 0.9 + r() * 0.15;
      const g = x.createLinearGradient(x0, y0, x0 + w, y0 + h);
      g.addColorStop(0, `rgb(${20 * k | 0},${26 * k | 0},${44 * k | 0})`); g.addColorStop(1, `rgb(${12 * k | 0},${16 * k | 0},${30 * k | 0})`);
      x.fillStyle = g; x.beginPath();
      x.moveTo(x0 + ch2, y0); x.lineTo(x0 + w - ch2, y0); x.lineTo(x0 + w, y0 + ch2); x.lineTo(x0 + w, y0 + h - ch2); x.lineTo(x0 + w - ch2, y0 + h); x.lineTo(x0 + ch2, y0 + h); x.lineTo(x0, y0 + h - ch2); x.lineTo(x0, y0 + ch2); x.closePath(); x.fill();
      x.fillStyle = 'rgba(170,180,195,0.28)';
      for (let b = 1; b <= 10; b++) { if (port) x.fillRect(x0 + b * w / 11, y0, 0.7, h); else x.fillRect(x0, y0 + b * h / 11, w, 0.7); }
    }
    x.fillStyle = '#c9ced6'; if (port) x.fillRect(0, H / 2 - 3, W, 6); else x.fillRect(W / 2 - 3, 0, 6, H);
    return { map: toTex(c, true, false) };
  }),
  // folhagem: raminhos com folhas sombreadas sobre fundo transparente
  folhas: (tom = 0) => memo('folhas' + tom, () => {
    const S = 1024, c = mkCanvas(S, S), x = c.getContext('2d'), r = rng(301 + tom);
    const pal = tom === 1 ? [[86, 112, 42], [104, 130, 50], [66, 92, 32], [128, 146, 62], [74, 100, 38]] : [[44, 86, 34], [62, 106, 42], [34, 68, 28], [84, 122, 52], [52, 96, 40]];
    const folha = (px, py, L, rot, p, sh) => {
      const W = L * (0.34 + r() * 0.1);
      x.save(); x.translate(px, py); x.rotate(rot);
      const g = x.createLinearGradient(0, -W, 0, W);
      g.addColorStop(0, `rgb(${p[0] * sh * 1.18 | 0},${p[1] * sh * 1.15 | 0},${p[2] * sh * 1.1 | 0})`);
      g.addColorStop(0.5, `rgb(${p[0] * sh | 0},${p[1] * sh | 0},${p[2] * sh | 0})`);
      g.addColorStop(1, `rgb(${p[0] * sh * 0.72 | 0},${p[1] * sh * 0.75 | 0},${p[2] * sh * 0.7 | 0})`);
      x.fillStyle = g; x.beginPath(); x.moveTo(0, 0);
      x.bezierCurveTo(L * 0.25, -W * 1.1, L * 0.75, -W * 0.8, L, 0); x.bezierCurveTo(L * 0.75, W * 0.8, L * 0.25, W * 1.1, 0, 0); x.fill();
      x.strokeStyle = `rgba(215,230,160,${0.25 + r() * 0.2})`; x.lineWidth = 1.2; x.beginPath(); x.moveTo(0, 0); x.lineTo(L * 0.95, 0); x.stroke();
      x.strokeStyle = 'rgba(205,225,150,0.12)'; x.lineWidth = 0.7;
      for (let k = 1; k < 6; k++) { const t = k / 6 * L; x.beginPath(); x.moveTo(t, 0); x.lineTo(t + L * 0.12, -W * 0.55); x.moveTo(t, 0); x.lineTo(t + L * 0.12, W * 0.55); x.stroke(); }
      x.restore();
    };
    // camada de fundo mais escura, depois raminhos claros por cima
    for (let pass = 0; pass < 2; pass++) {
      const nR = pass ? 16 : 11;
      for (let k = 0; k < nR; k++) {
        const a0 = r() * Math.PI * 2, d0 = r() * S * 0.12, sx = S / 2 + Math.cos(a0) * d0, sy = S / 2 + Math.sin(a0) * d0;
        const dir = a0 + (r() - 0.5) * 0.8, len = S * (0.26 + r() * 0.16), seg = 14;
        let px = sx, py = sy, ang = dir;
        x.strokeStyle = 'rgb(84,70,44)'; x.lineWidth = 3; x.beginPath(); x.moveTo(px, py);
        const nos = [];
        for (let i = 0; i < seg; i++) { ang += (r() - 0.5) * 0.18; px += Math.cos(ang) * len / seg; py += Math.sin(ang) * len / seg; x.lineTo(px, py); nos.push([px, py, ang]); }
        x.stroke();
        nos.forEach(([nx, ny, na], i) => {
          const t = i / seg, L = S * (0.05 + 0.03 * Math.sin(Math.PI * (0.2 + t * 0.8))) * (0.85 + r() * 0.3);
          for (const sd of [-1, 1]) {
            const p = pal[(r() * pal.length) | 0], sh = (pass ? 0.95 : 0.62) + r() * 0.3;
            folha(nx, ny, L, na + sd * (0.7 + r() * 0.5), p, sh);
          }
        });
        folha(px, py, S * 0.06, ang, pal[1], pass ? 1.05 : 0.7);
      }
    }
    const t = toTex(c, true, false); t.generateMipmaps = true; return { map: t };
  }),
  // folha de coqueiro: ráquis no meio e folíolos dos dois lados
  palma: () => memo('palma', () => {
    const W = 256, H = 1024, c = mkCanvas(W, H), x = c.getContext('2d'), r = rng(401);
    for (let i = 0; i < 120; i++) {
      const t = i / 120, y = H * (0.02 + t * 0.96), len = W * 0.5 * Math.sin(Math.PI * (0.12 + t * 0.85)) * (0.85 + r() * 0.2);
      for (const s of [-1, 1]) {
        const k = 0.75 + r() * 0.35;
        x.strokeStyle = `rgb(${(88 + r() * 30) * k | 0},${(118 + r() * 30) * k | 0},${(42 + r() * 15) * k | 0})`;
        x.lineWidth = 3.2 + r() * 1.6; x.lineCap = 'round';
        x.beginPath(); x.moveTo(W / 2, y); x.quadraticCurveTo(W / 2 + s * len * 0.5, y - len * 0.25, W / 2 + s * len, y + len * 0.18 + r() * 8); x.stroke();
      }
    }
    x.strokeStyle = '#9a8f52'; x.lineWidth = 7; x.beginPath(); x.moveTo(W / 2, 0); x.lineTo(W / 2, H); x.stroke();
    return { map: toTex(c, true, false) };
  }),
  // touceira de capim
  capim: () => memo('capim', () => {
    const S = 512, c = mkCanvas(S, S), x = c.getContext('2d'), r = rng(501);
    for (let i = 0; i < 150; i++) {
      const bx = S / 2 + (r() - 0.5) * S * 0.5, h = S * (0.45 + r() * 0.5), lean = (r() - 0.5) * S * 0.5, k = 0.7 + r() * 0.5;
      x.fillStyle = `rgb(${(70 + r() * 50) * k | 0},${(110 + r() * 40) * k | 0},${(35 + r() * 20) * k | 0})`;
      x.beginPath(); x.moveTo(bx - 4, S); x.quadraticCurveTo(bx + lean * 0.3, S - h * 0.5, bx + lean, S - h); x.quadraticCurveTo(bx + lean * 0.3 + 3, S - h * 0.5, bx + 4, S); x.fill();
    }
    return { map: toTex(c, true, false) };
  }),
  // brilho do sol (lens flare)
  brilho: () => memo('brilho', () => {
    const S = 256, c = mkCanvas(S, S), x = c.getContext('2d'), g = x.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2);
    g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(0.08, 'rgba(255,250,230,0.9)'); g.addColorStop(0.25, 'rgba(255,230,180,0.25)'); g.addColorStop(1, 'rgba(255,220,160,0)');
    x.fillStyle = g; x.fillRect(0, 0, S, S); const t = toTex(c, true, false); return t;
  }),
  anel: () => memo('anel', () => {
    const S = 128, c = mkCanvas(S, S), x = c.getContext('2d');
    x.beginPath(); for (let i = 0; i < 6; i++) { const a = i / 6 * Math.PI * 2; x.lineTo(S / 2 + Math.cos(a) * S * 0.45, S / 2 + Math.sin(a) * S * 0.45); } x.closePath();
    const g = x.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2); g.addColorStop(0, 'rgba(255,255,255,0.08)'); g.addColorStop(0.9, 'rgba(255,255,255,0.35)'); g.addColorStop(1, 'rgba(255,255,255,0)');
    x.fillStyle = g; x.fill(); return toTex(c, true, false);
  }),
};
TEX.setAniso = n => { ANISO = Math.max(1, n | 0); };
TEX.fbm = fbm; TEX.rng = rng; TEX.hash = hash;
window.TEX3D = TEX;
}
