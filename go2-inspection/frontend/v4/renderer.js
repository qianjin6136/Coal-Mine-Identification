'use strict';

let surf = $('scene');
let gl,
  shader,
  buffers,
  uniforms = {},
  meshes,
  groups3,
  soft,
  depth,
  frame,
  cam = 0,
  yaw = 0.91,
  tilt = 0.428,
  zoom = 1,
  spin = false,
  playing = false,
  cutaway = true,
  playPos = 0,
  lastT = 0,
  loopId,
  pan = 0,
  look = 0.026;
// Compute the shared mountain and tunnel buffers off the UI thread where supported.
let landscapeWorker, readyLandscape;
function prepareLandscape() {
  if (typeof Worker === 'undefined' || meshes || readyLandscape) return;
  let url;
  try {
    let script =
      'const create=' +
      buildModel.toString() +
      ';const out=Object.entries(create()).map(([id,b])=>({id,f:new Float32Array(b)}));postMessage(out,out.map(m=>m.f.buffer));';
    url = URL.createObjectURL(new Blob([script], { type: 'text/javascript' }));
    let w = (landscapeWorker = new Worker(url));
    let release = () => {
      w.terminate();
      URL.revokeObjectURL(url);
      landscapeWorker = null;
    };
    w.onerror = release;
    w.onmessage = (e) => {
      if (!meshes) readyLandscape = e.data;
      release();
    };
  } catch {
    if (url) URL.revokeObjectURL(url);
  }
}
prepareLandscape();

