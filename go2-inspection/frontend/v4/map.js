'use strict';
const $ = (s) => document.getElementById(s),
  Q = (s) => document.querySelectorAll(s),
  pi = Math.PI,
  clamp = (v, a, b) => Math.min(b, Math.max(a, v)),
  mix = (a, b, t) => a + (b - a) * t,
  rand = (seed) => () => (seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296;
const icons = {
  mount: 'M2 19L9.5 5l4.1 7L16 8l6 11zM7 10l2 1 2-1',
  cam: 'M2 5h13v14H2zM15 10l7-4v12l-7-4',
  shot: 'M3 7h5l2-3h4l2 3h5v13H3zM12 10a3.6 3.6 0 1 0 .01 0',
  wave: 'M2 13h4l3-8 5 14 3-9 2 3h3',
  temp: 'M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0M12 9v9M18 5h3M18 9h2',
  power: 'M8 3v6m8-6v6M5 9h14v3a7 7 0 0 1-14 0zM12 19v3',
  exitWay: 'M12 5V3H3v18h9v-2M8 12h13M16 7l5 5-5 5',
  time: 'M12 3a9 9 0 1 0 .01 0M12 7v6l4 2',
  beam: 'M3 20l12-12 3 3L6 23zM17 2v4M15 4h4M5 6v6M2 9h6M19 15v6M16 18h6',
  shield: 'M12 2l8 4v6c0 5-4 8-8 10-4-2-8-5-8-10V6zM9 12l2 2 4-5',
  nodes: 'M12 3a3 3 0 1 0 .01 0M5 15a3 3 0 1 0 .01 0M19 15a3 3 0 1 0 .01 0M10 9l-4 6M14 9l4 6M8 18h8',
  save: 'M3 5v16h18V7l-4-4H3zM7 3v6h9V3M7 21v-8h10v8',
  scan: 'M3 8V4h5M16 4h5v4M21 16v4h-5M8 20H3v-4M3 12h18M8 8h8M8 16h8',
  alarm: 'M5 16v-5a7 7 0 0 1 14 0v5l2 2H3zM10 21h4M12 2v2M12 8v3M12 14v.2',
  chart: 'M3 3v18h18M6 14l5-5 4 3 6-7M6 17h3M12 16h3M18 13h3',
  bot: 'M3 8h18v6H3zM7 11h1M16 11h1M12 8V4h3M7 14l1 3-3 2M17 14l-1 3 3 2M5 17a2 2 0 1 0 .01 0M19 17a2 2 0 1 0 .01 0M9 5H6',
  wide: 'M3 4h18v16H3zM7 4v16M17 4v16',
  plain: 'M3 4h18v16H3zM7 8h10M7 12h6',
  crack: 'M3 3h18v18H3zM15 3l-5 7 5 2-6 9M10 10l-4-2',
  light: 'M9 17v-2a7 7 0 1 1 6 0v2zM9 21h6M12 17v-5M10 10l2 2 2-2',
  water: 'M12 2C10 6 5 11 5 15a7 7 0 0 0 14 0c0-4-5-9-7-13zM8 15q0 3 3 3',
  file: 'M5 3h10l4 4v14H5zM15 3v5h4M9 12h6M9 16h5',
  check: 'M3 13l6 6L21 5',
  pin: 'M12 22s7-8 7-13a7 7 0 0 0-14 0c0 5 7 13 7 13zM12 6a3 3 0 1 0 .01 0',
  box: 'M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10',
  cut: 'M4 16v-5a8 8 0 0116 0v5M2 16h20M5 20h14M12 4v8',
  layers: 'M3 7l9-5 9 5-9 5zM3 12l9 5 9-5M3 17l9 5 9-5',
  route: 'M5 8a2.5 2.5 0 1 0-.01 0M19 21a2.5 2.5 0 1 0-.01 0M5 8v1q0 3 3 3h8q3 0 3 3v1M17 3h4v4h-4z',
  map: 'M3 5l6-2 6 3 6-2v15l-6 2-6-3-6 2zM9 3v15M15 6v15',
  full: 'M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6',
  exit: 'M9 3v6H3M15 3v6h6M3 15h6v6M15 21v-6h6',
  i: 'M12 21a9 9 0 1 0-.01 0M12 11v5M12 7.5v.2',
  plus: 'M5 12h14M12 5v14',
  minus: 'M5 12h14',
  focus: 'M3 9V4h5M16 4h5v5M21 15v5h-5M8 20H3v-5M12 16a4 4 0 1 0-.01 0',
  tunnel: 'M2 19v-7a10 10 0 0 1 20 0v7h-3v-7a7 7 0 0 0-14 0v7zM10 13l-2 7M14 13l2 7',
  road: 'M9 3 3 21M15 3l6 18M12 5v2m0 4v2m0 4v3',
  spin: 'M6 8C1 9-1 15 7 17c5 2 15 0 15-5 0-3-4-5-11-5M14 4l-3 3 3 3M11 13h2',
  close: 'M5 5l14 14M5 19 19 5',
  play: 'M6 4v16l13-8z',
  pause: 'M8 4v16M16 4v16',
  mouse: 'M5 10v5a7 7 0 0014 0V9a7 7 0 00-14 0zM12 6v5',
};
const icon = (id) => '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + icons[id] + '"/></svg>';
Q('[data-icon]').forEach((e) => (e.innerHTML = icon(e.dataset.icon) + e.innerHTML));
let reduce = matchMedia('(prefers-reduced-motion:reduce)').matches;
function note(s, d = 2900) {
  $('toast').textContent = s;
  $('toast').classList.add('up');
  clearTimeout(note.t);
  note.t = setTimeout(() => $('toast').classList.remove('up'), d);
}
function clock() {
  $('clock').textContent = new Date().toLocaleTimeString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour12: false,
  });
}
clock();
setInterval(clock, 1000);
$('terrainInfo').onclick = $('about').onclick = $('source').onclick = () => $('refs').showModal();
$('close').onclick = $('close2').onclick = () => $('refs').close();
$('refs').onclick = (e) => {
  if (
    e.target === $('refs') &&
    (e.clientX < e.target.getBoundingClientRect().left ||
      e.clientX > e.target.getBoundingClientRect().right)
  )
    e.target.close();
};
$('full').onclick = async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await $('app').requestFullscreen();
  } catch (e) {
    note('当前浏览器限制全屏，可使用浏览器全屏功能');
  }
};
document.addEventListener('fullscreenchange', () => {
  $('full').innerHTML = icon(document.fullscreenElement ? 'exit' : 'full');
  $('full').title = document.fullscreenElement ? '退出全屏' : '全屏';
});
const tunnels = ['仙人溪 1 号隧道', '仙人溪 2 号隧道', '碴盐山隧道', '木鱼槽隧道', '天柱山隧道'];
const coords = [
  [1127, 543],
  [1016, 498],
  [875, 386],
  [748, 341],
  [596, 336],
];
const line = [
  [1432, 693],
  [1411, 677],
  [1406, 657],
  [1392, 647],
  [1377, 624],
  [1355, 600],
  [1338, 585],
  [1304, 574],
  [1291, 561],
  [1266, 557],
  [1220, 555],
  [1192, 546],
  [1141, 544],
  coords[0],
  [1113, 542],
  [1101, 536],
  [1068, 533],
  [1044, 524],
  [1026, 506],
  coords[1],
  [976, 465],
  [958, 443],
  [954, 423],
  [944, 411],
  [919, 399],
  coords[2],
  [863, 380],
  [847, 371],
  [832, 354],
  [805, 347],
  coords[3],
  [708, 336],
  [680, 339],
  [651, 333],
  [619, 333],
  coords[4],
  [563, 340],
  [546, 336],
  [527, 340],
  [506, 338],
  [493, 331],
  [470, 327],
  [451, 328],
  [433, 335],
  [396, 340],
  [373, 338],
  [357, 345],
  [342, 359],
  [329, 380],
  [310, 392],
  [288, 396],
  [267, 409],
  [256, 422],
  [236, 435],
  [203, 441],
  [185, 445],
  [170, 457],
];
let W,
  H,
  dpr,
  baseS,
  theta,
  portrait,
  busy = false,
  in3 = false,
  pick = 0,
  anim = 0,
  geo = null,
  network = false,
  ac,
  view = { s: 1, x: 0, y: 0 },
  saved = { ...view };
