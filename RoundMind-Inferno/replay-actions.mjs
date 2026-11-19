import { BufferGeometry, Group, LineBasicMaterial, LineLoop, Mesh, MeshBasicMaterial, OctahedronGeometry, Vector3 } from 'three';

const soundKinds = {
  fire: { color: '#ffb486', radius: 1150 },
  step: { color: '#78dec9', radius: 520 },
};

const firearmStyles = {
  awp: [150, 360, .22], ssg08: [155, 450, .17], scar20: [175, 450, .17], g3sg1: [175, 450, .17],
  deagle: [185, 510, .15], glock: [275, 800, .095], usp_silencer: [350, 860, .08],
  m4a1_silencer: [295, 670, .095],
};

function upperBound(events, tick) {
  let low = 0;
  let high = events.length;
  while (low < high) {
    const middle = (low + high) >>> 1;
    if (events[middle][0] <= tick) low = middle + 1;
    else high = middle;
  }
  return low;
}

function makeGunAudio() {
  let context;
  let output;
  let noise;
  const active = new Set();

  function stop() {
    for (const source of active) source.stop();
    active.clear();
  }

  return {
    async resume() {
      const Audio = window.AudioContext ?? window.webkitAudioContext;
      if (!Audio) return Promise.reject(new Error('Web Audio 不可用'));
      if (!context) {
        context = new Audio();
        output = context.createDynamicsCompressor();
        output.connect(context.destination);
        noise = context.createBuffer(1, Math.ceil(context.sampleRate * .25), context.sampleRate);
        const wave = noise.getChannelData(0);
        let seed = 20261119;
        for (let i = 0; i < wave.length; i++) {
          seed ^= seed << 13;
          seed ^= seed >>> 17;
          seed ^= seed << 5;
          wave[i] = (seed >>> 0) / 2147483648 - 1;
        }
      }
      return context.resume();
    },

    fire(weapon, distance) {
      if (context?.state !== 'running') return;
      const [low, high, duration] = firearmStyles[weapon] ?? [220, 620, .12];
      const amplitude = .5 / (1 + (distance / 650) ** 2);
      const now = context.currentTime;
      const source = context.createBufferSource();
      const filter = context.createBiquadFilter();
      const envelope = context.createGain();
      source.buffer = noise;
      filter.type = 'lowpass';
      filter.frequency.setValueAtTime(high * 3, now);
      filter.frequency.exponentialRampToValueAtTime(low, now + duration);
      envelope.gain.setValueAtTime(amplitude, now);
      envelope.gain.exponentialRampToValueAtTime(.0001, now + duration);
      source.connect(filter).connect(envelope).connect(output);
      source.addEventListener('ended', () => {
        active.delete(source);
        envelope.disconnect();
      }, { once: true });
      active.add(source);
      source.start(now);
      source.stop(now + duration);
    },

    stop,
    dispose() {
      stop();
      void context?.close().catch(() => {});
    },
  };
}

