// Geometry for the replay comparison overlay. Positions use game units.
export const MIRROR_PLANE_MODES = Object.freeze({
  'duel-axis': '交火视线镜面（左右探身对照）',
  'duel-bisector': '对枪中垂镜面（互换水平站位）',
  'map-axis': '地图中轴镜面（全场左右对照）',
});

export function computeMirrorPlane3D({
  mode = 'duel-axis',
  focusedPose = null,
  opponentPose = null,
  boundsCenter = [500, 1400, 64],
} = {}) {
  const cx = Number.isFinite(boundsCenter?.[0]) ? boundsCenter[0] : 500;
  const cy = Number.isFinite(boundsCenter?.[1]) ? boundsCenter[1] : 1400;
  const cz = Number.isFinite(boundsCenter?.[2]) ? boundsCenter[2] : 64;

  let point = [cx, cy, cz];
  let normal = [1, 0, 0];
  let duelDistance = null;
  let peekAsymmetryText = mode === 'map-axis'
    ? '沿地图中轴左右翻转，保留选手高度'
    : '当前采样不足，暂用地图中轴';

  const hasFocused = focusedPose && Number.isFinite(focusedPose.x) && Number.isFinite(focusedPose.y);
  const hasOpponent = opponentPose && Number.isFinite(opponentPose.x) && Number.isFinite(opponentPose.y);

  if (mode !== 'map-axis' && hasFocused && hasOpponent) {
    const dx = opponentPose.x - focusedPose.x;
    const dy = opponentPose.y - focusedPose.y;
    const dz = (opponentPose.z ?? cz) - (focusedPose.z ?? cz);
    const lenXY = Math.hypot(dx, dy);
    duelDistance = Math.hypot(dx, dy, dz);
    point = [
      (focusedPose.x + opponentPose.x) * 0.5,
      (focusedPose.y + opponentPose.y) * 0.5,
      ((focusedPose.z ?? cz) + (opponentPose.z ?? cz)) * 0.5,
    ];
    if (lenXY <= 1e-3) {
      peekAsymmetryText = '双方水平位置重合，沿当前位置左右翻转';
    } else {
      if (mode === 'duel-bisector') {
        normal = [dx / lenXY, dy / lenXY, 0];
        const elevDiff = Math.round((focusedPose.z ?? 0) - (opponentPose.z ?? 0));
        peekAsymmetryText = `双方距离 ${Math.round(duelDistance)} 单位 · 高差 ${elevDiff >= 0 ? '+' : ''}${elevDiff}`;
      } else {
        normal = [-dy / lenXY, dx / lenXY, 0];
        // Compare the recorded facing angle with the line between both players.
        const lineYaw = Math.atan2(dy, dx);
        const playerYaw = Number.isFinite(focusedPose.yawRad)
          ? focusedPose.yawRad
          : ((focusedPose.yawDeg ?? 0) * Math.PI) / 180;
        const diff = ((playerYaw - lineYaw + Math.PI * 3) % (Math.PI * 2)) - Math.PI;
        const sideLabel = Math.abs(diff) < 0.03 ? '正对交火线' : (diff > 0 ? '瞄向交火线左侧' : '瞄向交火线右侧');
        peekAsymmetryText = !Number.isFinite(focusedPose.yawRad) && !Number.isFinite(focusedPose.yawDeg)
          ? '当前缺少朝向采样，按双方站位连线对照'
          : `${sideLabel} (${Math.abs((diff * 180) / Math.PI).toFixed(1)}°) · 交火距 ${Math.round(duelDistance)}`;
      }
    }
  } else if (mode !== 'map-axis' && hasFocused &&
      (Number.isFinite(focusedPose.yawRad) || Number.isFinite(focusedPose.yawDeg))) {
    const yaw = Number.isFinite(focusedPose.yawRad)
      ? focusedPose.yawRad
      : ((focusedPose.yawDeg ?? 0) * Math.PI) / 180;
    const fx = Math.cos(yaw), fy = Math.sin(yaw);
    if (mode === 'duel-bisector') {
      point = [focusedPose.x + fx * 260, focusedPose.y + fy * 260, focusedPose.z ?? cz];
      normal = [fx, fy, 0];
      peekAsymmetryText = '前方 260 单位中垂镜面（无对手坐标时沿视线建立）';
    } else {
      point = [focusedPose.x, focusedPose.y, focusedPose.z ?? cz];
      normal = [-fy, fx, 0];
      peekAsymmetryText = '沿当前选手视线轴建立左右探头对称镜面';
    }
  }

  const nLen = Math.hypot(normal[0], normal[1], normal[2]) || 1;
  const unitNormal = [normal[0] / nLen, normal[1] / nLen, normal[2] / nLen];
  const tangent = [-unitNormal[1], unitNormal[0], 0];
  return {
    mode,
    label: MIRROR_PLANE_MODES[mode] ?? MIRROR_PLANE_MODES['duel-axis'],
    point,
    normal: unitNormal,
    tangent,
    duelDistance,
    peekAsymmetryText,
  };
}

export function reflectPoint3D(plane, [x, y, z]) {
  const [x0, y0, z0] = plane.point;
  const [nx, ny, nz] = plane.normal;
  const dot = (x - x0) * nx + (y - y0) * ny + (z - z0) * nz;
  return [x - 2 * dot * nx, y - 2 * dot * ny, z - 2 * dot * nz];
}

export function reflectDirection3D(plane, [vx, vy, vz]) {
  const [nx, ny, nz] = plane.normal;
  const dot = vx * nx + vy * ny + vz * nz;
  return [vx - 2 * dot * nx, vy - 2 * dot * ny, vz - 2 * dot * nz];
}

export function reflectYawRad(plane, yawRad) {
  const [rx, ry] = reflectDirection3D(plane, [Math.cos(yawRad), Math.sin(yawRad), 0]);
  return Math.atan2(ry, rx);
}

/** Three.js setFromPoints reuses a fixed-length position attribute. Grow it as
 * needed, limit drawing to live vertices and invalidate stale culling bounds. */
export function updateMirrorLine(geometry, points) {
  const position = geometry.getAttribute('position');
  if (position && points.length > position.count) {
    geometry.dispose();
    geometry.setAttribute('position', new position.constructor(new Float32Array(
      3 * Math.max(points.length, position.count * 2)), 3));
  }
  geometry.setFromPoints(points);
  geometry.setDrawRange(0, points.length);
  geometry.boundingSphere = null;
}
