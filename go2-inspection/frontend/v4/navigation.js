'use strict';

function shellUI() {
  if (cam !== 0 && sweep) stopCut();
  refreshCut();
  paintVideo();
}
function display(on) {
  in3 = on;
  spin = playing = false;
  let from = $(on ? 'atlas' : 'space'),
    to = $(on ? 'space' : 'atlas');
  $('app').classList.toggle('in3', on);
  Q('.two').forEach((e) => (e.hidden = on));
  Q('.three').forEach((e) => (e.hidden = !on));
  layer(false);
  $('name').textContent = on ? tunnels[0] : '三峡专用公路';
  $('insideCtl').hidden = true;
  $('mode').hidden = false;
  stats();
  syncPin();
  from.inert = true;
  to.inert = false;
  to.classList.add('seen');
  from.classList.remove('on');
  to.classList.add('on');
}
function phase(x, a, b) {
  let t = clamp((x - a) / (b - a), 0, 1);
  return t * t * (3 - 2 * t);
}
function travelScene(forward, push = false, jump = false) {
  busy = true;
  cancelFetch();
  closeAside();
  layer(false);
  stopCut();
  let root = $('app'),
    atlas = $('atlas'),
    space = $('space'),
    halo = $('aerial'),
    circle = halo.firstElementChild,
    haloText = $('flyTitle');
  let origin = { ...saved },
    target = centered(0, Math.max(4, view.s + 0.7)),
    switched = false;
  root.classList.add('flying');
  root.classList.toggle('forward', forward);
  atlas.classList.add('seen');
  space.classList.add('seen');
  let start = null,
    serial = ++anim,
    ms = reduce ? 0 : !forward ? 850 : jump ? 920 : firstTour ? 3500 : 1650,
    skip = false,
    last = -1;
  skipTravel = () => {
    skip = true;
  };
  function frameFly(now) {
    if (serial !== anim) return;
    if (start === null) start = now;
    let t = skip || !ms ? 1 : clamp((now - start) / ms, 0, 1);
    const p = forward ? t : 1 - t,
      m = phase(p, 0.015, 0.375),
      turn = phase(p, 0.32, 0.69),
      fade = phase(p, 0.3, 0.525);
    if (p < 0.54 || !switched) {
      for (let k of ['s', 'x', 'y']) view[k] = mix(origin[k], target[k], m);
      drawMap();
    }
    let [x, y] = proj(rawPts()[0]),
      v = phase(p, 0.02, 0.12) * (1 - phase(p, 0.27, 0.44));
    halo.style.opacity = v;
    circle.style.left = x + 'px';
    circle.style.top = y + 'px';
    circle.style.transform =
      'translate(-50%,-50%) rotate(' +
      p * 182 +
      'deg) scale(' +
      (0.45 + phase(p, 0.04, 0.32) * 0.68 + phase(p, 0.29, 0.49) * 2.1) +
      ')';
    haloText.style.left = x + 'px';
    haloText.style.top = y + 78 + 'px';
    haloText.style.opacity = phase(p, 0.07, 0.2) * (1 - phase(p, 0.26, 0.35));
    if (!switched && (forward ? p >= 0.27 : p <= 0.48)) {
      switched = true;
      display(forward);
      if (forward) {
        initModel();
        pictureMode();
        setBands(0);
        ui3();
      }
    }
    atlas.style.opacity = 1 - fade;
    let tiltMap = phase(p, 0.18, 0.53),
      bend = phase(p, 0.14, 0.445);
    let dir = Math.atan2(2, 28) + theta;
    atlas.style.transform =
      'perspective(1400px) rotateX(' +
      tiltMap * 37 +
      'deg) rotateZ(' +
      -bend * (dir + 0.62) +
      'rad) scale(' +
      (1 + 0.76 * tiltMap) +
      ')';
    space.style.opacity = fade;
    if (forward && switched) {
      let params = viewParams(),
        cut = phase(p, 0.683, 0.984);
      tilt = mix(1.32, params[1] - 0.12, turn) + 0.12 * cut;
      yaw = mix(0.58, params[0] + 0.1, turn) - 0.1 * cut;
      zoom = mix(0.38, 1.1, phase(p, 0.29, 0.61)) - 0.1 * phase(p, 0.64, 0.92);
      setBands(136 * cut);
      if (gl || t === 1 || (now - last > 38 && p < 0.99)) {
        draw3();
        last = now;
      }
    } else if (!forward)
      space.style.transform = 'scale(' + (0.49 + 0.51 * turn) + ') translateY(' + (1 - turn) * 3 + '%)';
    if (t < 1) {
      requestAnimationFrame(frameFly);
      return;
    }
    for (let el of [atlas, space]) {
      el.style.opacity = '';
      el.style.transform = '';
    }
    halo.style.opacity = 0;
    $(forward ? 'atlas' : 'space').classList.remove('seen');
    root.classList.remove('flying', 'forward');
    busy = false;
    skipTravel = null;
    if (forward) {
      firstTour = false;
      if (jump) {
        locate3();
        if (sceneTarget === 'robot') {
          follow = true;
          paintVideo();
        }
      } else {
        ui3();
        draw3();
      }
      if (push && location.hash !== '#xrx1') {
        try {
          history.pushState({ layer: 'xrx1' }, '', '#xrx1');
        } catch {}
      }
      $('back').focus({ preventScroll: true });
      $('back').blur();
    } else {
      view = { ...saved };
      drawMap();
    }
    if (dirSpin) {
      let queued = dirSpin;
      dirSpin = 0;
      if (queued === 1 && !in3) enter(false);
      else if (queued === -1 && in3) leave();
    }
  }
  requestAnimationFrame(frameFly);
}
window.addEventListener('keydown', (e) => {
  if (busy && e.key === 'Escape') skipTravel?.();
});
function enter(push = true, what = 'fault', jump = false) {
  if (busy || in3) return;
  atEntry(jump, what);
  pick = 0;
  selectedEvent = null;
  stats();
  saved = { ...view };
  travelScene(true, push, jump);
}
function leave() {
  if (!in3 || busy) return;
  spin = playing = false;
  atExit();
  travelScene(false);
}
function back() {
  if (busy) return;
  if (history.state?.layer === 'xrx1') history.back();
  else {
    if (location.hash === '#xrx1')
      try {
        history.replaceState(null, '', location.pathname + location.search);
      } catch {}
    leave();
  }
}
$('back').onclick = back;
window.onpopstate = () => {
  hideDialog();
  if (busy) {
    dirSpin = location.hash === '#xrx1' ? 1 : -1;
    return;
  }
  if (location.hash === '#xrx1') enter(false);
  else leave();
};
function zoomBy(k, x = W / 2, y = H / 2) {
  if (busy) return;
  if (in3) {
    zoom = clamp(zoom * k, 0.58, cam === 2 ? 1.8 : cam === 1 ? 2 : 2.15);
    draw3();
  } else zoomMap(x, y, k);
}
$('zin').onclick = () => zoomBy(1.24);
$('zout').onclick = () => zoomBy(1 / 1.24);
$('reset').onclick = () => {
  if (!busy) {
    if (in3) {
      cutaway = true;
      tuneCam(0);
    } else reset2();
  }
};
const zone = $('stage'),
  pointers = new Map();
