// 附件中的 result.pcd 已去掉文件头，每条记录为小端 float32 的 X、Y、Z 和强度。
const RECORD_BYTES = 16;
const MAX_BYTES = 16_000_000;
const MAX_POINTS = 300_000;
export const colors = ['#457eaa', '#489ac5', '#59bcdb', '#64dad6', '#86e2bc', '#c3dc99', '#efca80'];

export function decodeMeasured(buffer) {
  if (!buffer.byteLength || buffer.byteLength % RECORD_BYTES) throw Error('实测点云数据不完整');
  const raw = new DataView(buffer);
  const xyz = new Float32Array((buffer.byteLength / RECORD_BYTES) * 3);
  for (let offset = 0, i = 0; offset < raw.byteLength; offset += RECORD_BYTES) {
    xyz[i++] = raw.getFloat32(offset, true);
    xyz[i++] = raw.getFloat32(offset + 4, true);
    xyz[i++] = raw.getFloat32(offset + 8, true);
  }
  return buildCloud(xyz, '实测点云 · result.pcd', true);
}

export async function readXYZ(file) {
  if (file.size > MAX_BYTES) throw Error('XYZ 文件不能超过 16 MB。');
  const xyz = [];
  let lineNumber = 0;
  for (const line of (await file.text()).split(/\r?\n/)) {
    lineNumber++;
    const row = line.trim();
    if (!row || row.startsWith('#')) continue;
    if (xyz.length >= MAX_POINTS * 3) throw Error('单个文件最多支持 30 万个点。');
    const values = row.split(/[\s,]+/, 3);
    if (values.length < 3 || values.some((v) => !v || !Number.isFinite(Number(v)))) {
      throw Error(`第 ${lineNumber} 行格式错误，请提供 X Y Z 三个坐标。`);
    }
    xyz.push(Number(values[0]), Number(values[1]), Number(values[2]));
  }
  if (!xyz.length) throw Error('未找到点云数据，请选择 XYZ 文本文件。');
  return buildCloud(xyz, '本地文件 · ' + file.name);
}

// 在加载时居中并按高程分组，交互期间只做投影。
function buildCloud(xyz, name, measured = false) {
  const low = [Infinity, Infinity, Infinity];
  const high = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < xyz.length; i++) {
    const axis = i % 3;
    low[axis] = Math.min(low[axis], xyz[i]);
    high[axis] = Math.max(high[axis], xyz[i]);
  }
  const size = high.map((value, i) => value - low[i]);
  if (!size.every(Number.isFinite)) throw Error('点云坐标超出有效范围。');
  const center = size.map((span, i) => low[i] + span / 2);
  const layers = colors.map(() => []);
  for (let i = 0; i < xyz.length; i += 3) {
    const relativeHeight = (xyz[i + 2] - low[2]) / (size[2] || 1);
    const layer = Math.min(colors.length - 1, Math.floor(relativeHeight * colors.length));
    layers[layer].push(xyz[i] - center[0], xyz[i + 1] - center[1], xyz[i + 2] - center[2]);
  }
  return { name, measured, count: xyz.length / 3, size, low, high, layers };
}
