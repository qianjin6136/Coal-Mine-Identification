'use strict';

const $ = (id) => document.getElementById(id);
const data = {
  environment: [
    ['温度', '23.6', '°C'],
    ['湿度', '61', '%'],
    ['CO', '2.1', 'ppm'],
    ['照度', '86', 'lx'],
  ],
  video: '/static/media/inspection.mp4',
  poster: '/static/media/poster.webp',
  crack: '/static/media/crack.webp',
  tron: '/static/media/tron.png',
};

const stationNames = [
  '路障识别与绕行',
  '气体检测（模拟）',
  '隧道裂缝识别',
  '台阶与坡道通行',
  '高温检测',
  '机电设备检测',
];
const stationHints = [
  '障碍物照片和绕行结果',
  '模拟采样时间和结果',
  '裂缝原图、观察结果及复拍情况',
  '上台阶、过平台和下坡的现场结果',
  '目标表面温度和热图',
  '设备编号、设备温度、运行电压、运行电流',
];
const pitch = [0.1, 0.6, 0.3, 1.4, 1.1, 2.8, 1.9, 0.9, 2.1, 1.7, 2.4, 1.8];
const roll = [-0.1, -0.3, -1.0, -0.4, -0.9, -0.5, -1.4, -0.9, 0.1, -0.2, -0.6, -0.7];
const storageKey = 'xunlian-robot-console-v1';
const seed = () => ({
  task: {
    id: 'XL-001',
    name: '仙人溪 1 号隧道 · 六站巡检',
    status: '执行中',
    done: 2,
    receipts: [
      { station: 0, result: '完成绕行', source: '预置示例', time: '' },
      { station: 1, result: '模拟采样完成', source: '预置示例', time: '' },
    ],
  },
  log: [],
  shots: [],
  reports: [],
  online: true,
  taskNumber: 1,
});
let state = seed(),
  storageReady = true;
try {
  const saved = JSON.parse(localStorage.getItem(storageKey));
  if (
    saved &&
    Array.isArray(saved.shots) &&
    Array.isArray(saved.log) &&
    Array.isArray(saved.reports) &&
    Array.isArray(saved.task?.receipts)
  )
    state = saved;
} catch {
  storageReady = false;
}
const initialView = new URLSearchParams(location.search).get('view');
let page = liveMode && ['tasks','monitor','data'].includes(initialView) ? initialView : 'overview',
  feed = liveMode ? 'rgb1' : 'rgb',
  mode = '巡检',
  position = 112,
  heading = 0;
let command = { text: '无待执行指令', detail: '等待操作', tone: 'idle' };
const controls = { forward: '前进', backward: '后退', left: '左转', right: '右转', stop: '停止' };
const driveDirections = { forward: 1, backward: -1, left: -1, right: 1 };
const turnSpeed = 60;
const driveHoldMs = 180;
const driveSpeed = 2;
let heldDrive = null;
const modes = ['巡检', '手动', '站立'];
const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
let pageAnimation, navAnimation, navTarget, navigation;
let navRequest = 0;
let source = { rgb: { kind: 'replay' }, depth: { kind: 'empty' } };
let manualPosition = false;
let mapImage = '',
  movieTime = null,
  fps = 0,
  previousFrame = null,
  toastTimer,
  mediaRequest = 0;
let v4Ready = false,
  v4WantsEvent = false,
  v4Stage = 0;
let runtime = 5194,
  lastHeartbeat = Date.now(),
  lastTick = Date.now();
const incidentStages = ['待受理', '处置中', '待复核', '已闭环'];

const fileSafe = () => new Date().toISOString().replace(/[:.]/g, '-');
const shotBytes = () => state.shots.reduce((sum, shot) => sum + shot.src.length, 0);
const formatRuntime = () =>
  [Math.floor(runtime / 3600), Math.floor(runtime / 60) % 60, runtime % 60]
    .map((n) => String(n).padStart(2, '0'))
    .join(':');

function save(change) {
  const next = structuredClone(state);
  change(next);
  try {
    localStorage.setItem(storageKey, JSON.stringify(next));
    state = next;
    storageReady = true;
    return true;
  } catch {
    storageReady = false;
    toast('浏览器存储不可用或空间已满，本次操作未保存。');
    return false;
  }
}
function log(next, text) {
  next.log.unshift({ text, time: stamp() });
  next.log = next.log.slice(0, 80);
}
