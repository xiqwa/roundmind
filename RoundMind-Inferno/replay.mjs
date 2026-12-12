import { GreaterDepth, Group, MathUtils, Mesh, MeshBasicMaterial, Quaternion, Vector3 } from 'three';

const byId = id => document.getElementById(id);
const teamColor = { 2: '#ffc17b', 3: '#8ac7ff' };
const weaponNames = { ak47: 'AK-47', m4a1: 'M4A4', m4a1_silencer: 'M4A1-S', usp_silencer: 'USP-S', awp: 'AWP' };
const setText = (element, value) => {
  const text = String(value);
  if (element.textContent !== text) element.textContent = text;
};
const clockText = seconds => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;

// Values from this build's official resource/overviews/de_inferno.txt.
function radarPoint(x, y, size) {
  const scale = size / (1024 * 4.9);
  return [(x + 2087) * scale, (3870 - y) * scale];
}

/**
 * Cubic Hermite interpolation with tangents from the neighbouring samples (Catmull–Rom for uneven tick
 * spacing). Straight lerp between 4-tick samples makes strafing look robotic; the curve keeps the
 * acceleration that the real movement has.
 */
function hermite(p0, p1, p2, p3, t0, t1, t2, t3, u) {
  const span = t2 - t1;
  const m1 = t2 > t0 ? (p2 - p0) / (t2 - t0) * span : p2 - p1;
  const m2 = t3 > t1 ? (p3 - p1) / (t3 - t1) * span : p2 - p1;
  const u2 = u * u;
  const u3 = u2 * u;
  return (2 * u3 - 3 * u2 + 1) * p1 + (u3 - 2 * u2 + u) * m1 + (-2 * u3 + 3 * u2) * p2 + (u3 - u2) * m2;
}

const angleDelta = (from, to) => MathUtils.euclideanModulo(to - from + 180, 360) - 180;
const FALL_SECONDS = .55;
const fallAxis = new Vector3();
const fallTurn = new Quaternion();
const heading = new Quaternion();
const up = new Vector3(0, 0, 1);

function floorIndex(frames, tick) {
  let low = 0;
  let high = frames.length - 1;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (frames[middle][0] > tick) high = middle - 1;
    else low = middle;
  }
  return low;
}

