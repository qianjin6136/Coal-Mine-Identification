'use strict';

// The two removable tunnel crowns are split at the active X plane.
// Retain every triangle on the uncut side with interpolated vertex colours.
let openedBands = 136,
  detached = false,
  sweep = 0,
  spinSection = 0,
  skipTravel = null,
  firstTour = true,
  cachedFace = -1,
  resumeGoal = 136;
const cutX = () => -85 + openedBands * 1.25;
function capPartial(item, x) {
  if (item.clippedAt === x) return item.clip;
  let a = item.f,
    buffer = [],
    put = (t) => {
      for (let p of t) for (let v of p) buffer.push(v);
    };
  for (let i = 0; i < a.length; i += 18) {
    let min = Math.min(a[i], a[i + 6], a[i + 12]),
      max = Math.max(a[i], a[i + 6], a[i + 12]);
    if (min >= x) {
      for (let j = i; j < i + 18; j++) buffer.push(a[j]);
      continue;
    }
    if (max <= x) continue;
    let p = [];
    for (let j = 0; j < 3; j++) {
      let k = i + 6 * j,
        u = i + 6 * ((j + 1) % 3),
        v = a[k],
        w = a[u];
      if (v >= x) p.push(a.subarray(k, k + 6));
      if (v >= x != w >= x) {
        let t = (x - v) / (w - v);
        p.push(Array.from(a.subarray(k, k + 6), (v, i) => v + t * (a[u + i] - v)));
      }
    }
    for (let j = 2; j < p.length; j++) put([p[0], p[j - 1], p[j]]);
  }
  item.clippedAt = x;
  item.clip = streamGeometry(item.clip, new Float32Array(buffer));
  return item.clip;
}
function streamGeometry(old, f) {
  let part = old || { id: 'Cut surface' };
  part.f = f;
  if (gl) {
    if (!part.vbo) part.vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, part.vbo);
    gl.bufferData(gl.ARRAY_BUFFER, f, gl.DYNAMIC_DRAW);
  }
  return part;
}
let face;
function sectionFace(x) {
  if (openedBands === cachedFace) return face;
  cachedFace = openedBands;
  let verts = [];
  const c1 = [0.12, 0.21, 0.25],
    c2 = [0.215, 0.32, 0.34],
    edge = [0.29, 1, 0.86];
  function tri(a, b, c, col, u = col, w = col) {
    verts.push(...a, ...col, ...b, ...u, ...c, ...w);
  }
  function slab(a, b, c, d, col, top = col) {
    tri(a, b, c, col, col, top);
    tri(c, d, a, top, top, col);
  }
  let row = meshes.find((m) => m.id === 'Hill ' + openedBands);
  if (!row) return null;
  // Read the sampled edge of each cell shared by the two neighbouring slices.
  for (let k = 0; k < 53; k++) {
    let j = k * 36,
      z = -16.25 + k * 1.25;
    let h = row.f[j + 1],
      g = row.f[j + 31];
    if (z > 16.2 && h < 1 && g < 1) continue;
    function roof(z) {
      return Math.abs(z) < 14 ? 3 + Math.sqrt(Math.max(0, 6.05 ** 2 - (Math.abs(z) - 7.65) ** 2)) : 0;
    }
    let s = x - 0.013,
      l = roof(z),
      r = roof(z + 1.25),
      a = [s, h, z],
      b = [s, g, z + 1.25];
    slab([s, l, z], [s, r, z + 1.25], b, a, c1, c2);
    slab([s - 0.033, h - 0.38, z], [s - 0.033, g - 0.38, z + 1.25], b, a, edge);
    if (k % 3 === 1)
      slab(
        [s - 0.01, l, z],
        [s - 0.01, l, z + 0.045],
        [s - 0.01, h, z + 0.045],
        [s - 0.01, h, z],
        [0.31, 0.49, 0.49],
      );
    for (let u = 12; u < Math.min(h, g); u += 3)
      slab(
        [s - 0.01, u, z],
        [s - 0.01, u, z + 1.25],
        [s - 0.01, u + 0.07, z + 1.25],
        [s - 0.01, u + 0.07, z],
        [0.32, 0.5, 0.53],
      );
  }
  face = streamGeometry(face, new Float32Array(verts));
  return face;
}
function visibleMeshes() {
  let list = [],
    inside = cam === 2,
    open = cam === 0 && cutaway,
    edge = cutX();
  for (let part of meshes) {
    let id = part.id;
    if (id.startsWith('Canopy') && cam !== 1) continue;
    if (inside) {
      if (/^Hill|^Bench|^Portal retaining|^Landscape/.test(id)) continue;
      if (id.startsWith('West') && Math.abs(playPos - 50) < 46) continue;
    }
    if (cam === 0 && detached && /^(Hill|Bench|Landscape|Portal retaining|Approach)/.test(id)) continue;
    if (id.startsWith('Hill ') && open && +id.slice(5) < openedBands) continue;
    if (id.startsWith('Bench ') && (!open || +id.slice(6) >= openedBands)) continue;
    if (id.endsWith(' cap') && open) {
      if (edge >= 73) continue;
      if (edge > -70) {
        let clip = capPartial(part, edge);
        if (clip.f.length) list.push(clip);
        continue;
      }
    }
    list.push(part);
  }
  if (open && !detached && openedBands > 0 && openedBands < 136) {
    let section = sectionFace(edge);
    if (section) list.push(section);
  }
  return list;
}
function setBands(n) {
  openedBands = clamp(Math.round(n), 0, 136);
  cutaway = openedBands > 0;
  detached = false;
  refreshCut();
}
function refreshCut() {
  let on = cam === 0 && !detached;
  $('sliceControl').hidden = !on;
  $('sliceLevel').value = openedBands;
  let percent = Math.round((openedBands * 100) / 136);
  $('sliceLevel').style.setProperty('--reveal', percent + '%');
  $('sliceLevel').setAttribute('aria-valuetext', '剖开 ' + percent + '%');
  $('sliceNumber').textContent = percent + '%';
  $('sliceAuto').innerHTML = icon(sweep ? 'pause' : 'play');
  $('sliceAuto').setAttribute(
    'aria-label',
    sweep
      ? '暂停剖切'
      : openedBands === 136 || (openedBands > 0 && resumeGoal === 0)
        ? '播放山体复原'
        : '播放动态剖切',
  );
  $('sliceAuto').title = $('sliceAuto').getAttribute('aria-label');
  for (let [n, selected] of [
    ['mountainView', on && !openedBands],
    ['sectionView', on && openedBands > 0],
    ['switchShell', cam === 0 && detached],
  ]) {
    $(n).classList.toggle('chosen', !!selected);
    $(n).setAttribute('aria-pressed', String(!!selected));
  }
  $('app').classList.toggle('inValley', !detached && cam === 0);
  $('app').classList.toggle('byPortal', cam === 1);
}
function stopCut() {
  sweep = 0;
  spinSection++;
  refreshCut();
}
function pictureMode(structure = false) {
  follow = playing = spin = false;
  cam = 0;
  detached = structure;
  zoom = 1;
  let p = viewParams();
  yaw = p[0];
  tilt = p[1];
  pan = 0;
  look = 0.027;
  playPos = 0;
}
function animateCut(goal) {
  if (busy) return;
  let current = openedBands;
  resumeGoal = goal;
  stopCut();
  if (cam !== 0 || detached) {
    pictureMode();
    current = goal === 136 ? 0 : 136;
  }
  if (goal === current) {
    pictureMode();
    setBands(goal);
    ui3();
    draw3();
    return;
  }
  spin = false;
  sweep = goal > current ? 1 : -1;
  const serial = spinSection;
  let start = null,
    ms = reduce ? 0 : Math.max(410, (1800 * Math.abs(goal - current)) / 136);
  setBands(current);
  ui3();
  function frame(now) {
    if (serial !== spinSection || !in3 || cam !== 0 || busy) return;
    if (start === null) start = now;
    let t = ms ? clamp((now - start) / ms, 0, 1) : 1;
    if (t === 1) sweep = 0;
    setBands(current + (goal - current) * phase(t, 0, 1));
    draw3();
    if (t < 1) requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}
$('mountainView').onclick = () => animateCut(0);
$('sectionView').onclick = () => {
  if (!busy && !reduce && cam === 0 && !detached && openedBands === 136) {
    pictureMode();
    setBands(0);
  }
  animateCut(136);
};
$('sliceLevel').oninput = (e) => {
  if (busy) return;
  let next = +e.target.value;
  resumeGoal = 136;
  stopCut();
  spin = false;
  setBands(next);
  ui3();
  draw3();
};
$('sliceAuto').onclick = () => {
  if (sweep) {
    stopCut();
    draw3();
  } else animateCut(openedBands === 136 ? 0 : openedBands === 0 ? 136 : resumeGoal);
};
$('switchShell').onclick = () => {
  if (busy) return;
  stopCut();
  pictureMode(true);
  cutaway = false;
  ui3();
  draw3();
};
$('skipFlight').onclick = () => skipTravel?.();
