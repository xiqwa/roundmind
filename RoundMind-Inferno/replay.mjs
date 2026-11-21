import { GreaterDepth, Group, MathUtils, Mesh, MeshBasicMaterial, SkinnedMesh } from 'three';
import { bindLandings } from './landings.mjs';
import { bindScoreboard, playerAvatar } from './scoreboard.mjs';
import { bindActions } from './replay-actions.mjs';
import { bindPlayerMotion, canInterpolateRow, clonePlayerModel, disposePlayerSkins, poseWeaponBone, trackPlayerMotion } from './motion.mjs';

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

export function validateReplay(data) {
  if (data?.version !== 2 || data.map !== 'de_inferno' ||
      !Number.isFinite(data.tickRate) || data.tickRate <= 0 ||
      !Number.isFinite(data.sampleStep) || data.sampleStep <= 0 ||
      !Array.isArray(data.rounds) || !data.rounds.length || !Array.isArray(data.players) || !data.players.length ||
      data.players.some(player => typeof player?.id !== 'string' || typeof player.name !== 'string') ||
      data.rounds.some(round => !Array.isArray(round?.frames) || !round.frames.length || !Array.isArray(round.kills))) {
    throw new Error('请选择此查看器生成的 Inferno 回放缓存');
  }
  return data;
}