const canvas = $('map'),
  ctx = canvas.getContext('2d'),
  newC = (w, h) => {
    let c = document.createElement('canvas');
    c.width = w;
    c.height = h;
    return c;
  },
  marks = tunnels.map((t, i) => {
    const p = document.createElement('div');
    p.className = 'pos';
    p.innerHTML =
      '<button class="pin ' +
      ([0, 2, 4].includes(i) ? 'below ' : '') +
      (i == 0 ? 'available' : '') +
      '" aria-label="' +
      t +
      (i ? '，定位' : '，进入三维场景') +
      '"><span class="disk">' +
      icon('tunnel') +
      '</span><span class="tag">' +
      t +
      (!i ? '<kbd>3D</kbd>' : '') +
      '</span></button>';
    $('poi').appendChild(p);
    p.firstElementChild.onclick = () => choose(i);
    return p;
  });
const rawPts = () => (network ? geo.pts : coords);
function proj([x, y], v = view) {
  let c = Math.cos(theta),
    s = Math.sin(theta),
    z = v.s * baseS;
  x -= xAnchor;
  y -= yCentre;
  return [W * 0.5 + v.x + z * (x * c - y * s), H * yAnchor + v.y + z * (y * c + x * s)];
}
function rpath(pts) {
  let p = new Path2D();
  p.moveTo(...pts[0]);
  for (let i = 1; i < pts.length; i++) {
    let a = pts[i - 2] || pts[i - 1],
      b = pts[i - 1],
      c = pts[i],
      d = pts[i + 1] || c;
    p.bezierCurveTo(
      b[0] + (c[0] - a[0]) / 6,
      b[1] + (c[1] - a[1]) / 6,
      c[0] - (d[0] - b[0]) / 6,
      c[1] - (d[1] - b[1]) / 6,
      ...c,
    );
  }
  return p;
}
function stroke(cx, p, col, w, blur = 0) {
  cx.lineWidth = w;
  cx.strokeStyle = col;
  cx.shadowBlur = blur;
  if (blur) cx.shadowColor = col;
  cx.stroke(p);
  cx.shadowBlur = 0;
}
const deck = newC(2700, 1960),
  g = deck.getContext('2d'),
  offx = 550,
  offy = 530;