export function bindReplay(data, templates, controls, weaponLibrary) {
  if (![2, 3].includes(data.version) || data.map !== 'de_inferno' || !data.rounds.length || !data.players.length) {
    throw new Error('录像数据不适用于当前官方 Inferno 场景');
  }
  const roster = byId('roster');
  const rosterList = byId('players');
  const free = byId('free-camera');
  const followButton = byId('follow-camera');
  const povButton = byId('pov-camera');
  const povStatus = byId('pov-status');
  const radar = byId('radar');
  const markers = byId('radar-markers');
  const radarContext = markers.getContext('2d');
  const feed = byId('kill-feed');
  const xrayButton = byId('xray');
  const timeline = byId('timeline');
  const play = byId('play-demo');
  const rounds = byId('round-select');
  const speed = byId('speed-select');
  const clock = byId('demo-clock');
  const seek = byId('seek-demo');
  const matchHud = byId('match-hud');
  const matchClock = byId('round-clock');
  const ctAlive = byId('ct-alive'), tAlive = byId('t-alive');
  const ctScore = byId('ct-score'), tScore = byId('t-score');
  const playerHud = byId('player-hud');
  const health = byId('player-health'), name = byId('player-name');
  const weaponText = byId('player-weapon'), ammo = byId('player-ammo'), money = byId('player-money');
  const tools = byId('hud-tools');
  const eventTrack = byId('event-track');
  const eventDetails = byId('event-details');
  const abort = new AbortController();
  const group = new Group();
  let roundIndex = 0;
  let round = data.rounds[roundIndex];
  let tick = round.live;
  let playing = false;
  let currentFrame;
  let selected = null;
  let previousPlayer = null;
  let view = 'pov';
  let xray = false;
  let lastFeedKey = '';
  const feedEntries = new Map();
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const cueAnimations = new WeakMap();
  function cue(element) {
    if (reduceMotion.matches || !element.animate) return;
    cueAnimations.get(element)?.cancel();
    cueAnimations.set(element, element.animate([
      { opacity: .55, translate: '0 5px' }, { opacity: 1, translate: '0 0' },
    ], { duration: 220, easing: 'cubic-bezier(.2,.75,.25,1)' }));
  }
  let radarTargets = [];
  let lastAliveCache;
  let openMarker = null;
  let rosterKey = '';
  let paintedTick = NaN;
  const matchStart = data.rounds[0].start;
  const matchEnd = data.rounds.at(-1).end;
  const matchDuration = Math.max(1, matchEnd - matchStart);
  const roundStarts = data.rounds.map(item => [item.start]);
  const totals = Array(data.players.length).fill(0);
  const scores = data.rounds.map(item => {
    const sides = { 2: 0, 3: 0 };
    const rows = item.frames[floorIndex(item.frames, item.live)][1];
    for (const [slot, team] of rows) sides[team] = Math.max(sides[team], totals[slot]);
    const winner = item.winner === 'CT' ? 3 : 2;
    for (const [slot, team] of rows) if (team === winner) totals[slot]++;
    return sides;
  });
  const xrayMaterials = Object.fromEntries([2, 3].map(team => [team, new MeshBasicMaterial({
    color: teamColor[team], transparent: true, opacity: .34, depthWrite: false, depthFunc: GreaterDepth,
    toneMapped: false, fog: false,
  })]));
  const players = data.players.map(({ id, name }, slot) => {
    const root = new Group();
    root.visible = false;
    root.userData.playerId = id;
    root.userData.slot = slot;
    root.userData.name = name;
    const models = { 2: templates.T.clone(), 3: templates.CT.clone() };
    const hand = new Group();
    root.add(hand);
    const morphs = { 2: [], 3: [] };
    const outlines = [];
    for (const model of Object.values(models)) {
      model.position.set(0, 0, 0);
      model.rotation.set(0, 0, 0);
      root.add(model);
    }
    for (const team of [2, 3]) {
      const surfaces = [];
      models[team].traverse(mesh => {
        if (mesh.morphTargetInfluences) morphs[team].push(mesh);
        if (mesh.morphTargetInfluences) surfaces.push(mesh);
      });
      for (const mesh of surfaces) {
        const overlay = new Mesh(mesh.geometry, xrayMaterials[team]);
        overlay.morphTargetInfluences = mesh.morphTargetInfluences;
        overlay.matrixAutoUpdate = false;
        overlay.matrix.copy(mesh.matrix);
        overlay.renderOrder = 30;
        overlay.visible = false;
        mesh.parent.add(overlay);
        outlines.push(overlay);
      }
    }
    group.add(root);
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = name;
    button.title = name;
    button.addEventListener('click', event => {
      selectPlayer(root);
      if (event.detail > 0) button.blur();
    }, { signal: abort.signal });
    return { root, models, morphs, button, outlines, hand, weaponId: null, viewWeapon: null };
  });
  const playerIndex = new Map(data.players.map((player, index) => [player.id, index]));

  function updateWeapon(player, name, side, amount) {
    if (!weaponLibrary) {
      // No static library: the first-person view can still use the official view models.
      player.weaponId = controls.resolveWeapon?.(name, side) ?? null;
      return;
    }
    const id = weaponLibrary.resolve(name, side);
    if (id !== player.weaponId) {
      player.weaponId = id;
      player.hand.clear();
      player.viewWeapon = null;
      if (id) Promise.all([weaponLibrary.load(id), weaponLibrary.loadArms()]).then(([model, arms]) => {
        if (!model || player.weaponId !== id || abort.signal.aborted) return;
        const world = model.clone();
        const category = model.userData.category;
        world.rotation.y = category === 'knife' ? 1.35 : .82;
        player.hand.add(world);
        player.viewWeapon = {
          weapon: model.clone(),
          arms: arms?.clone() ?? null,
        };
      }).catch(error => console.warn(error.message));
    }
    const [stand, crouch] = weaponLibrary.anchors[side === 2 ? 'T' : 'CT'];
    player.hand.position.set(
      MathUtils.lerp(stand[0], crouch[0], amount),
      MathUtils.lerp(stand[1], crouch[1], amount),
      MathUtils.lerp(stand[2], crouch[2], amount),
    );
  }

  function syncSelection() {
    free.setAttribute('aria-pressed', String(selected === null));
    followButton.setAttribute('aria-pressed', String(!!selected && view === 'follow'));
    povButton.setAttribute('aria-pressed', String(!!selected && view === 'pov'));
    for (const player of players) {
      player.button.setAttribute('aria-pressed', String(player.root === selected));
    }
    paintHud();
  }

  function selectPlayer(root) {
    controls.enterFollow();
    const changed = selected !== root;
    selected = previousPlayer = root;
    syncSelection();
    if (changed) cue(playerHud);
  }

  function setView(next) {
    view = next;
    const active = currentFrame[1].find(row => row[2] > 0);
    const root = selected ?? previousPlayer ?? (active ? players[active[0]].root : null);
    if (root) selectPlayer(root);
    cue(playerHud);
  }

  function toggleXray() {
    xray = !xray;
    xrayButton.setAttribute('aria-pressed', String(xray));
    for (const player of players) for (const outline of player.outlines) outline.visible = xray;
    currentFrame = null;
    paint();
  }

  function paintHud() {
    const counts = { 2: 0, 3: 0 };
    for (const [, team, hp] of currentFrame[1]) if (hp > 0) counts[team]++;
    setText(ctAlive, counts[3]);
    setText(tAlive, counts[2]);
    setText(ctScore, scores[roundIndex][3] + Number(tick >= round.end && round.winner === 'CT'));
    setText(tScore, scores[roundIndex][2] + Number(tick >= round.end && round.winner === 'T'));
    const planted = typeof round.plant === 'number' && tick >= round.plant;
    const clockOrigin = planted ? round.plant : round.live;
    const remaining = tick < round.live ? (round.live - tick) / data.tickRate :
      (planted ? 40 : 115) - (tick - clockOrigin) / data.tickRate;
    setText(matchClock, clockText(Math.max(0, Math.ceil(remaining))));
    if (matchClock.hasAttribute('data-planted') !== planted) {
      matchClock.toggleAttribute('data-planted', planted);
      if (planted) cue(matchClock);
    }
    const row = selected && currentFrame[1].find(state => state[0] === selected.userData.slot);
    playerHud.hidden = !row;
    money.hidden = !row || row[11] == null;
    if (row) {
      playerHud.style.setProperty('--player-color', teamColor[row[1]]);
      setText(health, row[2]);
      setText(name, selected.userData.name);
      setText(weaponText, row[2] > 0 ? row[9] ?? '' : '已阵亡');
      ammo.hidden = row[10] == null || !row[9] || /knife|dagger|bayonet|karambit|tanto/i.test(row[9]);
      if (!ammo.hidden) setText(ammo, row[10]);
      if (!money.hidden) setText(money, '$' + row[11]);
    }
    const size = markers.width;
    radarContext.clearRect(0, 0, size, size);
    radarTargets = [];
    for (const { root, button } of players) {
      if (!root.visible || !root.userData.alive) continue;
      const [x, y] = radarPoint(root.position.x, root.position.y, size);
      if (x < 0 || x > size || y < 0 || y > size) continue;
      radarTargets.push({ x, y, root });
      const focus = root === selected;
      const heading = -root.rotation.z;
      radarContext.save();
      radarContext.translate(x, y);
      radarContext.rotate(heading);
      radarContext.beginPath();
      radarContext.moveTo(focus ? 8 : 6, 0);
      radarContext.lineTo(-4, 4);
      radarContext.lineTo(-2, 0);
      radarContext.lineTo(-4, -4);
      radarContext.closePath();
      radarContext.fillStyle = button.dataset.side === 'T' ? teamColor[2] : teamColor[3];
      radarContext.fill();
      radarContext.strokeStyle = focus ? '#fff' : '#111923';
      radarContext.lineWidth = focus ? 1.8 : 1.2;
      radarContext.stroke();
      radarContext.restore();
    }
    povStatus.hidden = !selected || view !== 'pov';
    if (!povStatus.hidden) {
      const state = selected.userData.alive ? (selected.userData.duck >= .5 ? ' · 蹲姿' : '') : ' · 已阵亡或当前缺少视角';
      const label = `第一人称 · ${selected.userData.name}${state}`;
      if (povStatus.textContent !== label) povStatus.textContent = label;
    }

    const start = tick - 6 * data.tickRate;
    const recent = round.kills.filter(entry => entry[0] <= tick && entry[0] > start).slice(-5).reverse();
    const entryKeys = recent.map(([when, attacker, victim, weapon]) => `${when}:${attacker}:${victim}:${weapon}`);
    const key = entryKeys.join('|');
    if (key === lastFeedKey) return;
    lastFeedKey = key;
    feed.hidden = !recent.length;
    const nextKeys = new Set(entryKeys);
    for (const [entryKey, button] of feedEntries) {
      if (!nextKeys.has(entryKey)) {
        button.remove();
        feedEntries.delete(entryKey);
      }
    }
    recent.forEach(([eventTick, attacker, victim, weapon, headshot, penetrated], index) => {
      const entryKey = entryKeys[index];
      const existing = feedEntries.get(entryKey);
      if (existing) {
        if (feed.children[index] !== existing) feed.insertBefore(existing, feed.children[index] ?? null);
        return;
      }
      const button = document.createElement('button');
      button.className = 'kill-entry';
      button.type = 'button';
      const participant = (id, fallback) => {
        const label = document.createElement('span');
        const player = players[playerIndex.get(id)];
        label.textContent = player?.root.userData.name ?? fallback;
        label.dataset.side = player?.button.dataset.side ?? '';
        return label;
      };
      const icon = document.createElement('span');
      icon.className = 'weapon';
      icon.textContent = weaponNames[weapon] ?? weapon.replaceAll('_', ' ').toUpperCase();
      const marks = [icon];
      if (penetrated) {
        const wallbang = document.createElement('span');
        wallbang.className = 'wallbang';
        wallbang.textContent = '穿';
        wallbang.title = '穿透击杀';
        marks.push(wallbang);
      }
      if (headshot) {
        const mark = document.createElement('span');
        mark.className = 'headshot';
        mark.title = '爆头';
        marks.push(mark);
      }
      button.append(participant(attacker, '环境'), ...marks, participant(victim, '未知'));
      button.title = `跳到击杀 Tick ${eventTick}`;
      button.addEventListener('click', () => {
        setPlaying(false);
        tick = eventTick;
        paint();
      });
      feedEntries.set(entryKey, button);
      feed.insertBefore(button, feed.children[index] ?? null);
    });
  }

  /**
   * Bodies stay where the player died for the rest of the round, as in game. The model buckles at the knees and
   * falls away from the killer, pivoting on the feet.
   */
  function poseCorpse(player, side) {
    const { root, morphs, hand, outlines } = player;
    const id = root.userData.playerId;
    if (player.corpse?.round !== round || player.corpse.tick > tick) {
      player.corpse = null;
      const kill = round.kills.findLast(entry => entry[2] === id && entry[0] <= tick);
      if (!kill) return false;
      const deathTick = kill[0];
      let index = floorIndex(round.frames, deathTick);
      let last = null;
      for (; index >= 0 && !last; index--) {
        last = round.frames[index][1].find(item => item[0] === root.userData.slot && item[2] > 0);
      }
      if (!last) return false;
      const attacker = kill[1] && playerIndex.has(kill[1]) ? poseAt(playerIndex.get(kill[1]), deathTick) : null;
      let dx = attacker ? last[3] - attacker.x : -Math.cos(MathUtils.degToRad(last[6]));
      let dy = attacker ? last[4] - attacker.y : -Math.sin(MathUtils.degToRad(last[6]));
      const length = Math.hypot(dx, dy) || 1;
      dx /= length;
      dy /= length;
      player.corpse = { round, tick: deathTick, row: last, direction: [dx, dy] };
    }
    const { row, direction, tick: deathTick } = player.corpse;
    const age = (tick - deathTick) / data.tickRate;
    const buckle = MathUtils.clamp(age / .18, 0, 1);
    const falling = MathUtils.clamp((age - .06) / FALL_SECONDS, 0, 1);
    // Accelerating fall with a small bounce when the body hits the floor.
    const bounce = falling >= 1 ? 0 : Math.max(0, Math.sin((falling - .82) / .18 * Math.PI)) * .08;
    const angle = (Math.PI / 2) * (falling ** 2) - bounce;
    root.position.set(row[3], row[4], row[5]);
    heading.setFromAxisAngle(up, MathUtils.degToRad(row[6]));
    fallAxis.set(-direction[1], direction[0], 0);
    fallTurn.setFromAxisAngle(fallAxis, -angle);
    root.quaternion.multiplyQuaternions(fallTurn, heading);
    root.userData.duck = 1;
    const amount = MathUtils.lerp(row[8], 1, buckle);
    for (const mesh of morphs[side]) mesh.morphTargetInfluences[0] = amount;
    hand.visible = false;
    for (const outline of outlines) outline.visible = false;
    return true;
  }

  /** Interpolated pose of one player at any tick of the current round (for effects and the view model). */
  function poseAt(slot, atTick) {
    const frames = round.frames;
    const index = floorIndex(frames, atTick);
    const frame = frames[index];
    const row = frame?.[1].find(item => item[0] === slot && item[2] > 0);
    if (!row) return null;
    const next = frames[index + 1];
    const following = next?.[1].find(item => item[0] === slot && item[2] > 0 && item[1] === row[1]);
    const fraction = following ? MathUtils.clamp((atTick - frame[0]) / Math.max(1, next[0] - frame[0]), 0, 1) : 0;
    const mix = column => following ? MathUtils.lerp(row[column], following[column], fraction) : row[column];
    const yaw = following ? row[6] + angleDelta(row[6], following[6]) * fraction : row[6];
    return {
      x: mix(3), y: mix(4), z: mix(5), yaw: MathUtils.degToRad(yaw), pitch: MathUtils.degToRad(mix(7)),
      duck: mix(8), weapon: row[9], zoom: row[12] ?? 0, punchPitch: row[13] ?? 0, punchYaw: row[14] ?? 0,
    };
  }

  // Events for the first-person weapon. Playing forward collects everything between the last painted tick and
  // the current one; any jump (seek, round change, new player) resets the view model instead.
  let eventTick = null;
  let eventSlot = null;
  let eventRound = null;
  let viewQueue = [];
  let viewReset = true;
  function collectViewEvents() {
    const slot = selected && view === 'pov' ? selected.userData.slot : null;
    const forward = eventTick !== null && eventRound === round && eventSlot === slot && tick >= eventTick &&
      tick - eventTick < data.tickRate * 1.5;
    if (!forward) {
      viewQueue = [];
      viewReset = true;
    } else if (slot !== null && tick > eventTick) {
      for (const [shotTick, shooter, weapon, silenced] of round.shots ?? []) {
        if (shooter === slot && shotTick > eventTick && shotTick <= tick) {
          viewQueue.push({ tick: shotTick, kind: 'shoot', weapon, silenced: !!silenced });
        }
      }
      for (const [actionTick, actor, kind, detail] of round.actions ?? []) {
        if (actor !== slot || actionTick <= eventTick || actionTick > tick) continue;
        if (kind === 'reload') viewQueue.push({ tick: actionTick, kind: 'reload' });
        else if (kind === 'equip') viewQueue.push({ tick: actionTick, kind: 'draw', weapon: detail });
        else if (kind === 'plant') viewQueue.push({ tick: actionTick, kind: 'shoot', weapon: 'c4' });
      }
      viewQueue.sort((a, b) => a.tick - b.tick);
    }
    eventTick = tick;
    eventSlot = slot;
    eventRound = round;
  }

  let lastSpeedZ = 0;
  /** What the view model and the first-person camera need this frame. */
  function viewState() {
    const slot = selected?.userData.slot;
    const reset = viewReset;
    const events = viewQueue;
    viewReset = false;
    viewQueue = [];
    if (slot === undefined || !selected.userData.alive) return { reset, events, alive: false, blind: blindAt(slot) };
    const span = 4;
    const before = poseAt(slot, tick - span);
    const after = poseAt(slot, tick + span);
    let speed = 0;
    let speedZ = 0;
    if (before && after) {
      const seconds = 2 * span / data.tickRate;
      speed = Math.hypot(after.x - before.x, after.y - before.y) / seconds;
      speedZ = (after.z - before.z) / seconds;
      if (speed > 600) speed = 0; // teleport or respawn
    }
    const landed = lastSpeedZ < -160 && speedZ > -30;
    const landingSpeed = lastSpeedZ;
    lastSpeedZ = speedZ;
    return {
      reset, events, alive: true, speed, speedZ, landed, landingSpeed,
      zoom: selected.userData.zoom ?? 0, punch: selected.userData.punch ?? [0, 0],
      blind: blindAt(slot),
    };
  }

  /** Flash blindness of a player: full white while more than ~2.5 s remain, then fading out. */
  function blindAt(slot) {
    if (slot === undefined || slot === null) return { amount: 0, start: null };
    let amount = 0;
    let start = null;
    for (const [blindTick, victim, duration] of round.blinds ?? []) {
      if (victim !== slot || blindTick > tick) continue;
      const elapsed = (tick - blindTick) / data.tickRate;
      const remaining = duration - elapsed;
      if (remaining <= 0) continue;
      const value = MathUtils.clamp(remaining / 2.5, 0, 1);
      if (value > amount) {
        amount = value;
        start = blindTick;
      }
    }
    return { amount, start };
  }

  function pov() {
    if (!selected || view !== 'pov') return null;
    if (selected.userData.alive) {
      return {
        x: selected.position.x, y: selected.position.y, z: selected.position.z,
        yaw: selected.rotation.z, pitch: selected.userData.pitch, duck: selected.userData.duck,
        punch: selected.userData.punch ?? [0, 0],
      };
    }
    const slot = selected.userData.slot;
    if (lastAliveCache?.round !== round || lastAliveCache.slot !== slot) {
      const frames = [];
      for (const [time, rows] of round.frames) {
        const row = rows.find(item => item[0] === slot && item[2] > 0);
        if (row) frames.push([time, row]);
      }
      lastAliveCache = { round, slot, frames };
    }
    const { frames } = lastAliveCache;
    if (!frames.length || tick < frames[0][0]) return null;
    const [, , , x, y, z, yaw, pitch, duck] = frames[floorIndex(frames, tick)][1];
    return { x, y, z, yaw: MathUtils.degToRad(yaw), pitch: MathUtils.degToRad(pitch), duck };
  }

  function paint() {
    const frameIndex = floorIndex(round.frames, tick);
    const frame = round.frames[frameIndex];
    const next = round.frames[frameIndex + 1];
    const fraction = next ? MathUtils.clamp((tick - frame[0]) / (next[0] - frame[0]), 0, 1) : 0;
    if (currentFrame !== frame) {
      currentFrame = frame;
      for (const player of players) player.root.visible = false;
      const ordered = [...frame[1]].sort((left, right) => left[1] - right[1] || left[0] - right[0]);
      const order = ordered.map(row => `${row[0]}:${row[1]}`).join(',');
      if (order !== rosterKey) {
        rosterKey = order;
        rosterList.replaceChildren(...ordered.map(row => players[row[0]].button));
      }
    }
    const previous = round.frames[frameIndex - 1];
    const after = round.frames[frameIndex + 2];
    const aliveRow = (sample, slot, side) => sample?.[1].find(row => row[0] === slot && row[1] === side && row[2] > 0);
    for (const row of frame[1]) {
      const [slot, side, hp, x, y, z, yaw, pitch, duck, weapon] = row;
      const player = players[slot];
      const { root, models, morphs, button, hand } = player;
      const alive = hp > 0;
      root.userData.alive = alive;
      models[2].visible = side === 2;
      models[3].visible = side === 3;
      const team = side === 2 ? 'T' : 'CT';
      if (button.dataset.side !== team) button.dataset.side = team;
      if (button.dataset.alive !== String(alive)) button.dataset.alive = String(alive);
      if (!alive) {
        root.visible = poseCorpse(player, side);
        continue;
      }
      root.visible = hand.visible = true;
      for (const outline of player.outlines) outline.visible = xray;
      const following = aliveRow(next, slot, side);
      let amount = duck;
      let lookPitch = pitch;
      let lookYaw = yaw;
      let punchPitch = row[13] ?? 0;
      let punchYaw = row[14] ?? 0;
      if (following && next[0] - frame[0] <= data.sampleStep * 2 &&
          Math.hypot(x - following[3], y - following[4], z - following[5]) < 96) {
        const near = (sample, candidate) => candidate && Math.abs(sample[0] - frame[0]) <= data.sampleStep * 4 &&
          Math.hypot(candidate[3] - x, candidate[4] - y, candidate[5] - z) < 192;
        const before = aliveRow(previous, slot, side);
        const later = aliveRow(after, slot, side);
        const [p0, t0] = near(previous ?? frame, before) ? [before, previous[0]] : [row, frame[0]];
        const [p3, t3] = near(after ?? next, later) ? [later, after[0]] : [following, next[0]];
        const curve = index => hermite(p0[index], row[index], following[index], p3[index], t0, frame[0], next[0], t3, fraction);
        root.position.set(curve(3), curve(4), curve(5));
        // Angles: unwrap around the current yaw so the curve never spins the long way round.
        const y0 = yaw + angleDelta(yaw, p0[6]);
        const y2 = yaw + angleDelta(yaw, following[6]);
        const y3 = y2 + angleDelta(following[6], p3[6]);
        lookYaw = hermite(y0, yaw, y2, y3, t0, frame[0], next[0], t3, fraction);
        lookPitch = MathUtils.clamp(curve(7), -89, 89);
        amount = MathUtils.clamp(MathUtils.lerp(duck, following[8], fraction), 0, 1);
        punchPitch = MathUtils.lerp(punchPitch, following[13] ?? 0, fraction);
        punchYaw = MathUtils.lerp(punchYaw, following[14] ?? 0, fraction);
      } else {
        root.position.set(x, y, z);
      }
      root.rotation.set(0, 0, MathUtils.degToRad(lookYaw));
      root.userData.duck = amount;
      root.userData.punch = [punchPitch, punchYaw];
      root.userData.zoom = row[12] ?? 0;
      updateWeapon(player, weapon, side, amount);
      root.userData.pitch = MathUtils.degToRad(lookPitch);
      // The third-person weapon follows where the player looks.
      hand.rotation.y = root.userData.pitch * .85;
      for (const mesh of morphs[side]) mesh.morphTargetInfluences[0] = amount;
      const stance = amount >= .5 ? 'crouch' : 'stand';
      if (button.dataset.stance !== stance) button.dataset.stance = stance;
    }
    const displayTick = Math.floor(tick);
    if (paintedTick !== displayTick) {
      paintedTick = displayTick;
      const seconds = Math.floor(Math.abs(displayTick - round.live) / data.tickRate);
      const time = clockText(seconds);
      clock.value = `${displayTick < round.live ? '准备 ' : ''}${time} · Tick ${displayTick}`;
      seek.value = String(displayTick);
      seek.style.setProperty('--seek-progress', `${100 * (displayTick - matchStart) / matchDuration}%`);
    }
    paintHud();
    collectViewEvents();
  }

  function showRound(index, requestedTick) {
    roundIndex = index;
    round = data.rounds[index];
    tick = requestedTick ?? round.live;
    currentFrame = null;
    paintedTick = NaN;
    rounds.value = String(index);
    paint();
  }

  function seekAt(requestedTick) {
    const index = floorIndex(roundStarts, requestedTick);
    const destination = data.rounds[index];
    const target = MathUtils.clamp(requestedTick, destination.start, destination.end);
    if (index !== roundIndex) showRound(index, target);
    else {
      tick = target;
      paint();
    }
  }

  function setPlaying(value) {
    playing = value;
    play.textContent = value ? '暂停' : '播放';
    play.setAttribute('aria-pressed', String(value));
  }

  function freeCamera() {
    selected = null;
    syncSelection();
  }

  function togglePlayback() {
    if (!playing && tick >= round.end) {
      if (roundIndex < data.rounds.length - 1) showRound(roundIndex + 1, data.rounds[roundIndex + 1].start);
      else showRound(0);
    }
    setPlaying(!playing);
  }

  const events = [];
  const getName = id => data.players[playerIndex.get(id)]?.name ?? '环境';
  for (const [index, item] of data.rounds.entries()) {
    rounds.add(new Option(String(item.number), String(index)));
    const addEvent = (eventTick, title, kind) => events.push({ eventTick, title, kind, round: item.number });
    addEvent(item.start, `第 ${item.number} 回合开始`, 'start');
    if (typeof item.plant === 'number') addEvent(item.plant, '安包', 'plant');
    for (const [eventTick, attacker, victim] of item.kills) {
      addEvent(eventTick, `${getName(attacker)} → ${getName(victim)}`, 'kill');
    }
  }
  events.sort((a, b) => a.eventTick - b.eventTick);

  function icon(kind) {
    const mark = document.createElement('span');
    mark.className = `event-icon ${kind}`;
    mark.setAttribute('aria-hidden', 'true');
    return mark;
  }

  function closeEvents(restoreFocus = false) {
    if (openMarker) {
      openMarker.setAttribute('aria-expanded', 'false');
      if (restoreFocus) openMarker.focus();
      openMarker = null;
    }
    eventDetails.hidden = true;
    eventDetails.replaceChildren();
  }

  function jumpToEvent(entry) {
    setPlaying(false);
    seekAt(entry.eventTick);
  }

  function showEvents(marker, items) {
    const alreadyOpen = marker === openMarker;
    closeEvents();
    if (alreadyOpen) return;
    setPlaying(false);
    openMarker = marker;
    marker.setAttribute('aria-expanded', 'true');
    const heading = document.createElement('strong');
    const firstRound = items[0].round;
    const lastRound = items.at(-1).round;
    heading.textContent = firstRound === lastRound
      ? `第 ${firstRound} 回合 · ${items.length} 个事件`
      : `第 ${firstRound}–${lastRound} 回合 · ${items.length} 个事件`;
    eventDetails.append(heading);
    for (const entry of items) {
      const row = document.createElement('button');
      row.className = 'event-choice';
      row.type = 'button';
      const title = document.createElement('span');
      title.textContent = entry.title;
      const time = document.createElement('span');
      time.textContent = `Tick ${entry.eventTick}`;
      row.append(icon(entry.kind), title, time);
      row.addEventListener('click', () => {
        jumpToEvent(entry);
        closeEvents(true);
      });
      eventDetails.append(row);
    }
    eventDetails.hidden = false;
    const panel = timeline.getBoundingClientRect();
    const anchor = marker.getBoundingClientRect();
    const width = eventDetails.offsetWidth;
    const center = anchor.left - panel.left + anchor.width / 2;
    eventDetails.style.left = `${MathUtils.clamp(center - width / 2, 8, panel.width - width - 8)}px`;
    eventDetails.querySelector('button').focus();
  }

  function drawEventTrack() {
    const width = eventTrack.clientWidth;
    if (width < 36) return;
    closeEvents();
    const groups = [];
    const binWidth = 43;
    for (const entry of events) {
      const x = MathUtils.clamp((entry.eventTick - matchStart) * width / matchDuration, 18, width - 18);
      const previous = groups.at(-1);
      if (previous && x - previous.x < binWidth) previous.items.push(entry);
      else groups.push({ x, items: [entry] });
    }
    eventTrack.replaceChildren(...groups.map(({ x, items }) => {
      const marker = document.createElement('button');
      const kind = items.some(item => item.kind === 'plant') ? 'plant' :
        items.some(item => item.kind === 'kill') ? 'kill' : 'start';
      marker.type = 'button';
      marker.className = `event-mark ${kind}`;
      marker.style.left = `${x}px`;
      marker.append(icon(kind));
      if (items.length > 1) {
        const count = document.createElement('span');
        count.className = 'event-count';
        count.textContent = items.length;
        marker.append(count);
        marker.title = `查看附近的 ${items.length} 个事件`;
        marker.setAttribute('aria-expanded', 'false');
        marker.setAttribute('aria-controls', eventDetails.id);
        marker.addEventListener('click', () => showEvents(marker, items));
      } else {
        marker.title = `${items[0].title} · Tick ${items[0].eventTick}`;
        marker.addEventListener('click', () => jumpToEvent(items[0]));
      }
      marker.setAttribute('aria-label', marker.title);
      return marker;
    }));
  }
  const options = { signal: abort.signal };
  document.addEventListener('pointerdown', event => {
    if (openMarker && !eventDetails.contains(event.target) && !eventTrack.contains(event.target)) closeEvents();
  }, options);
  eventDetails.addEventListener('keydown', event => {
    if (event.key === 'Escape') closeEvents(true);
  }, options);
  free.addEventListener('click', controls.leaveFollow, options);
  followButton.addEventListener('click', () => setView('follow'), options);
  povButton.addEventListener('click', () => setView('pov'), options);
  xrayButton.addEventListener('click', toggleXray, options);
  markers.addEventListener('click', event => {
    const rect = markers.getBoundingClientRect();
    const x = (event.clientX - rect.left) * markers.width / rect.width;
    const y = (event.clientY - rect.top) * markers.height / rect.height;
    let closest = 11;
    let player;
    for (const target of radarTargets) {
      const distance = Math.hypot(x - target.x, y - target.y);
      if (distance >= closest) continue;
      closest = distance;
      player = target.root;
    }
    if (player) selectPlayer(player);
  }, options);
  rounds.addEventListener('change', () => showRound(Number(rounds.value)), options);
  seek.addEventListener('input', () => {
    setPlaying(false);
    seekAt(Number(seek.value));
  }, options);
  tools.addEventListener('click', () => {
    tools.setAttribute('aria-expanded', String(document.body.classList.toggle('tools-open')));
  }, options);
  play.addEventListener('click', togglePlayback, options);
  roster.hidden = timeline.hidden = radar.hidden = false;
  matchHud.hidden = false;
  document.body.classList.add('spectating');
  const eventResize = new ResizeObserver(drawEventTrack);
  eventResize.observe(eventTrack);
  drawEventTrack();
  seek.min = String(matchStart);
  seek.max = String(matchEnd);
  xrayButton.setAttribute('aria-pressed', 'false');
  showRound(0);
  const first = currentFrame[1].find(row => row[1] === 2 && row[2] > 0);
  if (first) selected = previousPlayer = players[first[0]].root;
  syncSelection();
  setPlaying(false);

  return {
    group,
    get following() { return selected; },
    get firstPerson() { return !!selected && view === 'pov'; },
    get viewWeapon() {
      return selected?.userData.alive && view === 'pov' ? players[selected.userData.slot].viewWeapon : null;
    },
    get viewWeaponId() {
      return selected?.userData.alive && view === 'pov' ? players[selected.userData.slot].weaponId : null;
    },
    get round() { return round; },
    get tick() { return tick; },
    get tickRate() { return data.tickRate; },
    get povSlot() { return selected && view === 'pov' && selected.userData.alive ? selected.userData.slot : null; },
    get version() { return data.version; },
    get timeScale() { return playing ? Number(speed.value) : 0; },
    poseAt,
    viewState,
    collectViewEvents,
    pov,
    toggleView() { setView(view === 'pov' && selected ? 'follow' : 'pov'); },
    /**
     * 深链定位：跳到含该 tick 的回合与 tick，选中选手并切换视角。
     * 找不到的项保持默认状态并写进 problems，不抛错。
     */
    openAt({ tick: wantedTick, player: wantedName, view: wantedView, paused = true }) {
      const problems = [];
      if (Number.isInteger(wantedTick)) {
        seekAt(MathUtils.clamp(wantedTick, matchStart, matchEnd));
        if (Math.floor(tick) !== wantedTick) {
          problems.push(`Tick ${wantedTick} 不在任何回合内（本场 ${matchStart}–${matchEnd}），已停在第 ${round.number} 回合 Tick ${Math.floor(tick)}`);
        }
      } else if (wantedTick !== undefined) {
        problems.push('tick 参数不是整数，停在第 1 回合开局');
      }
      if (wantedName) {
        const lower = wantedName.toLowerCase();
        const found = players.find(player => player.root.userData.name === wantedName) ??
          players.find(player => player.root.userData.name.toLowerCase() === lower);
        if (found) selectPlayer(found.root);
        else problems.push(`找不到选手「${wantedName}」，可选：${data.players.map(player => player.name).join('、')}`);
      }
      if (wantedView === 'pov' || wantedView === 'follow') setView(wantedView);
      else if (wantedView) problems.push(`view 参数只支持 pov 或 follow，收到「${wantedView}」`);
      if (selected && !currentFrame[1].some(row => row[0] === selected.userData.slot && row[2] > 0)) {
        problems.push(`${selected.userData.name} 在这一刻已阵亡或不在场`);
      }
      setPlaying(!paused);
      return {
        round: round.number, tick: Math.floor(tick), player: selected?.userData.name ?? null,
        view: selected ? view : 'free', paused: !playing, problems,
      };
    },
    toggleXray,
    freeCamera,
    togglePlayback,
    seekBy(seconds) { seekAt(MathUtils.clamp(tick + seconds * data.tickRate, matchStart, matchEnd)); },
    selectNumber(index) {
      const active = [...currentFrame[1]].sort((a, b) => b[1] - a[1] || a[0] - b[0])[index];
      if (active) selectPlayer(players[active[0]].root);
    },
    step(seconds) {
      if (!playing) return;
      tick += seconds * data.tickRate * Number(speed.value);
      if (tick >= round.end) {
        if (roundIndex < data.rounds.length - 1) {
          const next = data.rounds[roundIndex + 1];
          showRound(roundIndex + 1, Math.min(next.start + tick - round.end, next.end));
          return;
        }
        tick = round.end;
        setPlaying(false);
      }
      paint();
    },
    dispose() {
      abort.abort();
      eventResize.disconnect();
      closeEvents();
      rosterList.replaceChildren();
      rounds.replaceChildren();
      eventTrack.replaceChildren();
      feed.replaceChildren();
      roster.hidden = timeline.hidden = radar.hidden = feed.hidden = true;
      matchHud.hidden = playerHud.hidden = money.hidden = true;
      document.body.classList.remove('spectating', 'tools-open');
      tools.setAttribute('aria-expanded', 'false');
      for (const material of Object.values(xrayMaterials)) material.dispose();
    },
  };
}
