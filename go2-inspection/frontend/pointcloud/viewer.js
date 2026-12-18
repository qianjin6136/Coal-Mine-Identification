import { colors } from './data.js';

const presets = {
  perspective: { yaw: 0.43, tilt: 0.72 },
  full: { yaw: 0.43, tilt: 0.72 },
  end: { yaw: Math.PI / 2, tilt: 0 },
  top: { yaw: 0, tilt: Math.PI / 2 },
};

export function camera(preset = 'perspective') {
  return { ...presets[preset], preset, zoom: 1, dx: 0, dy: 0 };
}

function project(ctx, w, h, cloud, view) {
  const { yaw, tilt, zoom, dx, dy } = view;
  const cosY = Math.cos(yaw), sinY = Math.sin(yaw);
  const cosT = Math.cos(tilt), sinT = Math.sin(tilt);
  const [x, y, z] = cloud.size;
  const width = Math.abs(x * cosY) + Math.abs(y * sinY);
  const height = Math.abs(x * sinY * sinT) + Math.abs(y * cosY * sinT) + Math.abs(z * cosT);
  // 默认镜头对准实测隧道的密集段。全貌和导入文件始终以包围盒中心取景。
  const focus = cloud.measured && view.preset === 'perspective';
  const scale = (focus ? 1.66 : 1) * zoom * Math.min((w - 84) / (width || 1), (h - 90) / (height || 1));
  const radius = Math.min(3, Math.max(1.1, scale * 0.05));
  ctx.globalAlpha = 0.62;
  cloud.layers.forEach((layer, index) => {
    ctx.fillStyle = colors[index];
    for (let i = 0; i < layer.length; i += 3) {
      const u = layer[i] + (focus ? 23 : 0);
      const v = layer[i + 1] + (focus ? 6 : 0);
      const px = w / 2 - 10 + dx + (u * cosY - v * sinY) * scale;
      const py = h / 2 + 10 + dy + ((u * sinY + v * cosY) * sinT - layer[i + 2] * cosT) * scale;
      if (px >= 0 && px < w && py >= 0 && py < h) ctx.fillRect(px, py, radius, radius);
    }
  });
}

export function mountViewer(panel, cloud, view) {
  const canvas = panel.querySelector('canvas');
  const label = panel.querySelector('#zoom-label');
  const buttons = panel.querySelectorAll('[data-viewpoint]');
  let frame, last;

  function paint() {
    frame = null;
    label.textContent = Math.round(view.zoom * 100) + '%';
    for (const button of buttons) {
      button.setAttribute('aria-pressed', String(button.dataset.viewpoint === view.preset));
    }
    drawCanvas(canvas, (ctx, w, h) => project(ctx, w, h, cloud, view));
  }
  function schedule() {
    frame ??= requestAnimationFrame(paint);
  }
  function zoomBy(factor) {
    view.zoom = Math.max(0.25, Math.min(6, view.zoom * factor));
    schedule();
  }
  function setPreset(preset) {
    Object.assign(view, camera(preset));
    schedule();
  }

  canvas.onpointerdown = (event) => {
    if (!event.isPrimary || event.button !== 0) return;
    canvas.setPointerCapture(event.pointerId);
    last = event;
  };
  canvas.onpointermove = (event) => {
    if (!last || !canvas.hasPointerCapture(event.pointerId)) return;
    const dx = event.clientX - last.clientX;
    const dy = event.clientY - last.clientY;
    last = event;
    if (event.shiftKey) {
      view.dx += dx;
      view.dy += dy;
    } else {
      view.yaw += dx * 0.007;
      view.tilt = Math.max(-Math.PI / 2, Math.min(Math.PI / 2, view.tilt + dy * 0.007));
    }
    schedule();
  };
  canvas.onlostpointercapture = () => { last = null; };
  canvas.onwheel = (event) => {
    event.preventDefault();
    zoomBy(Math.exp(-event.deltaY * 0.001));
  };
  for (const button of buttons) button.onclick = () => setPreset(button.dataset.viewpoint);
  panel.querySelector('#zoom-out').onclick = () => zoomBy(0.8);
  panel.querySelector('#zoom-in').onclick = () => zoomBy(1.25);
  panel.querySelector('#cloud-reset').onclick = () => setPreset('perspective');

  const observer = new ResizeObserver(schedule);
  observer.observe(canvas);
  return () => {
    observer.disconnect();
    cancelAnimationFrame(frame);
  };
}