export function bindReplay(data, templates, controls, weaponLibrary) {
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
  const armor = byId('player-armor'), avatar = byId('player-avatar');
  const replayKeys = byId('replay-keys');
  const weaponText = byId('player-weapon'), ammo = byId('player-ammo'), money = byId('player-money');
  const tools = byId('hud-tools');
  const eventTrack = byId('event-track');
  const eventDetails = byId('event-details');
  const landingMenu = byId('landing-menu');
  const landingPanel = byId('landing-panel');
  const soundMenu = byId('sound-menu');
  const soundPanel = byId('sound-panel');
  const abort = new AbortController();
  const options = { signal: abort.signal };
  const group = new Group();
  const landings = bindLandings(group, data.tickRate, options, focusLanding, paintHud);
  const actions = bindActions(group, data.tickRate, options, controls.cameraPosition, paintHud);
  let roundIndex = 0;
  let round = data.rounds[roundIndex];
  let tick = round.live;
  let playing = false;
  let currentFrame;
  let followingRows = new Map();
  let motionTrack;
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
  const lastAliveCache = new Map();
  const roundDeaths = new Map();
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
    const models = { 2: clonePlayerModel(templates.T), 3: clonePlayerModel(templates.CT) };
    const hand = new Group();
    root.add(hand);
    const animate = { 2: bindPlayerMotion(models[2]), 3: bindPlayerMotion(models[3]) };
    const grip = { 2: poseWeaponBone(models[2]), 3: poseWeaponBone(models[3]) };
    const ground = Object.values(models).flatMap(model => [model.getObjectByName('foot-shadow'), model.getObjectByName('foot-ring')]);
    const outlines = [];
    for (const model of Object.values(models)) {
      model.position.set(0, 0, 0);
      model.rotation.set(0, 0, 0);
      root.add(model);
    }
    for (const team of [2, 3]) {
      const surfaces = [];
      models[team].traverse(mesh => {
        if (mesh.isSkinnedMesh || mesh.morphTargetInfluences) surfaces.push(mesh);
      });
      for (const mesh of surfaces) {
        const overlay = mesh.isSkinnedMesh ? new SkinnedMesh(mesh.geometry, xrayMaterials[team]) : new Mesh(mesh.geometry, xrayMaterials[team]);
        if (mesh.isSkinnedMesh) {
          overlay.bind(mesh.skeleton, mesh.bindMatrix);
          overlay.boundingSphere = mesh.boundingSphere;
        } else overlay.morphTargetInfluences = mesh.morphTargetInfluences;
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
    return { root, models, animate, button, outlines, hand, grip, ground, weaponId: null, viewWeapon: null };
  });
  const playerIndex = new Map(data.players.map((player, index) => [player.id, index]));
  const scoreboard = bindScoreboard(data, playerIndex, options, slot => selectPlayer(players[slot].root));
  let avatarSlot;

  function updateWeapon(player, name, side, amount) {
    if (!weaponLibrary) return;
    const id = weaponLibrary.resolve(name, side);
    const grip = player.grip[side];
    const mount = grip ?? player.root;
    if (player.hand.parent !== mount) mount.add(player.hand);
    if (id !== player.weaponId) {
      player.weaponId = id;
      player.hand.clear();
      player.viewWeapon = null;
      if (id) Promise.all([weaponLibrary.load(id), weaponLibrary.loadArms()]).then(([model, arms]) => {
        if (!model || player.weaponId !== id || abort.signal.aborted) return;
        const world = model.clone();
        const { category, bounds } = model.userData;
        if (player.hand.parent === player.root) world.rotation.y = category === 'knife' ? 1.35 : .62;
        else {
          const gripX = MathUtils.lerp(bounds.rear, bounds.front, category === 'long' ? .3 : .28);
          const gripZ = MathUtils.lerp(bounds.bottom, bounds.top, .3);
          world.position.set((category === 'long' || category === 'pistol' ? -5 : -2) - gripX,
            -bounds.lateral, (category === 'long' || category === 'pistol' ? -3 : 0) - gripZ);
        }
        player.hand.add(world);
        player.viewWeapon = {
          weapon: model.clone(),
          arms: arms?.clone() ?? null,
        };
        controls.invalidate();
      }).catch(error => console.warn(error.message));
    }
    if (grip) {
      player.hand.position.set(0, 0, 0);
      return;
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
    controls.invalidate();
  }

  function paintHud() {
    controls.invalidate();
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
    scoreboard.update(currentFrame, roundIndex, tick, row?.[0]);
    playerHud.hidden = !row;
    money.hidden = !row || row[11] == null;
    if (row) {
      playerHud.style.setProperty('--player-color', teamColor[row[1]]);
      setText(health, row[2]);
      setText(name, selected.userData.name);
      if (avatarSlot !== row[0]) {
        avatarSlot = row[0];
        playerAvatar(avatar, data.players[avatarSlot]);
      }
      armor.hidden = row[13] == null;
      if (!armor.hidden) setText(armor, row[13]);
      setText(weaponText, row[2] > 0 ? row[9] ?? '' : '已阵亡');
      ammo.hidden = row[10] == null || !row[9] || /knife|dagger|bayonet|karambit|tanto/i.test(row[9]);
      if (!ammo.hidden) setText(ammo, row[10]);
      if (!money.hidden) setText(money, '$' + row[11]);
    }
    const size = markers.width;
    radarContext.clearRect(0, 0, size, size);
    radarTargets = [];
    for (const { root, button } of players) {
      if (!root.userData.alive) continue;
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
    actions.paint(tick, radarContext, radarPoint, size);
    landings.paint(tick, radarContext, radarPoint, size);
    povStatus.hidden = !selected || view !== 'pov';
    if (!povStatus.hidden) {
      const isAlive = selected.userData.alive;
      const state = isAlive ? (selected.userData.duck >= .5 ? ' · 蹲姿' : '') :
        playerPose() ? ' · 已阵亡，停在最后记录的位置' : ' · 此时刻缺少视角';
      povStatus.toggleAttribute('data-unavailable', !isAlive);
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
    recent.forEach(([eventTick, attacker, victim, weapon], index) => {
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
      button.append(participant(attacker, '环境'), icon, participant(victim, '未知'));
      button.title = `跳到击杀 Tick ${eventTick}`;
      button.addEventListener('click', () => {
        setPlaying(false);
        seekAt(eventTick);
      });
      feedEntries.set(entryKey, button);
      feed.insertBefore(button, feed.children[index] ?? null);
    });
  }

  function playerPose() {
    if (!selected) return null;
    if (selected.userData.alive) {
      return {
        x: selected.position.x, y: selected.position.y, z: selected.position.z,
        yaw: selected.rotation.z, pitch: selected.userData.pitch, duck: selected.userData.duck,
        zoom: selected.userData.zoom, weapon: selected.userData.weapon,
      };
    }
    const row = lastAliveRow(selected.userData.slot, tick);
    if (!row) return null;
    const [, , , x, y, z, yaw, pitch, duck] = row;
    return { x, y, z, yaw: MathUtils.degToRad(yaw), pitch: MathUtils.degToRad(pitch), duck, zoom: 0 };
  }

  function lastAliveRow(slot, time) {
    if (!lastAliveCache.has(slot)) {
      const frames = [];
      for (const [frameTick, rows] of round.frames) {
        const row = rows.find(item => item[0] === slot && item[2] > 0);
        if (row) frames.push([frameTick, row]);
      }
      lastAliveCache.set(slot, frames);
    }
    const frames = lastAliveCache.get(slot);
    return frames.length && time >= frames[0][0] ? frames[floorIndex(frames, time)][1] : null;
  }

  function paint() {
    const frameIndex = floorIndex(round.frames, tick);
    const frame = round.frames[frameIndex];
    const next = round.frames[frameIndex + 1];
    const fraction = next ? MathUtils.clamp((tick - frame[0]) / (next[0] - frame[0]), 0, 1) : 0;
    if (currentFrame !== frame) {
      currentFrame = frame;
      followingRows = new Map(next?.[1].map(row => [row[0], row]));
      for (const { root } of players) root.visible = root.userData.alive = false;
      const ordered = [...frame[1]].sort((left, right) => left[1] - right[1] || left[0] - right[0]);
      const order = ordered.map(row => `${row[0]}:${row[1]}`).join(',');
      if (order !== rosterKey) {
        rosterKey = order;
        rosterList.replaceChildren(...ordered.map(row => players[row[0]].button));
      }
    }
    for (const row of frame[1]) {
      const [slot, side, hp, x, y, z, yaw, pitch, duck, weapon, , , zoom, , airborne] = row;
      const { root, models, animate, button, hand, ground } = players[slot];
      root.visible = root.userData.alive = hp > 0;
      models[2].visible = side === 2;
      models[3].visible = side === 3;
      for (const marker of ground) marker.visible = root.userData.alive && !airborne;
      const team = side === 2 ? 'T' : 'CT';
      const alive = String(root.userData.alive);
      if (button.dataset.side !== team) button.dataset.side = team;
      if (button.dataset.alive !== alive) button.dataset.alive = alive;
      if (!root.userData.alive) {
        const deathTick = roundDeaths.get(slot);
        const death = (tick - deathTick) / data.tickRate;
        if (death >= 0 && death < 1.65) {
          const lastPose = lastAliveRow(slot, deathTick);
          if (lastPose) {
            root.visible = true;
            root.position.set(lastPose[3], lastPose[4], lastPose[5]);
            root.rotation.z = MathUtils.degToRad(lastPose[6]);
            updateWeapon(players[slot], '', side, lastPose[8]);
            const category = weaponLibrary?.category(lastPose[9], side);
            animate[side]({ seconds: tick / data.tickRate, speed: 0, duck: lastPose[8], death, category });
          }
        }
        continue;
      }
      const following = followingRows.get(slot);
      const motion = motionTrack[frameIndex].get(slot);
      const nextMotion = motionTrack[frameIndex + 1]?.get(slot);
      let amount = duck;
      let lookPitch = pitch;
      let phase = motion.phase;
      let vx = motion.vx, vy = motion.vy;
      if (canInterpolateRow(row, following, next?.[0] - frame[0], data.sampleStep)) {
        root.position.set(MathUtils.lerp(x, following[3], fraction), MathUtils.lerp(y, following[4], fraction),
          MathUtils.lerp(z, following[5], fraction));
        const difference = MathUtils.euclideanModulo(following[6] - yaw + 180, 360) - 180;
        root.rotation.z = MathUtils.degToRad(yaw + difference * fraction);
        amount = MathUtils.lerp(duck, following[8], fraction);
        lookPitch = MathUtils.lerp(pitch, following[7], fraction);
        phase = MathUtils.lerp(phase, nextMotion.phase, fraction);
        // The velocity estimate at an endpoint is the mean of the adjacent intervals.
        const ahead = motionTrack[frameIndex + 2]?.get(slot);
        const endX = ahead && canInterpolateRow(following, ahead.row, ahead.time - nextMotion.time, data.sampleStep) ?
          (nextMotion.vx + ahead.vx) / 2 : nextMotion.vx;
        const endY = ahead && canInterpolateRow(following, ahead.row, ahead.time - nextMotion.time, data.sampleStep) ?
          (nextMotion.vy + ahead.vy) / 2 : nextMotion.vy;
        vx = MathUtils.lerp((vx + nextMotion.vx) / 2, endX, fraction);
        vy = MathUtils.lerp((vy + nextMotion.vy) / 2, endY, fraction);
      } else {
        root.position.set(x, y, z);
        root.rotation.z = MathUtils.degToRad(yaw);
      }
      root.userData.duck = amount;
      root.userData.zoom = zoom ?? 0;
      root.userData.weapon = weapon;
      updateWeapon(players[slot], weapon, side, amount);
      root.userData.pitch = MathUtils.degToRad(lookPitch);
      const speed = Math.hypot(vx, vy);
      root.userData.walkPhase = phase % 1;
      root.userData.moveSpeed = speed;
      const category = weaponLibrary?.category(weapon, side);
      animate[side]({ seconds: tick / data.tickRate, speed, duck: amount, airborne, category,
        angle: Math.atan2(vy, vx) - root.rotation.z, phase: phase % 1,
        airTime: (tick - motion.airStart) / data.tickRate, pitch: root.userData.pitch });
      const { shot, reload } = actions.motion(slot, tick, weapon);
      const kick = Math.max(0, 1 - (shot ?? 1) / .15);
      const lowering = Math.sin(Math.PI * Math.min(1, reload ?? 1));
      hand.rotation.y = lowering * .3 - kick * .08;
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
  }

  function showRound(index, requestedTick) {
    roundIndex = index;
    round = data.rounds[index];
    motionTrack = trackPlayerMotion(round, data.tickRate, data.sampleStep);
    tick = requestedTick ?? round.live;
    currentFrame = null;
    paintedTick = NaN;
    rounds.value = String(index);
    lastAliveCache.clear();
    roundDeaths.clear();
    for (const [time, , victim] of round.kills) roundDeaths.set(playerIndex.get(victim), time);
    landings.setRound(round.landings, round.tracks);
    actions.setRound(round.actions);
    paint();
  }

  function focusLanding(entry) {
    setPlaying(false);
    seekAt(entry.tick);
    landings.select(entry);
    controls.locateLanding(entry.position);
    paintHud();
  }

  function seekAt(requestedTick) {
    actions.stop();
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
    if (!playing) actions.stop();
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
  document.addEventListener('pointerdown', event => {
    if (openMarker && !eventDetails.contains(event.target) && !eventTrack.contains(event.target)) closeEvents();
    if (!landingPanel.contains(event.target) && !landingMenu.contains(event.target)) landings.close();
    if (!soundPanel.contains(event.target) && !soundMenu.contains(event.target)) actions.close();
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
    if (landings.pick(x, y)) return;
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
  rounds.addEventListener('change', () => {
    setPlaying(false);
    showRound(Number(rounds.value));
  }, options);
  seek.addEventListener('input', () => {
    setPlaying(false);
    seekAt(Number(seek.value));
  }, options);
  tools.addEventListener('click', () => {
    landings.close();
    actions.close();
    tools.setAttribute('aria-expanded', String(document.body.classList.toggle('tools-open')));
  }, options);
  play.addEventListener('click', togglePlayback, options);
  roster.hidden = timeline.hidden = radar.hidden = false;
  matchHud.hidden = false;
  replayKeys.hidden = false;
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
    viewMotion() {
      return selected ? actions.motion(selected.userData.slot, tick, selected.userData.weapon) : {};
    },
    playerPose,
    cycleView() {
      if (!selected) setView('pov');
      else if (view === 'pov') setView('follow');
      else controls.leaveFollow();
    },
    cyclePlayer(direction) {
      const alive = currentFrame[1].filter(row => row[2] > 0).sort((a, b) => b[1] - a[1] || a[0] - b[0]);
      if (!alive.length) return;
      const index = alive.findIndex(row => row[0] === selected?.userData.slot);
      const next = index < 0 ? (direction > 0 ? 0 : alive.length - 1) :
        MathUtils.euclideanModulo(index + direction, alive.length);
      selectPlayer(players[alive[next][0]].root);
    },
    toggleView() { setView(view === 'pov' && selected ? 'follow' : 'pov'); },
    toggleXray,
    toggleHud() { document.body.classList.toggle('hud-hidden'); },
    holdScoreboard: scoreboard.hold,
    closeScoreboard: scoreboard.close,
    freeCamera,
    togglePlayback,
    silence: actions.stop,
    seekBy(seconds) { seekAt(MathUtils.clamp(tick + seconds * data.tickRate, matchStart, matchEnd)); },
    selectNumber(index) {
      const active = [...currentFrame[1]].sort((a, b) => b[1] - a[1] || a[0] - b[0])[index];
      if (active) selectPlayer(players[active[0]].root);
    },
    step(seconds) {
      if (!playing) return;
      const previousTick = tick;
      tick += seconds * data.tickRate * Number(speed.value);
      if (tick >= round.end) {
        actions.play(previousTick, round.end);
        if (roundIndex < data.rounds.length - 1) {
          const next = data.rounds[roundIndex + 1];
          showRound(roundIndex + 1, Math.min(next.start + tick - round.end, next.end));
          actions.play(next.start - 1, tick);
          return;
        }
        tick = round.end;
        setPlaying(false);
      } else {
        actions.play(previousTick, tick);
      }
      paint();
    },
    dispose() {
      abort.abort();
      landings.dispose();
      scoreboard.dispose();
      actions.dispose();
      disposePlayerSkins(group);
      eventResize.disconnect();
      closeEvents();
      rosterList.replaceChildren();
      rounds.replaceChildren();
      eventTrack.replaceChildren();
      feed.replaceChildren();
      roster.hidden = timeline.hidden = radar.hidden = feed.hidden = true;
      matchHud.hidden = playerHud.hidden = money.hidden = true;
      replayKeys.hidden = true;
      document.body.classList.remove('spectating', 'tools-open', 'hud-hidden');
      tools.setAttribute('aria-expanded', 'false');
      for (const material of Object.values(xrayMaterials)) material.dispose();
    },
  };
}
