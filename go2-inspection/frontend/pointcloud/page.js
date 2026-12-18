import { decodeMeasured, readXYZ, colors } from './data.js';
import { camera, mountViewer } from './viewer.js';

// 仅在当前标签页内保留选中的点云和视角，不写入巡检记录或浏览器存储。
let originalRequest, selected;
const view = camera();

async function loadOriginal() {
  const response = await fetch('/static/media/result.bin');
  if (!response.ok) throw Error('无法读取实测点云');
  return decodeMeasured(await response.arrayBuffer());
}

class PointCloudPage extends HTMLElement {
  connectedCallback() {
    const actions = `<div class="actions">
      <button id="original-cloud" class="quiet">原始点云</button>
      <button id="import-cloud" class="primary" title="每行 X Y Z，单位为米">导入 XYZ</button>
      <input hidden id="xyz-file" type="file" accept=".xyz,.txt">
    </div>`;
    this.innerHTML = `${panelTitle('三维点云', 'cube', actions)}
      <div class="cloud-stats" role="status"></div>
      <div class="cloud-stage">
        <canvas id="cloud" aria-label="三维点云，可拖动旋转，滚轮缩放"></canvas>
        <div class="cloud-tools" role="group" aria-label="点云视角">
          <button data-viewpoint="perspective">立体</button>
          <button data-viewpoint="full">全貌</button>
          <button data-viewpoint="end">端视</button>
          <button data-viewpoint="top">俯视</button>
        </div>
        <div class="cloud-key">高程 / m<span></span><i></i><span></span></div>
      </div>
      <div class="actions cloud-footer">
        <small>拖动旋转 · Shift 拖动平移 · 滚轮缩放</small>
        <button id="zoom-out" aria-label="缩小">−</button><span id="zoom-label"></span>
        <button id="zoom-in" aria-label="放大">＋</button>
        <button class="quiet" id="cloud-reset">复位</button>
      </div>`;
    this.stats = this.querySelector('.cloud-stats');
    const input = this.querySelector('#xyz-file');
    this.querySelector('#import-cloud').onclick = () => input.click();
    this.querySelector('#original-cloud').onclick = () => this.load();
    input.onchange = () => {
      const file = input.files[0];
      input.value = '';
      if (file) this.load(file);
    };
    if (selected) this.show();
    else {
      this.classList.add('cloud-empty');
      this.load();
    }
  }

  disconnectedCallback() {
    this.unmount?.();
  }

  async load(file) {
    const request = (this.request = Symbol());
    if (!selected) this.stats.textContent = '正在加载点云…';
    try {
      const cloud = file ? await readXYZ(file) : await (originalRequest ??= loadOriginal());
      if (!this.isConnected || request !== this.request) return;
      selected = cloud;
      Object.assign(view, camera());
    } catch (error) {
      if (!file) originalRequest = null;
      if (!this.isConnected || request !== this.request) return;
      const message = file ? error.message : '实测点云加载失败，请点击“原始点云”重试或导入 XYZ。';
      if (selected) toast(message);
      else this.stats.textContent = message;
      return;
    }
    this.show();
  }

  show() {
    this.unmount?.();
    this.classList.remove('cloud-empty');
    const { name, count, size, low, high } = selected;
    this.stats.innerHTML = `<strong></strong><span>点数 <b>${count.toLocaleString('zh-CN')}</b></span>
      ${size.map((v, i) => `<span>${'XYZ'[i]} 跨度 <b>${v.toFixed(2)}</b> m</span>`).join('')}`;
    this.stats.querySelector('strong').textContent = name;
    const key = this.querySelector('.cloud-key');
    key.querySelector('i').style.background = `linear-gradient(to top, ${colors.join(',')})`;
    key.querySelector('span:first-of-type').textContent = high[2].toFixed(1);
    key.querySelector('span:last-of-type').textContent = low[2].toFixed(1);
    this.unmount = mountViewer(this, selected, view);
  }
}

customElements.define('point-cloud', PointCloudPage);