export function bindActions(group, tickRate, options, cameraPosition, refresh) {
  const menu = document.getElementById('sound-menu');
  const panel = document.getElementById('sound-panel');
  const ranges = document.getElementById('sound-ranges');
  const gunfire = document.getElementById('sound-gunfire');
  const status = document.getElementById('sound-status');
  const layer = new Group();
  group.add(layer);
  const ring = new BufferGeometry().setFromPoints(Array.from({ length: 48 }, (_, index) => {
    const angle = index / 48 * 2 * Math.PI;
    return new Vector3(Math.cos(angle), Math.sin(angle), 0);
  }));
  const point = new OctahedronGeometry(4);
  const materials = Object.fromEntries(Object.entries(soundKinds).map(([kind, { color }]) =>
    [kind, {
      range: new LineBasicMaterial({ color, transparent: true, opacity: .36, depthWrite: false }),
      point: new MeshBasicMaterial({ color, depthTest: false, depthWrite: false, toneMapped: false }),
    }]));
  const models = [];
  const audio = makeGunAudio();
  const origin = new Vector3();
  let sounds = [];
  let weaponActions = new Map();
  let first = -1;
  let end = -1;

  function showPanel(open) {
    panel.hidden = !open;
    menu.setAttribute('aria-expanded', String(open));
  }

  menu.addEventListener('click', () => showPanel(panel.hidden), options);
  panel.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      showPanel(false);
      menu.focus();
    }
  }, options);
  ranges.addEventListener('change', refresh, options);
  gunfire.addEventListener('change', () => {
    if (gunfire.checked) {
      void audio.resume().catch(() => {
        gunfire.checked = false;
        status.textContent = '浏览器无法启用枪声。';
      });
    } else {
      audio.stop();
    }
  }, options);

  return {
    setRound(actions) {
      weaponActions = new Map();
      sounds = [];
      first = end = -1;
      for (const event of actions ?? []) {
        const [, slot, kind, , position] = event;
        if (Object.hasOwn(soundKinds, kind) && position) sounds.push(event);
        if (kind !== 'fire' && kind !== 'reload') continue;
        if (!weaponActions.has(slot)) weaponActions.set(slot, { fire: [], reload: [] });
        weaponActions.get(slot)[kind].push(event);
      }
      ranges.disabled = !sounds.length;
      gunfire.disabled = !sounds.some(event => event[2] === 'fire');
      status.textContent = !Array.isArray(actions) ? '此回放缺少声音事件，请导入原始 Demo。' :
        !sounds.length ? '本回合无可定位的声音事件。' :
          sounds.some(event => event[2] === 'step') ? '' : '本回合没有记录到脚步事件。';
    },

    motion(slot, tick, weapon) {
      const actions = weaponActions.get(slot);
      if (!actions) return {};
      const shot = actions.fire[upperBound(actions.fire, tick) - 1];
      const reload = actions.reload[upperBound(actions.reload, tick) - 1];
      return {
        shot: shot?.[0] >= (reload?.[0] ?? -Infinity) && (!shot[5] || shot[5] === weapon) ?
          (tick - shot[0]) / tickRate : Infinity,
        reload: reload?.[0] >= (shot?.[0] ?? -Infinity) && (!reload[5] || reload[5] === weapon) ?
          (tick - reload[0]) / (reload[6] > reload[0] ? reload[6] - reload[0] : .9 * tickRate) : Infinity,
      };
    },

    play(fromTick, toTick) {
      if (!gunfire.checked) return;
      const start = upperBound(sounds, fromTick);
      const stop = upperBound(sounds, toTick);
      if (start === stop) return;
      const listener = cameraPosition();
      for (let index = start; index < stop; index++) {
        const [, , kind, weapon, position] = sounds[index];
        if (kind === 'fire') audio.fire(weapon, origin.fromArray(position).distanceTo(listener));
      }
    },

    paint(tick, radar, project, size) {
      const start = ranges.checked ? upperBound(sounds, tick - tickRate * .6) : 0;
      const stop = ranges.checked ? upperBound(sounds, tick) : 0;
      if (start !== first || stop !== end) {
        first = start;
        end = stop;
        while (models.length < stop - start) {
          const marker = new Group();
          marker.add(new Mesh(point, materials.step.point), new LineLoop(ring, materials.step.range));
          models.push(marker);
          layer.add(marker);
        }
        models.forEach((marker, index) => {
          const event = index + start < stop ? sounds[index + start] : null;
          marker.visible = Boolean(event);
          if (!event) return;
          const [, , kind, , position] = event;
          marker.position.fromArray(position);
          const [dot, circle] = marker.children;
          dot.material = materials[kind].point;
          dot.renderOrder = 35;
          circle.material = materials[kind].range;
          circle.scale.setScalar(soundKinds[kind].radius);
        });
      }
      radar.save();
      for (let index = start; index < stop; index++) {
        const [, , kind, , [x, y]] = sounds[index];
        const [centerX, centerY] = project(x, y, size);
        const { color, radius } = soundKinds[kind];
        const [edge] = project(x + radius, y, size);
        radar.beginPath();
        radar.arc(centerX, centerY, edge - centerX, 0, 2 * Math.PI);
        radar.strokeStyle = color;
        radar.globalAlpha = .55;
        radar.setLineDash([3, 4]);
        radar.stroke();
        radar.beginPath();
        radar.arc(centerX, centerY, 3, 0, 2 * Math.PI);
        radar.fillStyle = color;
        radar.globalAlpha = 1;
        radar.fill();
      }
      radar.restore();
    },

    stop: audio.stop,
    close() { showPanel(false); },
    dispose() {
      showPanel(false);
      audio.dispose();
      ring.dispose();
      point.dispose();
      for (const material of Object.values(materials)) {
        material.range.dispose();
        material.point.dispose();
      }
    },
  };
}