function initModel() {
  if (meshes) return;
  if (readyLandscape) {
    meshes = readyLandscape;
    readyLandscape = null;
  } else {
    groups3 = buildModel();
    meshes = Object.entries(groups3).map(([id, buf]) => ({ id, f: new Float32Array(buf) }));
    groups3 = null;
  }
  try {
    gl = surf.getContext('webgl', {
      antialias: true,
      alpha: true,
      preserveDrawingBuffer: true,
      premultipliedAlpha: false,
    });
    if (!gl) throw Error('no webgl');
    const VS =
      'attribute vec3 pos,col; uniform vec3 eye,r,u,f; uniform vec2 mag; varying vec3 tint; varying float depth; varying vec3 world; void main(){vec3 v=pos-eye;float d=dot(v,f);gl_Position=vec4(dot(v,r)*mag.x,dot(v,u)*mag.y,d*1.0002-.16,d);depth=d;tint=col;world=pos;}';
    const FS = `precision highp float;
varying vec3 tint;
varying float depth;
varying vec3 world;
uniform float interior;
uniform float exterior;
float rand2(vec2 st) {
 vec3 p=fract(st.xyx*vec3(.1031,.11369,.13787));
 p+=dot(p,p.yzx+19.19);
 return fract((p.x+p.y)*p.z);
}
float rough(vec2 p){
 vec2 f=fract(p),i=floor(p);f=f*f*(3.-2.*f);
 return mix(mix(rand2(i),rand2(i+vec2(1.,0.)),f.x),mix(rand2(i+vec2(0.,1.)),rand2(i+vec2(1.,1.)),f.x),f.y);
}
void main(){
 vec3 c=tint;
 float z=abs(abs(world.z)-7.65),x=world.x;
 vec2 grain=world.xz+vec2(.37,1.1)*world.y;
 float fine=rand2(floor(grain*28.));
 if(exterior>0.5){
  bool leaf=c.g>c.b*1.09&&c.g>c.r*1.02;
  float detail=rough(grain*2.3)*.5+rough(grain*5.2)*.28+fine*.22;
  c*=1.+(detail-.5)*(leaf?.52:.27);
  if(leaf) {c*=vec3(1.05,1.04,.96);c+=vec3(.015,.02,.012)*smoothstep(5.,35.,world.y);}
  if(world.y<-.6)c*=.9;
 }else if(world.y>0.0 && abs(x)<87.5 && world.y<7.9){
  float q=cos((x-1.)*2.0944),b=exp(-abs(z-3.0)*1.1);
  float m=clamp((world.y-3.)/3.3,0.,1.);
  c*=.885+.085*q+.075*b;
  c+=b*m*(.12+.1*q)*vec3(.6,.86,1.);
  if(world.y<.033){c*=.82+.19*b+.08*q;c+=vec3(.025,.037,.054)*b;}
  c+=vec3(.03,.05,.06)*exp(-abs(world.y-.3)*2.5);
  c*=1.+(fine-.5)*.083;
  if(world.y<2.84&&z>5.0)c*=1.-.13*step(.985,fract(x/1.5));
  c*=1.+.28*smoothstep(68.,87.,abs(x));
 }else if(world.y<.04)c*=1.+.115*(fine-.5);
 float fog=clamp((depth-150.)*.00022,0.,.18);
 fog=mix(fog,1.-exp(-depth*.012),interior);
 gl_FragColor=vec4(mix(c,vec3(.075,.16,.236),fog),1.);
}
`;
    function compile(typ, src) {
      let s = gl.createShader(typ);
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(s));
      return s;
    }
    shader = gl.createProgram();
    gl.attachShader(shader, compile(gl.VERTEX_SHADER, VS));
    gl.attachShader(shader, compile(gl.FRAGMENT_SHADER, FS));
    gl.linkProgram(shader);
    if (!gl.getProgramParameter(shader, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(shader));
    gl.useProgram(shader);
    gl.enable(gl.DEPTH_TEST);
    gl.depthFunc(gl.LEQUAL);
    for (let n of ['eye', 'r', 'u', 'f', 'mag', 'interior', 'exterior'])
      uniforms[n] = gl.getUniformLocation(shader, n);
    for (let n of ['pos', 'col']) {
      uniforms[n] = gl.getAttribLocation(shader, n);
      gl.enableVertexAttribArray(uniforms[n]);
    }
    for (let m of meshes) {
      m.vbo = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, m.vbo);
      gl.bufferData(gl.ARRAY_BUFFER, m.f, gl.STATIC_DRAW);
    }
  } catch (e) {
    if (gl) {
      let c = surf.cloneNode();
      surf.replaceWith(c);
      surf = c;
      soft = c.getContext('2d');
      gl = null;
    } else soft = surf.getContext('2d');
  }
}
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
function camera() {
  let h = surf.height,
    w = surf.width,
    F = h * (cam === 2 ? 0.83 : cam === 1 ? 1.07 : 1.62);
  let a = cam === 2 ? pi / 2 + pan : yaw,
    t = cam === 2 ? look : tilt,
    ca = Math.cos(a),
    sa = Math.sin(a),
    st = Math.sin(t),
    ct = Math.cos(t);
  let r = [ca, 0, sa],
    u = [sa * st, ct, -ca * st],
    f = [sa * ct, -st, -ca * ct],
    dist;
  if (cam === 0) {
    dist = (Math.max((176 * F) / (w * 0.788), (113 * F) / (h * 0.69)) * 0.86 + 25) / zoom;
    if (portrait) dist = (Math.max((140 * F) / w, (160 * F) / h) * 0.86 + 10) / zoom;
  } else dist = (cam === 1 ? Math.max((35 * F) / w, 33) : 0) / zoom;
  let mid = cam === 0 ? (detached ? [-15, 2.9, 0] : [-18, 1, -1]) : [-87, 5.1, 0];
  if (cam === 0) dist = calcFrame(w, h, F, r, u, f, mid) / zoom;
  if (cam === 1 && !narrow && !focused) dist = Math.max((36 * F) / (w * 0.5), 34) / zoom;
  let eye = cam === 2 ? [-91 + playPos * 1.8, 1.68, 9.19] : mid.map((s, i) => s - dist * f[i]);
  if (cam === 2) F *= zoom;
  return { r, u, f, eye, F, h, w };
}
function swDraw(p, items, cache = null, hold = false) {
  let land = false;
  let { r, u, f, eye, F, h, w } = p,
    sz = h * w;
  if (!frame || frame.width !== w || frame.height !== h) {
    frame = soft.createImageData(w, h);
    depth = new Float32Array(sz);
  }
  let data = frame.data;
  if (cache) {
    depth.set(cache.z);
    data.set(cache.data);
  } else {
    depth.fill(-1);
    data.fill(0);
  }
  let ex = dot(eye, r),
    ey = dot(eye, u),
    ez = dot(eye, f);
  function project(ar, i) {
    let x = ar[i],
      y = ar[i + 1],
      z = ar[i + 2],
      d = x * f[0] + y * f[1] + z * f[2] - ez;
    return [
      ((x * r[0] + y * r[1] + z * r[2] - ex) * F) / d + w / 2,
      h / 2 - ((x * u[0] + y * u[1] + z * u[2] - ey) * F) / d,
      1 / d,
      ar[i + 3],
      ar[i + 4],
      ar[i + 5],
    ];
  }
  function raster(A, B, C) {
    let [a, b, c] = A,
      [d, e, q] = B,
      [j, k, l] = C;
    if (c <= 0 || q <= 0 || l <= 0) return;
    let x0 = Math.max(0, Math.floor(Math.min(a, d, j))),
      x1 = Math.min(w - 1, Math.ceil(Math.max(a, d, j))),
      y0 = Math.max(0, Math.floor(Math.min(b, e, k))),
      y1 = Math.min(h - 1, Math.ceil(Math.max(b, e, k)));
    if (x1 < x0 || y1 < y0) return;
    let det = (e - k) * (a - j) + (j - d) * (b - k);
    if (Math.abs(det) < 0.00001) return;
    let dx1 = (e - k) / det,
      dx2 = (k - b) / det,
      dy1 = (j - d) / det,
      dy2 = (a - j) / det;
    let fog = cam === 2 ? Math.min(1, 1 - Math.exp(-0.04 / (c + q + l))) : land ? 0.027 : 0.063;
    let red = (255 * (A[3] + B[3] + C[3]) * (1 - fog)) / 3 + fog * 18,
      green = (255 * (A[4] + B[4] + C[4]) * (1 - fog)) / 3 + fog * 38,
      blue = (255 * (A[5] + B[5] + C[5]) * (1 - fog)) / 3 + fog * 61;
    for (let y = y0; y <= y1; y++) {
      let aa = (x0 + 0.5 - j) * dx1 + (y + 0.5 - k) * dy1,
        bb = (x0 + 0.5 - j) * dx2 + (y + 0.5 - k) * dy2;
      for (let x = x0, o = y * w + x; x <= x1; x++, o++, aa += dx1, bb += dx2) {
        if (aa < -0.00001 || bb < -0.00001 || aa + bb > 1.00001) continue;
        let z = l + aa * (c - l) + bb * (q - l);
        if (z < depth[o]) continue;
        depth[o] = z;
        let n = o * 4;
        if (land) {
          let j0 = Math.imul(o ^ (o >>> 12), 0x7feb352d);
          j0 = Math.imul(j0 ^ (j0 >>> 15), 0x846ca68b);
          let n0 = (((j0 ^ (j0 >>> 16)) & 255) - 128) * (cam === 1 ? 0.076 : 0.049);
          data[n] = red * 0.36 + 163 * (aa * A[3] + bb * B[3] + (1 - aa - bb) * C[3]) + n0;
          data[n + 1] = green * 0.36 + 163 * (aa * A[4] + bb * B[4] + (1 - aa - bb) * C[4]) + n0;
          data[n + 2] = blue * 0.36 + 163 * (aa * A[5] + bb * B[5] + (1 - aa - bb) * C[5]) + n0;
        } else {
          let k = cam === 1 ? 0.05 : cam === 2 ? 0.028 : 0,
            noise = k ? (((Math.imul(o ^ (o >>> 11), 1580030173) >>> 19) & 255) - 128) * k : 0;
          data[n] = red + noise;
          data[n + 1] = green + noise;
          data[n + 2] = blue + noise;
        }
        data[n + 3] = 255;
      }
    }
  }
  function clipPoint(a, b) {
    let t = (0.12 - a[2]) / (b[2] - a[2]);
    return a.map((v, i) => mix(v, b[i], t));
  }
  function clipped(ar, i) {
    let L = [];
    for (let j = i; j < i + 18; j += 6) {
      let x = ar[j],
        y = ar[j + 1],
        z = ar[j + 2];
      L.push([
        x * r[0] + y * r[1] + z * r[2] - ex,
        x * u[0] + y * u[1] + z * u[2] - ey,
        x * f[0] + y * f[1] + z * f[2] - ez,
        ar[j + 3],
        ar[j + 4],
        ar[j + 5],
      ]);
    }
    let o = [];
    for (let j = 0; j < 3; j++) {
      let a = L[j],
        b = L[(j + 1) % 3];
      if (a[2] >= 0.12) o.push(a);
      if (a[2] >= 0.12 != b[2] >= 0.12) o.push(clipPoint(a, b));
    }
    o = o.map((a) => [w / 2 + (a[0] * F) / a[2], h / 2 - (a[1] * F) / a[2], 1 / a[2], a[3], a[4], a[5]]);
    for (let j = 2; j < o.length; j++) raster(o[0], o[j - 1], o[j]);
  }
  for (let m of items) {
    land = /^(Hill|Bench|Canopy|Portal retaining|Approach|Landscape)/.test(m.id);
    let ar = m.f;
    for (let i = 0; i < ar.length; i += 18) {
      let a = project(ar, i),
        b = project(ar, i + 6),
        c = project(ar, i + 12);
      if (a[2] > 0.0 && b[2] > 0.0 && c[2] > 0.0 && Math.max(a[2], b[2], c[2]) < 8.33) raster(a, b, c);
      else if (Math.max(a[2], b[2], c[2]) > 0) clipped(ar, i);
    }
  }
  if (!hold) soft.putImageData(frame, 0, 0);
}
// A depth-buffer cache keeps the fixed ridge, road and service galleries in place during a cut.
let staticRaster = null;
function renderSoftware(c, items) {
  if (cam !== 0 || spin || pointers.size || busy || detached || c.w * c.h > 4600000) {
    staticRaster = null;
    swDraw(c, items);
    return;
  }
  let key = [c.w, c.h, c.F, ...c.eye, ...c.f].join('/');
  let moves = (m) => /^(Hill |Bench |Patrol |Cut surface)| cap$/.test(m.id);
  if (!staticRaster || staticRaster.key !== key) {
    swDraw(
      c,
      items.filter((m) => !moves(m)),
      null,
      true,
    );
    staticRaster = { key, data: frame.data.slice(), z: depth.slice() };
  }
  swDraw(c, items.filter(moves), staticRaster);
}

