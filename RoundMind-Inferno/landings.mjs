import { BufferGeometry, Float32BufferAttribute, Group, Line, LineBasicMaterial,
  Mesh, MeshBasicMaterial, OctahedronGeometry } from 'three';

const kinds = {
  smoke: { name: '烟雾启动', color: '#9cc6d6' },
  flash: { name: '闪光起爆', color: '#ffe9a5' },
  he: { name: '手雷起爆', color: '#ff9182' },
  fire: { name: '燃烧开始', color: '#ffc278' },
  decoy: { name: '诱饵启动', color: '#d9b4ff' },
};

function upperBound(events, tick) {
  let low = 0;
  let high = events.length;
  while (low < high) {
    const middle = (low + high) >>> 1;
    if (events[middle].tick <= tick) low = middle + 1;
    else high = middle;
  }
  return low;
}

export function bindLandings(group, tickRate, options, focusAt, refresh) {
  const menu = document.getElementById('landing-menu');
  const panel = document.getElementById('landing-panel');
  const toggle = document.getElementById('landing-layer');
  const trails = document.getElementById('landing-trails');
  const status = document.getElementById('landing-status');
  const list = document.getElementById('landing-list');
  const world = new Group();
  const flights = new Group();
  group.add(world, flights);
  const geometry = new OctahedronGeometry(6);
  const materials = Object.fromEntries(Object.entries(kinds).map(([kind, { color }]) =>
    [kind, new MeshBasicMaterial({ color, depthTest: false, depthWrite: false, fog: false, toneMapped: false })]));
  const lineMaterials = Object.fromEntries(Object.entries(kinds).map(([kind, { color }]) =>
    [kind, new LineBasicMaterial({ color, transparent: true, opacity: .75, depthWrite: false })]));
  const meshes = [];
  let events = [];
  let selected;
  let paintedSelection;
  let visible = [];
  let radarTargets = [];
  let trajectories = [];
  let start = -1;
  let end = -1;
  const buttons = new Map();

  function showPanel(open) {
    panel.hidden = !open;
    menu.setAttribute('aria-expanded', String(open));
  }

  menu.addEventListener('click', () => showPanel(panel.hidden), options);
  toggle.addEventListener('change', refresh, options);
  trails.addEventListener('change', refresh, options);
  panel.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      showPanel(false);
      menu.focus();
    }
  }, options);

  function clearTrajectories() {
    for (const { line } of trajectories) line?.geometry.dispose();
    flights.clear();
    trajectories = [];
  }

  function paintTrajectories(tick, radar, project, size) {
    flights.visible = trails.checked;
    if (!flights.visible) return;
    radar.save();
    radar.globalAlpha = .7;
    radar.lineWidth = 1.4;
    for (const trajectory of trajectories) {
      const { kind, points } = trajectory;
      if (trajectory.line) trajectory.line.visible = false;
      if (tick < points[1][0] || tick >= points.at(-1)[0] + 3 * tickRate) continue;
      if (!trajectory.line) {
        const geometry = new BufferGeometry();
        geometry.setAttribute('position', new Float32BufferAttribute(points.flatMap(point => point.slice(1)), 3));
        trajectory.line = new Line(geometry, lineMaterials[kind]);
        flights.add(trajectory.line);
      }
      const next = points.findIndex(point => point[0] > tick);
      const count = next < 0 ? points.length : next;
      trajectory.line.geometry.setDrawRange(0, count);
      trajectory.line.visible = true;

      radar.beginPath();
      for (let index = 0; index < count; index++) {
        const [, x, y] = points[index];
        const [radarX, radarY] = project(x, y, size);
        if (index) radar.lineTo(radarX, radarY);
        else radar.moveTo(radarX, radarY);
      }
      radar.strokeStyle = kinds[kind].color;
      radar.stroke();
    }
    radar.restore();
  }

  return {
    setRound(landings, tracks) {
      clearTrajectories();
      trajectories = (tracks ?? []).filter(([kind, points]) => Object.hasOwn(kinds, kind) && points.length > 1)
        .map(([kind, points]) => ({ kind, points, line: null }));
      trails.disabled = !trajectories.length;
      const hasData = Array.isArray(landings);
      events = (hasData ? landings : []).filter(({ tick, kind, position }) =>
        Object.hasOwn(kinds, kind) && Number.isInteger(tick) &&
        Array.isArray(position) && position.length === 3 && position.every(Number.isFinite));
      events.sort((left, right) => left.tick - right.tick);
      start = end = -1;
      selected = paintedSelection = undefined;
      toggle.disabled = !events.length;
      status.textContent = events.length ? '' :
        hasData ? '本回合无可定位的道具事件。' : '此回放缺少落点数据，请导入原始 Demo。';
      buttons.clear();
      list.replaceChildren(...events.map(entry => {
        const { name, color } = kinds[entry.kind];
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'event-choice';
        button.setAttribute('aria-pressed', 'false');
        const swatch = document.createElement('span');
        swatch.className = 'landing-swatch';
        swatch.style.background = color;
        swatch.setAttribute('aria-hidden', 'true');
        const label = document.createElement('span');
        label.textContent = name;
        const time = document.createElement('span');
        time.textContent = 'Tick ' + entry.tick;
        button.append(swatch, label, time);
        button.addEventListener('click', () => focusAt(entry));
        buttons.set(entry, button);
        return button;
      }));
    },

    select(entry) {
      toggle.checked = true;
      selected = entry;
    },

    paint(tick, context, radarPoint, size) {
      paintTrajectories(tick, context, radarPoint, size);
      if (selected && (tick < selected.tick || tick >= selected.tick + 3 * tickRate)) {
        selected = undefined;
      }
      const nextStart = toggle.checked ? upperBound(events, tick - 3 * tickRate) : 0;
      const nextEnd = toggle.checked ? upperBound(events, tick) : 0;
      if (start !== nextStart || end !== nextEnd || paintedSelection !== selected) {
        buttons.get(paintedSelection)?.setAttribute('aria-pressed', 'false');
        buttons.get(selected)?.setAttribute('aria-pressed', 'true');
        paintedSelection = selected;
        start = nextStart;
        end = nextEnd;
        visible = events.slice(start, end);
        while (meshes.length < visible.length) {
          const mesh = new Mesh(geometry, materials.smoke);
          meshes.push(mesh);
          world.add(mesh);
        }
        meshes.forEach((mesh, index) => {
          const entry = visible[index];
          mesh.visible = Boolean(entry);
          if (!entry) return;
          mesh.position.fromArray(entry.position);
          mesh.material = materials[entry.kind];
          mesh.scale.setScalar(entry === selected ? 1.7 : 1);
          mesh.renderOrder = entry === selected ? 41 : 40;
        });
      }

      radarTargets = [];
      for (const entry of visible) {
        const [worldX, worldY] = entry.position;
        const [x, y] = radarPoint(worldX, worldY, size);
        if (x < 0 || y < 0 || x > size || y > size) continue;
        const focused = entry === selected;
        const radius = focused ? 6 : 4;
        radarTargets.push({ x, y, entry });
        context.beginPath();
        context.moveTo(x, y - radius);
        context.lineTo(x + radius, y);
        context.lineTo(x, y + radius);
        context.lineTo(x - radius, y);
        context.closePath();
        context.fillStyle = kinds[entry.kind].color;
        context.strokeStyle = focused ? '#fff' : '#111923';
        context.lineWidth = focused ? 2 : 1.25;
        context.fill();
        context.stroke();
      }
    },

    pick(x, y) {
      let closest = 8;
      let landing;
      for (const { x: pointX, y: pointY, entry } of radarTargets) {
        const distance = Math.hypot(x - pointX, y - pointY);
        if (distance < closest) {
          closest = distance;
          landing = entry;
        }
      }
      if (landing) focusAt(landing);
      return Boolean(landing);
    },

    close() { showPanel(false); },
    dispose() {
      showPanel(false);
      list.replaceChildren();
      clearTrajectories();
      geometry.dispose();
      for (const material of Object.values(materials)) material.dispose();
      for (const material of Object.values(lineMaterials)) material.dispose();
    },
  };
}