zone.addEventListener(
  'wheel',
  (e) => {
    e.preventDefault();
    zoomBy(Math.exp(-clamp(e.deltaY, -100, 100) * 0.0018), e.clientX, e.clientY);
  },
  { passive: false },
);
zone.onpointerdown = (e) => {
  if (busy || e.target.closest('button') || e.button !== 0) return;
  anim++;
  zone.setPointerCapture(e.pointerId);
  zone.classList.add('drag');
  pointers.set(e.pointerId, [e.clientX, e.clientY]);
  if (in3) {
    follow = false;
    spin = false;
    ui3();
  }
};
const span = () => {
  let a = Array.from(pointers.values());
  return Math.hypot(a[1][0] - a[0][0], a[1][1] - a[0][1]);
};
zone.onpointermove = (e) => {
  let p = pointers.get(e.pointerId);
  if (!p || busy) return;
  let dx = e.clientX - p[0],
    dy = e.clientY - p[1],
    a = pointers.size === 2 ? span() : 0;
  pointers.set(e.pointerId, [e.clientX, e.clientY]);
  if (a > 0) {
    zoomBy(span() / a);
    return;
  }
  if (!in3) {
    view.x += dx;
    view.y += dy;
    bound();
    drawMap();
  } else {
    if (cam === 2) {
      pan = clamp(pan + dx * 0.005, -pi, pi);
      look = clamp(look + dy * 0.004, -1.3, 1.32);
    } else {
      yaw += dx * 0.006;
      tilt = clamp(tilt + dy * 0.004, 0.035, 1.47);
    }
    draw3();
  }
};
zone.onpointerup =
  zone.onpointercancel =
  zone.onlostpointercapture =
    (e) => {
      pointers.delete(e.pointerId);
      if (!pointers.size) {
        zone.classList.remove('drag');
        if (in3 && !gl) draw3();
      }
    };