let bg = newC(1, 1);
bg.className = 'wall';
$('space').insertBefore(bg, surf);
const bx = bg.getContext('2d');
function draw3() {
  if (!in3) return;
  initModel();
  shiftUnit(robotM);
  let pix = gl
      ? Math.min(2, Math.max(1.25, dpr))
      : spin || playing || sweep || busy || pointers.size || !media.paused
        ? Math.min(1, 1350 / Math.max(W, H))
        : Math.min(2, 2420 / Math.max(W, H)),
    w = Math.round(W * pix),
    h = Math.round(H * pix);
  if (surf.width !== w || surf.height !== h) {
    surf.width = w;
    surf.height = h;
    if (soft) {
      soft.canvas.width = w;
      soft.canvas.height = h;
    }
    bg.width = w;
    bg.height = h;
  }
  let c = camera(),
    items = visibleMeshes(),
    { r, u, f, eye, F } = c;
  updatePin(c);
  if (gl) {
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.uniform2f(uniforms.mag, (2 * F) / w, (2 * F) / h);
    gl.uniform1f(uniforms.interior, cam === 2 ? 1 : 0);
    for (let n of ['eye', 'r', 'u', 'f']) gl.uniform3fv(uniforms[n], c[n]);
    for (let m of items) {
      gl.uniform1f(uniforms.exterior, /^(Hill|Bench|Landscape|Canopy)/.test(m.id) ? 1 : 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, m.vbo);
      gl.vertexAttribPointer(uniforms.pos, 3, gl.FLOAT, false, 24, 0);
      gl.vertexAttribPointer(uniforms.col, 3, gl.FLOAT, false, 24, 12);
      gl.drawArrays(gl.TRIANGLES, 0, m.f.length / 6);
    }
  } else renderSoftware(c, items);
  bx.clearRect(0, 0, w, h);
  if (cam === 2) {
    let g = bx.createRadialGradient(w * 0.5, h * 0.5, 0, w * 0.5, h * 0.5, w);
    g.addColorStop(0, '#c6eafa');
    g.addColorStop(0.3, '#34658f');
    g.addColorStop(1, '#163650');
    bx.fillStyle = g;
    bx.fillRect(0, 0, w, h);
    return;
  }
  function xy(x, y, z) {
    let p = [x - eye[0], y - eye[1], z - eye[2]],
      d = dot(p, f);
    if (d < 0.12) return null;
    return [w / 2 + (F * dot(p, r)) / d, h / 2 - (F * dot(p, u)) / d];
  }
  function gridline(x, z, dx, dz) {
    let a = xy(x, detached ? -1.8 : -14, z),
      b = xy(x + dx, detached ? -1.8 : -14, z + dz);
    if (a && b) {
      bx.moveTo(...a);
      bx.lineTo(...b);
    }
  }
  if (cam === 1) {
    let g = bx.createLinearGradient(0, 0, 0, h);
    g.addColorStop(0, '#517695');
    g.addColorStop(0.55, '#aec8d1');
    g.addColorStop(1, '#1a3851');
    bx.fillStyle = g;
    bx.fillRect(0, 0, w, h);
    return;
  }
  let spacing = detached ? 8 : 12,
    orig = 0;
  for (let layer = 0; layer < 2; layer++) {
    bx.beginPath();
    for (let i = -40; i <= 40; i++) {
      if ((i % 5 == 0) !== !!layer) continue;
      for (let k = -40; k < 40; k += 4) {
        gridline(orig + spacing * i, spacing * k, 0, 4 * spacing);
        gridline(orig + spacing * k, spacing * i, 4 * spacing, 0);
      }
    }
    bx.strokeStyle = layer ? '#489cc940' : '#5a9bc421';
    bx.lineWidth = layer ? 1.2 : 0.84;
    bx.stroke();
  }
  if (!detached) {
    let ring = [
      [-140, -45],
      [-130, -63],
      [130, -56],
      [140, -38],
      [140, 43],
      [130, 54],
      [-130, 46],
      [-140, 34],
    ].map(([x, z]) => xy(x, -12.6, z));
    if (ring.every(Boolean)) {
      bx.save();
      bx.shadowColor = '#2dc3d672';
      bx.shadowBlur = 30 * pix;
      bx.beginPath();
      for (let v of ring) bx.lineTo(...v);
      bx.closePath();
      bx.fillStyle = '#07172b';
      bx.fill();
      bx.strokeStyle = '#43b8bc96';
      bx.lineWidth = pix;
      bx.stroke();
      bx.restore();
    }
    return;
  }
  let p = xy(orig, 0, 0),
    shadow = [xy(-100, -1.9, -16), xy(100, -1.9, -16), xy(100, -1.9, 16), xy(-100, -1.9, 16)];
  if (shadow.every(Boolean)) {
    bx.save();
    bx.shadowColor = '#1aaaff94';
    bx.shadowBlur = 26 * pix;
    bx.beginPath();
    for (let pt of shadow) bx.lineTo(...pt);
    bx.closePath();
    bx.fillStyle = '#071c2ffd';
    bx.fill();
    bx.strokeStyle = '#3bdae299';
    bx.lineWidth = 1.5;
    bx.stroke();
    bx.restore();
  }
}
function tuneCam(i) {
  stopCut();
  detached = false;
  if (i === 0) setBands(136);
  follow = false;
  cam = i;
  zoom = 1;
  spin = false;
  playing = false;
  pan = 0;
  look = 0.027;
  playPos = 0;
  tilt = i === 1 ? 0.115 : viewParams()[1];
  yaw = i === 1 ? 1.46 : viewParams()[0];
  ui3();
  draw3();
}
function ui3() {
  shellUI();
  $('sceneActions').classList.toggle('interior', cam === 2);
  Q('[data-cam]').forEach((b) => {
    b.classList.toggle('chosen', +b.dataset.cam === cam);
    b.setAttribute('aria-pressed', String(+b.dataset.cam === cam));
  });
  $('insideCtl').hidden = cam !== 2 || !in3;
  $('mode').hidden = in3 && cam === 2;
  $('rotate').disabled = cam === 2;
  $('rotate').innerHTML = icon(spin ? 'pause' : 'spin') + (spin ? '停止' : '环绕');
  $('rotate').classList.toggle('chosen', spin);
  $('cut').classList.toggle('current', cutaway);
  $('solid').classList.toggle('current', !cutaway);
  $('guide').innerHTML = icon('mouse') + (cam === 2 ? '拖动环视 · 滑杆控制位置' : '拖动旋转 · 滚轮缩放');
  $('play').innerHTML = icon(playing ? 'pause' : 'play') + (playing ? '暂停' : '前进');
  $('travel').textContent = Math.round(playPos) + '%';
  $('progress').value = playPos;
}
function animate3(t) {
  let delta = Math.min(70, t - lastT);
  lastT = t;
  if (!in3 || (!spin && !playing)) {
    loopId = null;
    if (in3) draw3();
    return;
  }
  if (spin) yaw += delta * 0.00024;
  if (playing) {
    playPos = clamp(playPos + delta * 0.0036, 0, 100);
    $('progress').value = playPos;
    $('travel').textContent = Math.round(playPos) + '%';
    if (playPos >= 100) {
      playing = false;
      ui3();
    }
  }
  draw3();
  loopId = requestAnimationFrame(animate3);
}
function goMotion() {
  if (!loopId) {
    lastT = performance.now();
    loopId = requestAnimationFrame(animate3);
  }
}
$('rotate').onclick = () => {
  if (cam === 2) return;
  if (cam === 1) tuneCam(0);
  spin = !spin;
  ui3();
  goMotion();
};
$('play').onclick = () => {
  follow = false;
  if (playPos >= 100) playPos = 0;
  playing = !playing;
  ui3();
  goMotion();
};
$('progress').oninput = (e) => {
  follow = false;
  playPos = +e.target.value;
  playing = false;
  ui3();
  draw3();
};
Q('[data-cam]').forEach((b) => (b.onclick = () => tuneCam(+b.dataset.cam)));
$('solid').onclick = $('cut').onclick = (e) => {
  cutaway = e.currentTarget.id === 'cut';
  ui3();
  draw3();
};
