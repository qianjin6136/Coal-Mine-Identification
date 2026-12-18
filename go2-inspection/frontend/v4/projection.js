'use strict';

function viewParams() {
  if (!detached)
    return portrait
      ? [1.31, 0.68]
      : narrow || focused
        ? [0.77, 0.54]
        : [
            clamp(0.96 - (W / H - 1.4) * 0.31, 0.6, 1.03),
            clamp(0.586 - (W / H - 1.4) * 0.16, 0.42, 0.62),
          ];
  let m = portrait
    ? [1.39, 0.68]
    : narrow || focused
      ? [0.92, 0.45]
      : [clamp(1.15 - (W / H - 1.4) * 0.28, 0.84, 1.18), clamp(0.54 - (W / H - 1.4) * 0.19, 0.32, 0.57)];
  return m;
}
function calcFrame(w, h, F, r, u, f, mid) {
  let halfW =
      (narrow || focused
        ? 0.46
        : clamp(0.5 - (Math.min(398, Math.max(255, W * 0.2165)) + 0.03 * W) / W, 0.2, 0.42)) * w,
    halfH =
      (narrow
        ? portrait
          ? 0.245
          : 0.275
        : clamp(0.5 - Math.max(182, Math.min(252, H * 0.224)) / H, 0.205, 0.365)) * h,
    dist = 1;
  for (let x of [-99, 99])
    for (let y of [-1.7, 9])
      for (let z of [-16, 16]) {
        let q = [x - mid[0], y - mid[1], z];
        dist = Math.max(
          dist,
          (Math.abs(dot(q, r)) * F) / halfW - dot(q, f),
          (Math.abs(dot(q, u)) * F) / halfH - dot(q, f),
        );
      }
  if (!detached) {
    let near = portrait ? 0.96 : 1;
    for (let x of [-127, 127])
      for (let y of [-6, 18])
        for (let z of [-28, 27]) {
          let q = [x - mid[0], y - mid[1], z - mid[2]];
          dist = Math.max(
            dist,
            (Math.abs(dot(q, r)) * F) / (halfW * 1.05) - dot(q, f),
            (Math.abs(dot(q, u)) * F) / (halfH * 1.05) - dot(q, f),
          );
        }
    dist *= near * (portrait ? 1.085 : 1.07);
    // Fit the clipped terrain corners above the floating controls.
    for (let [x, z] of [
      [-140, -48],
      [-130, -67],
      [-140, 32],
      [-130, 43],
      [130, 57],
      [140, 43],
      [140, -39],
      [130, -54],
    ]) {
      for (let y of [-12, 7]) {
        let q = [x - mid[0], y - mid[1], z - mid[2]],
          avail = (portrait ? 0.467 : narrow || focused ? 0.479 : halfW / w - 0.004) * w;
        let tall =
          h *
          (portrait
            ? 0.237
            : clamp(0.5 - ((H <= 800 ? 170 : Math.min(252, H * 0.224)) + 7) / H, 0.184, 0.358));
        dist = Math.max(
          dist,
          (Math.abs(dot(q, r)) * F) / avail - dot(q, f),
          (Math.abs(dot(q, u)) * F) / tall - dot(q, f),
        );
      }
    }
    return dist;
  }
  return dist * 1.035;
}
function syncPin() {
  let e = events[0],
    closed = e.stage === 3;
  $('targetPin').className = cls(e);
  $('pinTip').innerHTML = icon('crack') + (closed ? '已闭环' : '疑似裂缝') + ' · 112 m';
  $('locate').textContent = '定位裂缝';
  $('process').textContent = '事件详情';
}
function updatePin(c) {
  trackingCam = c;
  let all = cam === 0 && cutaway,
    openM = cutX() + 87.5;
  function pos(pt) {
    let q = pt.map((val, i) => val - c.eye[i]),
      d = dot(q, c.f);
    return [W * (0.5 + (dot(q, c.r) * c.F) / (d * c.w)), H * (0.5 - (dot(q, c.u) * c.F) / (d * c.h)), d];
  }
  let limit = narrow || focused ? 0 : Math.min(398, Math.max(255, W * 0.2165)) + 0.015 * W;
  function place(id, pt, visible, half, above = false) {
    let [x, y, d] = pos(pt),
      element = $(id);
    element.hidden =
      !visible ||
      d < 0.3 ||
      x < limit + half ||
      x > W - limit - half ||
      y < (above ? 155 : 90) ||
      y > H - (above ? 95 : 190);
    element.style.left = x + 'px';
    element.style.top = y + 'px';
  }
  $('scenePins').classList.toggle('inside', cam === 2);
  place(
    'targetPin',
    [24.5, 1.85, 2.58],
    layers.fault && ((all && openM >= 112) || (cam === 2 && sceneTarget === 'fault')),
    portrait ? 56 : 84,
    true,
  );
  $('spatial').classList.toggle('hasRobotView', cam === 2);
  place(
    'botMark',
    [robotM - 87.5, cam === 2 ? 1.45 : 1.25, 12.26],
    layers.robot && ((all && openM >= robotM) || (cam === 2 && sceneTarget === 'robot')),
    portrait ? 54 : 74,
  );
  place('archiveMark', [-34.5, 1.67, -12.6], all && openM >= 53 && layers.past, 66);
  place('envMark', [-41.5, 1.7, 10.7], all && openM >= 46 && layers.env, 65);
  place(
    'facilityMark',
    [digital[facility][3] - 87.5, 4.8, 7],
    all && openM >= digital[facility][3] && layers.device,
    61,
  );
  // Offset optional labels only. Their anchor points stay on the model.
  let boxes = [],
    extras = ['archiveMark', 'envMark', 'facilityMark'];
  if (all && extras.some((id) => !$(id).hidden)) {
    const center = (el) => [parseFloat(el.style.left), parseFloat(el.style.top)];
    for (let id of ['targetPin', 'botMark', ...extras]) {
      let el = $(id);
      if (el.hidden) continue;
      let [x, y] = center(el);
      boxes.push([x - 13, y - 13, x + 13, y + 13]);
      if (id === 'targetPin') boxes.push([x - 88, y - 93, x + 88, y - 42]);
      if (id === 'botMark') boxes.push([x - 82, y + 45, x + 82, y + 91]);
    }
    for (let id of extras) {
      let el = $(id);
      if (el.hidden) continue;
      let [x, y] = center(el);
      el.classList.add('secondaryPin');
      el.classList.remove('dotOnly');
      let hw = el.querySelector('span').offsetWidth / 2 + 4,
        dx = 0,
        dy = 30,
        placed = false;
      solve: for (let h of [30, -70, 66, -106, 103, -143])
        for (let move of [0, -hw + 8, hw - 8, -hw - 23, hw + 23, -hw - 52, hw + 52]) {
          let box = [x + move - hw, y + h - 3, x + move + hw, y + h + 38];
          if (
            box[0] < limit + 2 ||
            box[2] > W - limit - 2 ||
            box[1] < Math.max(163, H * 0.206) ||
            box[3] > H - (narrow ? 206 : Math.min(248, Math.max(170, H * 0.237))) ||
            boxes.some((b) => b[0] < box[2] && b[2] > box[0] && b[1] < box[3] && b[3] > box[1])
          )
            continue;
          dx = move;
          dy = h;
          placed = true;
          boxes.push(box);
          break solve;
        }
      el.classList.toggle('dotOnly', !placed);
      el.title = el.querySelector('span').textContent;
      el.setAttribute('aria-label', el.title);
      el.style.setProperty('--dx', dx + 'px');
      el.style.setProperty('--dy', dy + 'px');
      el.style.setProperty('--angle', Math.atan2(-dx, dy + 16) + 'rad');
      el.style.setProperty('--length', Math.hypot(dx, dy + 16) + 'px');
    }
  }
  let tr = $('tracking');
  tr.style.display = all && layers.route ? 'block' : 'none';
  if (all && layers.route) {
    let pts = [-87.5, Math.min(robotM, openM) - 87.5, openedBands === 136 ? 87.5 : cutX()].map((x) =>
      pos([x, 0.64, 11.96]).slice(0, 2).join(' '),
    );
    $('pathDone').setAttribute('d', 'M' + pts[0] + ' L' + pts[1]);
    $('pathLeft').setAttribute('d', 'M' + pts[1] + ' L' + pts[2]);
  }
  let m = clamp(playPos * 1.8 - 3.5, 0, 175);
  let slicing = all && openedBands < 136;
  $('carat').hidden = cam !== 2 && !slicing;
  $('carat').style.left = (100 * (slicing ? openM : m)) / 175 + '%';
  $('chainSlider').value = m;
  $('selInfo').textContent =
    cam === 2
      ? '镜头 · 右洞 ' + Math.round(m) + ' m'
      : slicing
        ? '切面 ' + Math.round(openM) + ' m'
        : '全长约 175 m';
}
function locate3() {
  if (!in3 || busy) return;
  let robo = sceneTarget === 'robot';
  follow = false;
  spin = playing = false;
  cam = 2;
  pan = robo ? 0.42 : -0.76;
  look = robo ? 0.09 : -0.025;
  zoom = 1;
  playPos = (robo ? robotM - 3.4 : 108.7) / 1.8;
  syncPin();
  ui3();
  draw3();
  if (!reduce)
    $('space').animate(
      [
        { filter: 'brightness(.58)', transform: 'scale(.94)' },
        { filter: 'brightness(1)', transform: 'scale(1)' },
      ],
      { duration: 420, easing: 'ease-out' },
    );
}
$('targetPin').onclick = () => (cam === 0 ? chooseFault(true) : details(0));
$('process').onclick = () => details(0);
$('locate').onclick = () => chooseFault(true);
$('ticks').innerHTML = Array.from(
  { length: 8 },
  (_, i) =>
    '<span style="left:' +
    (i * 100) / 7 +
    '%">' +
    (i === 0 ? '入口' : i === 7 ? '出口' : i * 25) +
    '</span>',
).join('');
$('chainSlider').oninput = (e) => {
  if (busy) return;
  follow = false;
  spin = playing = false;
  cam = 2;
  zoom = 1;
  pan = 0;
  look = 0.027;
  playPos = (+e.target.value + 3.5) / 1.8;
  ui3();
  draw3();
  paintVideo();
};