window.addEventListener('keydown', (e) => {
  if (
    $('lab').open ||
    $('videoPanel').open ||
    $('detail').open ||
    $('refs').open ||
    busy ||
    e.target.tagName === 'INPUT' ||
    e.ctrlKey ||
    e.metaKey
  )
    return;
  if (e.key === 'Escape') {
    if (!$('layer3').hidden) {
      popLayer(false);
      return;
    }
    if (!$('veil').hidden) {
      closeAside();
      return;
    }
    if (!$('layerMenu').hidden) {
      layer(false);
      return;
    }
    if (in3) back();
    else reset2();
  }
  if (e.key === '+' || e.key === '=') zoomBy(1.23);
  if (e.key === '-') zoomBy(0.81);
  if (e.key === '0') $('reset').click();
  if (!e.key.startsWith('Arrow')) return;
  e.preventDefault();
  let a = { ArrowLeft: -1, ArrowRight: 1 }[e.key] || 0,
    b = { ArrowUp: -1, ArrowDown: 1 }[e.key] || 0;
  if (!in3) {
    view.x -= 50 * a;
    view.y -= 50 * b;
    bound();
    drawMap();
  } else {
    if (cam === 2) {
      pan += a * 0.1;
      playPos = clamp(playPos - b * 2, 0, 100);
      ui3();
    } else {
      yaw += a * 0.09;
      tilt = clamp(tilt + b * 0.06, 0.035, 1.47);
    }
    draw3();
  }
});
function size() {
  let prevW = W,
    prevH = H,
    previousPortrait = portrait;
  W = innerWidth;
  H = innerHeight;
  portrait = W <= 700 && W < H;
  dpr = Math.min(devicePixelRatio || 1, 2);
  theta = portrait ? 1.09 : 0;
  baseS = portrait ? Math.min((H - 348) / 1180, W / 800) : Math.min(W / 1600, H / 820);
  baseS = Math.max(0.2, baseS);
  narrow = W <= 1050 || H <= 669;
  if (narrow && focused) cleanMode(false);
  if (!narrow) closeAside();
  if (narrow && pure) {
    pure = false;
    $('app').classList.remove('pure');
    $('immersive').innerHTML = icon('wide') + '纯地图';
    $('immersive').setAttribute('aria-label', '收起面板');
  }
  xAnchor = 800;
  yCentre = 455;
  yAnchor = portrait ? 0.5 : 0.496;
  if (portrait) {
    baseS = Math.max(0.2, Math.min((H - 360) / 1250, W / 900));
    yCentre = 530;
    xAnchor = 801;
  }
  if (!narrow && !pure) {
    let region = W - 2 * $('left').getBoundingClientRect().width - 2 * clamp(W * 0.015, 16, 36) - 80;
    centreSpan = region + 80;
    let ph = H - Math.max(333, 0.372 * H);
    theta = clamp(Math.atan(ph / region) - 0.18, 0.145, 0.61);
    xAnchor = 832;
    yCentre = 518;
    yAnchor = 0.518;
    baseS = Math.max(
      0.33,
      Math.min(
        (region - 29) / (1330 * Math.cos(theta) - 200 * Math.sin(theta)),
        ph / (1300 * Math.sin(theta) + 260 * Math.cos(theta)),
      ),
    );
  }
  if (prevW) {
    for (let v of [view, saved]) {
      v.x *= W / prevW;
      v.y *= H / prevH;
    }
  }
  canvas.width = Math.round(W * dpr);
  canvas.height = Math.round(H * dpr);
  drawMap();
  if (in3) {
    if (cam === 0 && previousPortrait !== portrait) {
      let v = viewParams();
      yaw = v[0];
      tilt = v[1];
      zoom = 1;
    }
    draw3();
  }
}
window.onresize = size;
syncLayers();
paintVideo();
repaint();
terrain();
size();
window.readIncidentStage = () => events[0].stage;
if (location.hash === '#xrx1' || new URLSearchParams(location.search).has('scene')) enter(false);