function terrain() {
  let rnd = rand(9741),
    grid = Float32Array.from({ length: 65536 }, rnd);
  function n(x, y) {
    let ix = Math.floor(x),
      iy = Math.floor(y),
      a = (iy * 256 + ix) & 65535,
      dx = x - ix,
      dy = y - iy;
    dx *= dx * (3 - 2 * dx);
    dy *= dy * (3 - 2 * dy);
    return mix(
      mix(grid[a], grid[(a + 1) & 65535], dx),
      mix(grid[(a + 256) & 65535], grid[(a + 257) & 65535], dx),
      dy,
    );
  }
  const sw = 1350,
    sh = 980,
    sheet = newC(sw, sh),
    c = sheet.getContext('2d'),
    D = c.createImageData(sw, sh),
    z = new Float32Array(sw * sh);
  for (let j = 0; j < sh; j++)
    for (let i = 0; i < sw; i++) {
      let x = i / 99,
        y = j / 80,
        a = x + 1.6 * n(x * 0.9, y),
        b = y + 1.23 * n(x + 6, y * 0.9),
        h = 0,
        k = 0.55;
      for (let f = 0; f < 7; f++) {
        h += k * (1 - Math.abs(0.5 - n(a, b)) * 2);
        k *= 0.515;
        let xx = a;
        a = a * 1.65 + b * 1.27 + 74;
        b = b * 1.65 - xx * 1.27 + 84;
      }
      z[i + j * sw] = h;
    }
  for (let j = 0; j < sh; j++)
    for (let i = 0; i < sw; i++) {
      let a = i + j * sw,
        h = z[a],
        diff = (z[a - 1] || h) - (z[a + 1] || h) + (z[a - sw] || h) - (z[a + sw] || h),
        br = clamp(diff * 128, -11, 23) + h * 11 + rnd() * 3;
      D.data.set([7 + br * 0.47, 19 + br * 0.99, 35 + br * 1.55, 255], a * 4);
    }
  c.putImageData(D, 0, 0);
  g.drawImage(sheet, 0, 0, 2700, 1960);
  g.lineCap = 'round';
  g.lineJoin = 'round';
  let cx = 0;
  for (let j = 1; j < sh - 2; j += 2) {
    g.beginPath();
    for (let i = 1; i < sw - 2; i += 2) {
      let a = i + j * sw,
        k = [z[a], z[a + 2], z[a + sw * 2 + 2], z[a + sw * 2]],
        min = Math.min(...k),
        max = Math.max(...k);
      for (let v = Math.ceil(min * 15) / 15; v < max; v += 1 / 15) {
        cx = 0;
        for (let l = 0; l < 4; l++) {
          let u = k[l],
            f = k[(l + 1) % 4];
          if (u >= v != f >= v) {
            let r = (v - u) / (f - u),
              x = 2 * i + 4 * [r, 1, 1 - r, 0][l],
              y = 2 * j + 4 * [0, r, 1, 1 - r][l];
            if (cx++ % 2) g.lineTo(x, y);
            else g.moveTo(x, y);
          }
        }
      }
    }
    g.lineWidth = 0.8;
    g.strokeStyle = '#5a91ba30';
    g.stroke();
  }
  g.translate(offx, offy);
  function town(x, y, w, h, angle) {
    g.save();
    g.translate(x, y);
    g.rotate(angle);
    const p = new Path2D();
    for (let j = -h; j < h; j += 14) {
      for (let i = -w; i < w; i += 21) {
        if ((i / w) ** 2 + (j / h) ** 2 + rnd() * 0.23 > 1) continue;
        g.fillStyle = rnd() < 0.35 ? '#375571bd' : '#274565b9';
        g.fillRect(i + 2, j + 2, 17, 10);
        p.moveTo(i, j);
        p.lineTo(i + 21, j);
        p.moveTo(i, j);
        p.lineTo(i, j + 14);
      }
    }
    stroke(g, p, '#52759677', 1.3);
    g.restore();
  }
  town(1472, 614, 157, 108, -0.53);
  town(1565, 811, 180, 315, -0.49);
  town(1444, 480, 104, 65, -0.9);
  town(220, 423, 65, 45, -0.6);
  town(325, 368, 36, 27, 0.25);
  town(463, 340, 53, 32, -0.27);
  town(121, 385, 55, 34, -0.7);
  town(182, 520, 41, 80, 0.35);
  town(1149, 895, 121, 79, 0.32);
  function wind(a, d, k) {
    if (k <= 0) return [a];
    let x = (a[0] + d[0]) / 2 + (rnd() - 0.5) * k * 7,
      y = (a[1] + d[1]) / 2 + (rnd() - 0.5) * k * 7,
      m = [x, y];
    return [...wind(a, m, k - 1), ...wind(m, d, k - 1)];
  }
  for (let a = 0; a < 44; a++) {
    let x = rnd() * 2210 - 250,
      y = rnd() * 1460 - 250,
      f = [x, y],
      l = [x + rnd() * 540 - 270, y + rnd() * 410 - 205];
    stroke(g, rpath(wind(f, l, 5).concat([l])), '#48648558', 1.2);
  }
  function river(arr, w) {
    let p = rpath(arr);
    stroke(g, p, '#051729', w + 6);
    stroke(g, p, '#33709a', w + 2);
    stroke(g, p, '#164669', w);
    if (w > 14) {
      stroke(g, p, '#1d5a85', w - 7);
      stroke(g, p, '#1b537d', w * 0.66);
      stroke(g, p, '#1c5783', w * 0.44);
    }
  }
  const yangzi = [
    [-135, 347],
    [-37, 460],
    [33, 548],
    [125, 604],
    [181, 630],
    [237, 608],
    [304, 579],
    [343, 546],
    [406, 516],
    [444, 496],
    [479, 492],
    [539, 500],
    [574, 488],
    [623, 453],
    [666, 430],
    [704, 425],
    [733, 446],
    [770, 486],
    [795, 504],
    [848, 520],
    [873, 548],
    [922, 578],
    [954, 614],
    [981, 629],
    [1032, 630],
    [1090, 611],
    [1132, 605],
    [1161, 621],
    [1186, 662],
    [1212, 696],
    [1263, 756],
    [1295, 806],
    [1359, 838],
    [1388, 868],
    [1409, 963],
    [1422, 1103],
  ];
  river(
    [
      [1164, 618],
      [1162, 587],
      [1190, 557],
      [1173, 519],
      [1177, 494],
      [1197, 478],
      [1191, 450],
      [1173, 440],
      [1178, 399],
      [1145, 368],
      [1156, 331],
      [1149, 295],
      [1166, 278],
      [1161, 251],
      [1149, 235],
      [1140, 194],
      [1075, 142],
      [1085, 118],
      [1074, 80],
      [1088, 15],
      [1050, -80],
    ],
    7,
  );
  river(
    [
      [1254, 750],
      [1270, 703],
      [1282, 655],
      [1266, 619],
      [1267, 555],
      [1263, 516],
      [1278, 473],
      [1252, 436],
      [1267, 399],
      [1302, 385],
      [1291, 343],
      [1252, 314],
      [1266, 285],
      [1237, 250],
      [1242, 200],
      [1218, 182],
      [1216, 143],
      [1226, 107],
      [1214, 72],
      [1238, 22],
      [1223, -45],
    ],
    22,
  );
  river(
    [
      [1266, 472],
      [1304, 451],
      [1308, 425],
      [1347, 408],
      [1368, 383],
      [1375, 335],
      [1424, 304],
      [1458, 244],
      [1450, 182],
      [1466, 119],
      [1451, 42],
      [1489, -90],
    ],
    9,
  );
  river(
    [
      [333, 555],
      [305, 524],
      [322, 491],
      [288, 476],
      [302, 439],
      [291, 388],
      [310, 369],
      [279, 341],
      [272, 318],
      [242, 304],
      [256, 271],
      [251, 233],
      [229, 200],
      [242, 155],
      [229, 125],
      [193, 104],
      [151, 23],
    ],
    13,
  );
  river(
    [
      [454, 500],
      [463, 465],
      [484, 435],
      [498, 398],
      [480, 359],
      [472, 322],
      [486, 296],
      [471, 268],
      [451, 249],
      [463, 231],
      [436, 216],
      [433, 184],
      [445, 166],
      [424, 145],
      [383, 116],
      [387, 72],
      [363, 10],
      [355, -90],
    ],
    10,
  );
  river(
    [
      [664, 438],
      [695, 491],
      [701, 551],
      [723, 567],
      [711, 613],
      [744, 627],
      [767, 677],
      [750, 718],
      [731, 712],
      [718, 766],
      [737, 797],
      [721, 810],
      [694, 817],
      [669, 845],
      [614, 861],
      [578, 910],
      [480, 980],
    ],
    6,
  );
  river(
    [
      [1039, 635],
      [1058, 679],
      [1050, 734],
      [1088, 757],
      [1073, 805],
      [1096, 836],
      [1084, 874],
      [1105, 947],
      [1101, 1069],
    ],
    8,
  );
  river(
    [
      [1338, 827],
      [1274, 868],
      [1251, 906],
      [1193, 938],
      [1153, 982],
      [1103, 997],
      [1041, 1033],
    ],
    23,
  );
  river(yangzi, 46);
  function road(a, b = 2, col = '#53759b') {
    let p = rpath(a);
    stroke(g, p, '#091b30ce', b + 2.5);
    stroke(g, p, col, b);
  }
  road(
    [
      [-100, 12],
      [54, 108],
      [118, 159],
      [256, 199],
      [299, 205],
      [437, 135],
      [545, 123],
      [590, 146],
      [716, 148],
      [808, 113],
      [851, 95],
      [928, 144],
      [998, 161],
      [1090, 208],
      [1162, 220],
      [1202, 238],
      [1331, 258],
      [1391, 251],
      [1463, 278],
      [1567, 310],
      [1639, 328],
      [1837, 298],
    ],
    4,
  );
  road(
    [
      [1390, -85],
      [1396, 31],
      [1373, 117],
      [1401, 205],
      [1392, 259],
      [1414, 401],
      [1418, 471],
      [1432, 511],
      [1465, 583],
      [1490, 651],
      [1516, 703],
      [1560, 739],
      [1612, 828],
      [1643, 920],
    ],
    3.5,
  );
  road(
    [
      [160, 458],
      [201, 478],
      [207, 505],
      [189, 552],
      [155, 601],
      [130, 689],
      [101, 782],
      [116, 917],
      [79, 1050],
    ],
    4,
  );
  road(
    [
      [1655, 759],
      [1568, 742],
      [1499, 706],
      [1432, 693],
      [1387, 669],
      [1336, 663],
      [1320, 658],
      [1322, 626],
      [1354, 575],
      [1363, 522],
      [1391, 468],
      [1437, 423],
      [1469, 362],
      [1474, 333],
      [1494, 305],
    ],
    3,
  );
  road(
    [
      [170, 457],
      [121, 511],
      [86, 542],
      [42, 621],
      [15, 703],
      [-20, 850],
    ],
    3,
  );
  road(
    [
      [1376, 904],
      [1284, 895],
      [1187, 903],
      [1147, 885],
      [1108, 889],
      [1046, 921],
      [989, 930],
      [879, 891],
      [811, 823],
      [741, 787],
      [638, 741],
      [565, 748],
      [491, 824],
      [375, 841],
      [284, 812],
      [216, 829],
      [175, 838],
      [128, 839],
      [-65, 800],
    ],
    3,
  );
  road(
    [
      [1426, 697],
      [1350, 691],
      [1301, 708],
      [1256, 681],
      [1247, 630],
      [1202, 600],
      [1193, 570],
      [1144, 558],
      [1097, 577],
      [1062, 584],
      [1042, 562],
      [1006, 573],
      [981, 551],
      [968, 557],
      [940, 545],
      [948, 527],
      [926, 520],
      [934, 486],
      [916, 476],
      [878, 480],
      [858, 468],
      [843, 437],
      [815, 441],
      [797, 414],
      [759, 406],
      [719, 379],
      [682, 377],
      [646, 382],
      [617, 389],
      [572, 391],
      [550, 415],
      [527, 391],
      [501, 394],
      [487, 378],
      [466, 376],
      [454, 356],
      [417, 358],
      [389, 391],
      [368, 391],
      [347, 412],
      [306, 420],
      [304, 439],
      [261, 435],
      [211, 458],
      [175, 461],
    ],
    2.7,
    '#628cb2',
  );
  road(
    [
      [1312, 695],
      [1352, 724],
      [1384, 789],
      [1407, 823],
      [1466, 848],
      [1517, 918],
      [1530, 1042],
    ],
    3,
  );
  road(
    [
      [1425, 688],
      [1465, 670],
      [1526, 646],
      [1553, 621],
      [1629, 558],
      [1711, 532],
    ],
    3.2,
  );
  road(
    [
      [1409, 665],
      [1395, 621],
      [1425, 573],
      [1491, 538],
      [1547, 529],
      [1592, 488],
      [1656, 491],
      [1761, 504],
    ],
    2.4,
  );
  road([
    [440, 340],
    [422, 301],
    [393, 291],
    [403, 276],
    [389, 255],
    [341, 250],
    [321, 226],
    [345, 199],
    [327, 172],
    [342, 130],
    [309, 108],
    [303, 80],
    [331, 52],
    [308, -40],
  ]);
  road(
    [
      [1019, 496],
      [1044, 467],
      [1034, 430],
      [1051, 408],
      [1037, 397],
      [1062, 371],
      [1052, 354],
      [1011, 324],
      [1030, 275],
      [1025, 230],
      [1050, 189],
    ],
    1.5,
  );
  road(
    [
      [1249, 682],
      [1198, 684],
      [1135, 676],
      [1103, 689],
      [1074, 710],
      [1005, 710],
      [966, 734],
      [960, 759],
      [918, 765],
      [866, 815],
      [821, 831],
    ],
    2,
  );
  road(
    [
      [-40, 198],
      [58, 273],
      [105, 346],
      [150, 374],
      [164, 422],
      [170, 457],
      [153, 493],
      [147, 526],
      [123, 535],
      [104, 594],
    ],
    2.5,
  );
  for (let [x, y] of [
    [1418, 471],
    [1392, 259],
    [1491, 651],
    [1428, 689],
    [118, 839],
    [168, 456],
    [337, 186],
  ]) {
    g.beginPath();
    g.ellipse(x, y, 16, 11, 0.66, 0, pi * 2);
    g.lineWidth = 2;
    g.strokeStyle = '#6589ae';
    g.stroke();
  }
  g.strokeStyle = '#92c1ec0b';
  g.lineWidth = 0.8;
  for (let i = -480; i < 2150; i += 80) {
    g.beginPath();
    g.moveTo(i, -530);
    g.lineTo(i, 1430);
    g.stroke();
  }
  for (let j = -500; j < 1430; j += 80) {
    g.beginPath();
    g.moveTo(-550, j);
    g.lineTo(2150, j);
    g.stroke();
  }
}
const labels = [
  [788, 222, '夷  陵  区', 24],
  [735, 680, '西  陵  峡', 23],
  [1490, 475, '小溪塔', 18],
  [1410, 842, '西陵区', 17],
  [364, 595, '长   江', 21, 1],
  [1304, 369, '黄柏河', 14, 1],
  [1170, 355, '下牢溪', 14, 1],
  [665, 511, '三峡人家', 15],
  [1091, 704, '南津关', 16],
  [330, 285, '乐天溪镇', 17],
  [314, 444, '乐天溪大桥', 14],
  [469, 282, '莲沱大桥', 14],
  [1179, 504, '下牢溪大桥', 14],
  [1285, 601, '黄柏河大桥', 14],
  [1028, 368, '龙泉山', 15],
  [560, 161, 'G 42', 13, 2],
  [706, 375, 'G 348', 13, 2],
  [1447, 98, '黄花镇', 17],
  [495, 812, '三斗坪镇', 17],
  [239, 739, '长岭', 16],
  [125, 314, '太平溪镇', 17],
  [808, 43, '雾渡河方向', 14],
  [340, 724, '高家溪', 14],
  [1051, 797, '点军区', 17],
  [525, 596, '石牌', 15],
  [901, 554, '灯影峡', 14],
];
function label(x, y, t, size, col, bold = 500) {
  ctx.save();
  ctx.font = bold + ' ' + size + 'px "Microsoft YaHei","Noto Sans CJK SC",sans-serif';
  ctx.textBaseline = 'middle';
  ctx.textAlign = 'center';
  ctx.lineJoin = 'round';
  ctx.strokeStyle = '#07192cee';
  ctx.lineWidth = 3;
  ctx.strokeText(t, x, y);
  ctx.fillStyle = col;
  ctx.fillText(t, x, y);
  ctx.restore();
}
function route(c, p, fac) {
  stroke(c, p, '#085562', 14 / fac, 14);
  stroke(c, p, '#092940', 11 / fac);
  stroke(c, p, '#19c4c5', 7 / fac, 9);
  stroke(c, p, '#8bffec', 3 / fac);
}
function grid() {
  ctx.save();
  ctx.strokeStyle = '#8cd8ff0c';
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let x = 0; x < W; x += 48) {
    ctx.moveTo(x, 0);
    ctx.lineTo(x, H);
  }
  for (let y = 0; y < H; y += 48) {
    ctx.moveTo(0, y);
    ctx.lineTo(W, y);
  }
  ctx.stroke();
  ctx.restore();
}
function drawMap() {
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.fillStyle = '#0c2138';
  ctx.fillRect(0, 0, W, H);
  ctx.save();
  let [x0, y0] = proj([0, 0]),
    f = baseS * view.s;
  ctx.translate(x0, y0);
  ctx.rotate(theta);
  ctx.scale(f, f);
  if (!network) {
    ctx.save();
    for (let a = -1; a <= 1; a++)
      for (let b = -1; b <= 1; b++) {
        if (!a && !b) continue;
        ctx.save();
        ctx.translate(-offx + (a > 0 ? 5400 : 0), -offy + (b > 0 ? 3920 : 0));
        ctx.scale(a ? -1 : 1, b ? -1 : 1);
        ctx.globalAlpha = 0.59;
        ctx.drawImage(deck, 0, 0);
        ctx.restore();
      }
    ctx.restore();
    ctx.drawImage(deck, -offx, -offy);
    route(ctx, rpath(line), f / Math.pow(view.s, 0.28));
  } else {
    let k = geo;
    ctx.fillStyle = '#10283e';
    ctx.fillRect(-2000, -2000, 5600, 4800);
    for (let [p, col, w] of k.roads) {
      stroke(ctx, p, col, (w / f) * Math.sqrt(view.s));
    }
    route(ctx, k.main, f * 0.98);
  }
  ctx.restore();
  if (!network) {
    for (let [x, y, t, sz, ty] of labels) {
      let [u, v] = proj([x, y]);
      if (!pure && !narrow) {
        let side = (W - centreSpan) * 0.5;
        if (u < side + 40 || u > W - side - 40 || v < 181 || v > H - 145 || (view.s < 1.3 && sz < 16))
          continue;
      }
      if (
        coords.some((pt, i) => {
          let [a, b] = proj(pt),
            dy = b + ([0, 2, 4].includes(i) ? (i ? 47 : 62) : -47);
          if (!pure && !narrow)
            return (
              (Math.abs(u - (a + (i % 2 ? 82 : -92))) < (i ? 118 : 150) && Math.abs(v - b) < 32) ||
              Math.hypot(u - a, v - b) < 48
            );
          return Math.abs(u - a) < (i ? 90 : 134) && Math.abs(v - dy) < 34;
        }) ||
        (portrait && view.s < 2) ||
        u < 0 ||
        u > W ||
        v > H ||
        v < 30 ||
        (!portrait && view.s < 1.1 && ['王家坪', 'G 348', '黄柏河大桥', '龙泉山'].includes(t)) ||
        (!portrait && W < 1250 && view.s < 1.4 && sz <= 14 && ty !== 2)
      )
        continue;
      if (ty === 2) {
        ctx.fillStyle = t.startsWith('S') ? '#295272' : '#225668';
        ctx.fillRect(u - 24, v - 10, 48, 20);
      }
      label(
        u,
        v,
        t,
        Math.round(clamp(sz * Math.sqrt(f), ty === 2 ? 12 : 13, sz * 1.3)),
        ty === 2 ? '#b5e7ec' : ty === 1 ? '#86bbd2' : sz > 20 ? '#7397b7' : '#88a7c5',
      );
    }
    for (let [i, t] of [
      [0, '长江路'],
      [line.length - 1, '大象溪'],
    ]) {
      let [u, v] = proj(line[i]);
      if (portrait && (v < 177 || v > H - 155)) continue;
      ctx.beginPath();
      ctx.arc(u, v, 6, 0, pi * 2);
      ctx.fillStyle = '#153157';
      ctx.fill();
      ctx.strokeStyle = '#b9fff5';
      ctx.lineWidth = 3;
      ctx.stroke();
      if (portrait) label(u + (i === 0 ? -35 : 35), v - 3, t, 13, '#cce2f6', 600);
      else if (!pure && !narrow)
        label(u + (i === 0 ? -36 : W < 1160 ? 12 : 36), v + (i === 0 ? -5 : 23), t, 15, '#d2eafa', 600);
      else label(u, v + (i === 0 ? 27 : -27), t, 15, '#c6dff0', 600);
    }
  } else grid();
  const pts = rawPts();
  for (let i = 0; i < 5; i++) {
    let p = pts[i],
      m = marks[i];
    if (!p) {
      m.hidden = true;
      continue;
    }
    let [u, v] = proj(p);
    m.hidden =
      u < -5 ||
      u > W + 5 ||
      v < 54 ||
      v > H ||
      (!pure &&
        !narrow &&
        ((v < 190 && u < (W - centreSpan) * 0.5 + 335) ||
          (v < 145 && u > W * 0.5 + 60) ||
          (v > H - 133 && Math.abs(W / 2 - u) < 245)));
    m.style.transform = 'translate(' + u + 'px,' + v + 'px)';
    m.firstElementChild.classList.toggle('active', i === pick);
    let tag = m.querySelector('.tag');
    tag.style.visibility = '';
    tag.style.marginLeft = '';
    if ((pure || narrow) && !portrait && W > 700 && H > 500) {
      let shift = [0, 23, -23, 0, -6][i];
      tag.style.marginLeft = shift + 'px';
      tag.style.setProperty('--off', -shift + 'px');
    } else tag.style.setProperty('--off', '0px');
    if (!pure && !narrow) {
      let left = (W - centreSpan) * 0.5 + 3;
      let over = i % 2 ? u + 164 > W - left : u - (i ? 138 : 204) < left;
      if (over && i !== pick) tag.style.visibility = 'hidden';
    }
    if (
      network &&
      pts.some(
        (a, j) =>
          a &&
          j !== i &&
          j % 2 == i % 2 &&
          i !== pick &&
          Math.hypot(...proj(a).map((val, k) => val - [u, v][k])) < 122,
      )
    )
      tag.style.visibility = 'hidden';
  }
  $('north').style.transform = 'rotate(' + (theta * 180) / pi + 'deg)';
  $('north').style.visibility = portrait ? 'hidden' : 'visible';
}
function stats() {
  let name = tunnels[pick];
  $('picked').textContent = name;
  $('desc').textContent = pick
    ? '沿线第 ' + (pick + 1) + ' 座隧道 · 仅二维定位'
    : '短隧道 · 约 175 m · 双洞';
  $('go').innerHTML = pick ? icon('focus') + '返回全线' : icon('box') + '进入三维场景';
  $('source').textContent = in3
    ? '参数化示意模型 · 非实测复原 ⓘ'
    : network
      ? '在线路网 · 数据说明 ⓘ'
      : '公开路线概化图 · 点位示意 ⓘ';
  $('osmCredit').hidden = in3 || !network;
  $('online').classList.toggle('current', network);
  $('offline').classList.toggle('current', !network);
  refresh();
}
function transition(ms, fn, done = () => {}) {
  let marker = ++anim,
    start = performance.now();
  function tick(t) {
    if (marker !== anim) return;
    let k = reduce ? 1 : clamp((t - start) / ms, 0, 1);
    fn(k * k * (3 - 2 * k));
    if (k < 1) requestAnimationFrame(tick);
    else done();
  }
  requestAnimationFrame(tick);
}
function toView(v, ms = 460, after) {
  let a = { ...view };
  transition(
    ms,
    (k) => {
      for (let h of ['s', 'x', 'y']) view[h] = mix(a[h], v[h], k);
      drawMap();
    },
    after,
  );
}
function centered(i, s) {
  let [u, v] = proj(rawPts()[i], { s, x: 0, y: 0 });
  return { s, x: W * 0.5 - u, y: H * (portrait ? 0.545 : 0.5) - v };
}
const home = () => ({ x: 0, y: 0, s: 1 });
function choose(i) {
  if (busy || in3) return;
  if (!i) {
    enter();
    return;
  }
  focusAt(i);
}
function reset2() {
  if (busy) return;
  selectedEvent = null;
  pick = 0;
  stats();
  toView(home());
}
$('go').onclick = () => (pick ? reset2() : enter());
function zoomMap(x, y, k) {
  anim++;
  let s = clamp(k * view.s, 0.85, 7),
    t = s / view.s;
  view = {
    s,
    x: view.x + (x - W * 0.5 - view.x) * (1 - t),
    y: view.y + (y - H * yAnchor - view.y) * (1 - t),
  };
  bound();
  drawMap();
}
function bound() {
  let c = baseS * view.s;
  view.x = clamp(view.x, -820 * c, 820 * c);
  view.y = clamp(view.y, -(portrait ? 710 : 390) * c, (portrait ? 710 : 390) * c);
}
function prepareGeo(elements) {
  const roads = [],
    main = new Path2D(),
    pts = new Array(5).fill(null),
    chosen = [],
    xs = [],
    ys = [],
    weights = new Array(5).fill(0);
  const origin = (p) => [(p.lon - 111) * 95, (30.9 - p.lat) * 111];
  for (const el of elements) {
    if (!el.geometry || el.geometry.length < 2) continue;
    const a = el.tags || {},
      nm = (a.name || a['name:zh'] || '').replace(/\s/g, ''),
      major = /^(motorway|trunk|primary)$/.test(a.highway),
      isMain = major && (/三峡(工程|对外交通)?(专用|高速)/.test(nm) || /(^|;)S8(;|$)/.test(a.ref || '')),
      raw = el.geometry.filter(Boolean).map(origin);
    if (raw.length < 2) continue;
    if (isMain)
      for (let [x, y] of raw) {
        xs.push(x);
        ys.push(y);
      }
    let idx = -1;
    if (major && a.tunnel && (a.highway !== 'primary' || isMain)) {
      idx = [/仙人溪.*[一1Ⅰ１]/, /仙人溪.*[二2Ⅱ２]/, /[碴渣]盐山/, /木鱼槽/, /天柱山/].findIndex((r) =>
        r.test(nm),
      );
    }
    chosen.push([raw, isMain, idx, a.waterway ? 'river' : a.highway]);
  }
  if (xs.length < 6) throw Error('line');
  let l = Math.min(...xs),
    r = Math.max(...xs),
    t = Math.min(...ys),
    b = Math.max(...ys),
    s = Math.min(1300 / (r - l), 510 / (b - t));
  if (r - l < 10 || !isFinite(s)) throw Error('extent');
  let trans = ([x, y]) => [800 + (x - (r + l) / 2) * s, 455 + (y - (t + b) / 2) * s];
  for (let [raw, mainRoad, i, type] of chosen) {
    let a = raw.map(trans),
      p = new Path2D();
    p.moveTo(...a[0]);
    for (let j = 1; j < a.length; j++) p.lineTo(...a[j]);
    if (mainRoad || i !== -1) main.addPath(p);
    if (i !== -1) {
      let w = Math.hypot(a[0][0] - a.at(-1)[0], a[0][1] - a.at(-1)[1]);
      if (w > weights[i]) {
        pts[i] = a[Math.floor(a.length / 2)];
        if (a.length == 2) pts[i] = [(a[0][0] + a[1][0]) / 2, (a[0][1] + a[1][1]) / 2];
        weights[i] = w;
      }
    }
    let [col, z] = {
      river: ['#1c5277', 9],
      motorway: ['#51769b', 3.8],
      trunk: ['#4b7095', 3.2],
      primary: ['#466991', 2.5],
      secondary: ['#35577b', 2],
    }[type] || ['#304d6c', 1.1];
    roads.push([p, col, z]);
  }
  if (!pts[0]) throw Error('marker');
  return { pts, main, roads };
}
function cancelFetch() {
  if (ac) {
    ac.abort();
    ac = null;
  }
  $('online').innerHTML = icon('map') + '在线路网';
  $('online').disabled = false;
}
$('offline').onclick = () => {
  if (busy || in3) return;
  cancelFetch();
  network = false;
  reset2();
};
$('online').onclick = async () => {
  if (busy || in3) return;
  if (network) return reset2();
  if (!geo) {
    $('online').disabled = true;
    $('online').textContent = '正在读取路网…';
    let job = new AbortController();
    ac = job;
    let timer = setTimeout(() => job.abort(), 16000);
    try {
      const query =
        '[out:json][timeout:14][bbox:30.665,110.963,30.95,111.38];(way["highway"~"^(motorway|trunk|primary|secondary|tertiary)$"];way["waterway"="river"];);out geom;';
      let resp = await fetch(
        'https://overpass-api.de/api/interpreter?data=' + encodeURIComponent(query),
        { signal: job.signal, credentials: 'omit', referrerPolicy: 'no-referrer' },
      );
      if (!resp.ok) throw Error('server');
      const data = await resp.json();
      if (ac !== job) return;
      geo = prepareGeo(data.elements);
    } catch (e) {
      if (ac === job)
        note(
          ['line', 'marker', 'extent'].includes(e.message)
            ? '在线数据未能完整匹配线路与示范隧道，保留离线图'
            : '在线路网暂不可用，已保留离线路线总览。',
          3800,
        );
      return;
    } finally {
      clearTimeout(timer);
      if (ac === job) cancelFetch();
    }
  }
  if (busy || in3) return;
  anim++;
  network = true;
  view = home();
  selectedEvent = null;
  pick = 0;
  stats();
  drawMap();
  note('已显示公开路网，仅标出成功匹配的隧道');
};
