import * as THREE from 'three';
import { CollisionWorld, decodeMesh } from './collision.mjs';
import { loadOfficialMap } from './official-map.mjs';
import { bindReplay } from './replay.mjs';
import { loadWeaponLibrary } from './weapons.mjs';
import { ViewModel, DEFAULT_VIEW, verticalFov } from './viewmodel.mjs';
import { EffectsSystem } from './effects.mjs';
import { Compositor } from './compositor.mjs';

const view = document.querySelector('#view');
const assetStatus = document.querySelector('#asset');
const help = document.querySelector('#help');
const coordinate = document.querySelector('#position');
const collisionToggle = document.querySelector('#collision');
const mapInput = document.querySelector('#map-file');
const demoInput = document.querySelector('#demo-file');
const openDemo = document.querySelector('#open-demo');
const sampleDemo = document.querySelector('#sample-demo');
const demoStatus = document.querySelector('#demo-status');
const spawnButtons = [...document.querySelectorAll('[data-spawn]')];
const scope = document.querySelector('#scope');
const trailsToggle = document.querySelector('#grenade-trails');
let inspectRequested = false;
// 深链参数：?replay=<slug>&tick=<int>&player=<选手名>&view=pov|follow&paused=1，可加 &embed=1 和 official=1。
const query = new URLSearchParams(location.search);
const linkStatus = document.querySelector('#link-status');
const embed = query.get('embed') === '1';
document.body.classList.toggle('embed', embed);
linkStatus.addEventListener('click', () => { linkStatus.hidden = true; });
const modeButtons = [...document.querySelectorAll('[data-mode]')];
const scene = new THREE.Scene();
scene.background = new THREE.Color(0xaab9c3);
scene.fog = new THREE.Fog(0xaab9c3, 1750, 2800);
const camera = new THREE.PerspectiveCamera(68, 1, 1, 2800);
camera.up.set(0, 0, 1);
const position = new THREE.Vector3();
const forward = new THREE.Vector3();
const right = new THREE.Vector3();
const motion = new THREE.Vector3();
const target = new THREE.Vector3();
const keys = new Set();
const movementKeys = new Set(['KeyW', 'KeyA', 'KeyS', 'KeyD', 'Space', 'ShiftLeft', 'ShiftRight', 'ControlLeft', 'KeyQ', 'KeyE']);
const cameraMotionKeys = new Set(['KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyQ', 'KeyE']);
const eyeHeight = 63;
const spawnViewpoints = { T: [-1448.58, 557.85, -64], CT: [2477.86, 2319.6, 128.12] };
let mode = 'walk';
let side = 'T';
let yaw = 0;
let pitch = 0;
let fallSpeed = 0;
let grounded = false;
let drag = null;
let lastFrame;

// Scope zoom per weapon: horizontal FOV at 4:3 for each zoom level, from the game's weapon definitions.
const ZOOM_LEVELS = [
  [/awp/, [90, 40, 10]],
  [/ssg08|scar20|g3sg1/, [90, 40, 15]],
  [/aug|sg556/, [90, 45]],
];
const SNIPER = /awp|ssg08|scar20|g3sg1/;

function scopedFov(weaponId, level) {
  if (!weaponId || !level) return 90;
  const entry = ZOOM_LEVELS.find(([pattern]) => pattern.test(weaponId));
  return entry ? entry[1][Math.min(level, entry[1].length - 1)] : 90;
}

function isSniper(weaponId) {
  return !!weaponId && SNIPER.test(weaponId);
}

/** Screen shake from HE grenades and the C4 near the first-person player. */
function explosionShake(replay, pose) {
  const round = replay.round;
  const rate = replay.tickRate;
  let amount = 0;
  for (const [kind, start, , x, y, z] of round.effects ?? []) {
    if (kind !== 'he' || replay.tick < start) continue;
    const age = (replay.tick - start) / rate;
    if (age > .8) continue;
    const distance = Math.hypot(pose.x - x, pose.y - y, pose.z - z);
    if (distance < 900) amount = Math.max(amount, (1 - distance / 900) * (1 - age / .8) * 3);
  }
  return amount;
}

function setStatus(element, text, state = 'ready') {
  element.textContent = text;
  element.dataset.state = state;
  element.setAttribute('aria-busy', String(state === 'loading'));
}

function makePreview(vertices, indices) {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(vertices, 3));
  geometry.setIndex(new THREE.BufferAttribute(indices, 1));
  geometry.computeVertexNormals();
  const colors = new Float32Array(vertices.length);
  const normals = geometry.attributes.normal.array;
  const stone = new THREE.Color('#a99b84');
  const roof = new THREE.Color('#985d48');
  const floor = new THREE.Color('#b8ad96');
  for (let i = 0; i < vertices.length; i += 3) {
    const elevation = vertices[i + 2];
    const material = elevation > 265 && Math.abs(normals[i + 2]) > .35 ? roof :
      (Math.abs(normals[i + 2]) > .7 ? floor : stone);
    const shade = .86 + .12 * Math.sin(vertices[i] * .003) * Math.sin(vertices[i + 1] * .003);
    colors[i] = material.r * shade;
    colors[i + 1] = material.g * shade;
    colors[i + 2] = material.b * shade;
  }
  geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  return new THREE.Mesh(geometry, new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide }));
}

function makePlayers(spawns, characters = {}) {
  const players = new THREE.Group();
  const bodyMaterial = {
    T: new THREE.MeshStandardMaterial({ color: '#b17c4b', roughness: .86 }),
    CT: new THREE.MeshStandardMaterial({ color: '#527d9b', roughness: .82 }),
  };
  const gear = new THREE.MeshStandardMaterial({ color: '#252c31', roughness: .94 });
  const joints = new THREE.MeshStandardMaterial({ color: '#727263', roughness: .95 });
  const headGeometry = new THREE.SphereGeometry(8, 12, 8);
  const torsoGeometry = new THREE.BoxGeometry(14, 22, 25);
  const vestGeometry = new THREE.BoxGeometry(6, 20, 21);
  const legGeometry = new THREE.CapsuleGeometry(4.4, 19, 3, 7).rotateX(Math.PI / 2);
  const armGeometry = new THREE.CapsuleGeometry(3.6, 15, 3, 7).rotateX(Math.PI / 2);
  const bootGeometry = new THREE.BoxGeometry(12, 8, 6);
  const shadowCanvas = document.createElement('canvas');
  shadowCanvas.width = shadowCanvas.height = 64;
  const shadowContext = shadowCanvas.getContext('2d');
  const shadowGradient = shadowContext.createRadialGradient(32, 32, 2, 32, 32, 32);
  shadowGradient.addColorStop(0, '#15120ab8');
  shadowGradient.addColorStop(0.48, '#1b160a72');
  shadowGradient.addColorStop(1, '#1b160a00');
  shadowContext.fillStyle = shadowGradient;
  shadowContext.fillRect(0, 0, 64, 64);
  const shadowTexture = new THREE.CanvasTexture(shadowCanvas);
  const shadowMaterial = new THREE.MeshBasicMaterial({
    map: shadowTexture, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2,
  });
  const shadowGeometry = new THREE.PlaneGeometry(51, 40);
  for (const team of ['T', 'CT']) {
    const ringMaterial = new THREE.MeshBasicMaterial({
      color: team === 'T' ? '#eda955' : '#64baff', opacity: .8, transparent: true, depthWrite: false,
    });
    const ringGeometry = new THREE.RingGeometry(14, 15, 32);
    for (const [x, y, z, heading] of spawns[team]) {
      const player = new THREE.Group();
      player.userData.team = team;
      player.position.set(x, y, z);
      player.rotation.z = THREE.MathUtils.degToRad(heading);
      const part = (geometry, material, x, y, z) => {
        const mesh = new THREE.Mesh(geometry, material);
        mesh.position.set(x, y, z);
        player.add(mesh);
        return mesh;
      };
      part(shadowGeometry, shadowMaterial, 0, 0, .3);
      part(ringGeometry, ringMaterial, 0, 0, 1.2);
      if (characters[team]) {
        player.add(characters[team].clone());
      } else {
        part(torsoGeometry, bodyMaterial[team], 0, 0, 43);
        part(vestGeometry, gear, 6, 0, 45);
        part(headGeometry, team === 'CT' ? gear : joints, 1, 0, 62);
        for (const direction of [-1, 1]) {
          part(legGeometry, gear, 0, direction * 6.5, 18);
          part(bootGeometry, gear, 2, direction * 6.5, 4);
          part(armGeometry, bodyMaterial[team], 1, direction * 13.5, 42).rotation.y = -.23;
        }
      }
      players.add(player);
    }
  }
  return players;
}

function aimAt(point) {
  target.subVectors(point, position);
  if (mode === 'walk') target.z -= eyeHeight;
  yaw = Math.atan2(target.y, target.x);
  pitch = Math.atan2(target.z, Math.hypot(target.x, target.y));
}

function showHelp() {
  help.textContent = mode === 'walk'
    ? '点画面锁定鼠标 · WASD 行走 · 空格跳跃 · Shift 加速 · Esc 解锁'
    : '点画面锁定鼠标 · WASD 飞行 · E / Q 升降 · Shift 加速 · Esc 解锁';
}

async function setup() {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  const nativeRatio = Math.min(window.devicePixelRatio, 1.5);
  let pixelRatio = nativeRatio;
  let frameAverage = 1 / 60;
  let nextResolutionCheck = performance.now() + 1800;
  renderer.setPixelRatio(pixelRatio);
  renderer.toneMapping = THREE.NeutralToneMapping;
  const brightness = document.querySelector('#brightness');
  const brightnessValue = document.querySelector('#brightness-value');
  function setBrightness() {
    renderer.toneMappingExposure = Number(brightness.value) / 100;
    brightnessValue.value = `${brightness.value}%`;
  }
  brightness.addEventListener('input', setBrightness);
  setBrightness();
  const lookSpeed = document.querySelector('#look-speed');
  const lookSpeedValue = document.querySelector('#look-speed-value');
  let sensitivity = .0012;
  lookSpeed.addEventListener('input', () => {
    sensitivity = .0024 * Number(lookSpeed.value) / 100;
    lookSpeedValue.value = `${lookSpeed.value}%`;
  });
  view.append(renderer.domElement);
  const canvas = renderer.domElement;
  const povScene = new THREE.Scene();
  const povCamera = new THREE.PerspectiveCamera(68, 1, .18, 150);
  const povHemisphere = new THREE.HemisphereLight(0xf7faff, 0xb6a38c, 2.8);
  const weaponKey = new THREE.DirectionalLight(0xffefe0, 2);
  weaponKey.position.set(-4, 6, -3);
  povScene.add(povHemisphere, weaponKey);
  const viewModel = new ViewModel(povScene, povCamera);
  // viewmodel_fov and viewmodel_offset_x/y/z, remembered per browser like the game's config.
  let savedView = {};
  try {
    savedView = JSON.parse(localStorage.getItem('roundmind.viewmodel') ?? '{}') ?? {};
  } catch {
    savedView = {};
  }
  for (const [key, limits] of Object.entries({ fov: [54, 68], x: [-2, 2.5], y: [-2, 2], z: [-2, 2] })) {
    const input = document.querySelector(`#vm-${key}`);
    const output = document.querySelector(`#vm-${key}-value`);
    if (!input) continue;
    const stored = Number(savedView[key]);
    const value = Number.isFinite(stored) ? THREE.MathUtils.clamp(stored, ...limits) : DEFAULT_VIEW[key];
    input.value = String(value);
    viewModel.settings[key] = value;
    if (output) output.value = String(value);
    input.addEventListener('input', () => {
      viewModel.settings[key] = Number(input.value);
      if (output) output.value = input.value;
      try {
        localStorage.setItem('roundmind.viewmodel', JSON.stringify(viewModel.settings));
      } catch {
        // Storage can be unavailable (private mode, file://); the setting still applies to this session.
      }
    });
  }
  trailsToggle.addEventListener('change', () => {
    if (effects) effects.showTrails = trailsToggle.checked;
  });
  const compositor = new Compositor(renderer);
  let effects = null;
  let flashStart = null;
  let shake = 0;
  const resize = () => {
    camera.aspect = view.clientWidth / Math.max(1, view.clientHeight);
    camera.updateProjectionMatrix();
    povCamera.aspect = camera.aspect;
    povCamera.updateProjectionMatrix();
    renderer.setSize(view.clientWidth, view.clientHeight, false);
    compositor.setSize(renderer);
  };
  window.addEventListener('resize', resize);
  resize();
  scene.add(new THREE.HemisphereLight(0xf6faff, 0xb8b5ac, 2.15));
  const sun = new THREE.DirectionalLight(0xffefda, 2.5);
  sun.position.set(-450, -200, 900);
  const fill = new THREE.DirectionalLight(0xdaebff, .85);
  fill.position.set(650, 370, 380);
  scene.add(sun, fill);

  const packed = document.querySelector('#packed-map');
  let mapBuffer;
  let spawns;
  if (packed) {
    const encoded = packed.textContent.trim();
    mapBuffer = (Uint8Array.fromBase64 ?
      Uint8Array.fromBase64(encoded) : Uint8Array.from(atob(encoded), char => char.charCodeAt(0))).buffer;
    spawns = JSON.parse(document.querySelector('#packed-spawns').textContent);
    packed.remove();
  } else {
    const [meshResponse, spawnResponse] = await Promise.all([fetch('assets/de_inferno.mesh'), fetch('assets/spawns.json')]);
    if (!meshResponse.ok || !spawnResponse.ok) throw new Error('找不到地图或出生点数据。');
    mapBuffer = await meshResponse.arrayBuffer();
    spawns = await spawnResponse.json();
  }
  const mesh = decodeMesh(mapBuffer);
  let world = new CollisionWorld(mesh.vertices, mesh.indices);
  let level = makePreview(mesh.vertices, mesh.indices);
  let players = makePlayers(spawns);
  let officialMap;
  let replay;
  let weaponLibrary;
  const followEye = new THREE.Vector3();
  const followOffset = new THREE.Vector3();
  const lookDirection = new THREE.Vector3();
  const lastFollowPosition = new THREE.Vector3();
  let lastFollowed;
  let followHeading = 0;
  scene.add(level, players);
  setStatus(assetStatus, '碰撞网格预览 · 原版模型与贴图待导入');

  function teleport(team) {
    side = team;
    const points = spawns[team];
    const center = new THREE.Vector3();
    for (const [x, y, z] of points) center.add(new THREE.Vector3(x, y, z + 42));
    center.divideScalar(points.length);
    position.set(...spawnViewpoints[team]);
    if (mode === 'fly') position.z += eyeHeight;
    world.move(position, new THREE.Vector3(), mode === 'walk');
    fallSpeed = 0;
    grounded = false;
    aimAt(center);
  }

  async function installOfficialMap(file) {
    mapInput.disabled = true;
    setStatus(assetStatus, '正在读取官方地图和碰撞…', 'loading');
    try {
      const imported = await loadOfficialMap(file);
      const newWorld = new CollisionWorld(imported.collision.vertices, imported.collision.indices);
      const groundedSpawns = {};
      for (const [team, starts] of Object.entries(imported.spawns)) {
        groundedSpawns[team] = starts.map(([x, y, z, angle]) => {
          const floor = newWorld.floorAt(new THREE.Vector3(x, y, z), 48);
          if (floor === undefined) {
            throw new Error(`${team} 出生点未找到地面`);
          }
          return [x, y, floor, angle];
        });
      }
      scene.remove(level, players);
      world = newWorld;
      effects?.setWorld(world);
      spawns = groundedSpawns;
      level = imported.group;
      players = makePlayers(spawns, imported.characters);
      scene.add(level, players);
      officialMap = imported;
      setStatus(assetStatus, `竞技 5v5 · 官方地图 · 构建 ${imported.build}`);
      mapInput.closest('label').hidden = true;
      if (location.protocol !== 'file:') openDemo.hidden = sampleDemo.hidden = false;
      teleport(side);
    } catch (error) {
      setStatus(assetStatus, `官方地图加载失败 · ${error.message}`, 'error');
      console.error(error);
    } finally {
      mapInput.disabled = false;
      mapInput.value = '';
    }
  }

  mapInput.disabled = false;
  mapInput.addEventListener('change', () => {
    if (mapInput.files[0]) void installOfficialMap(mapInput.files[0]);
  });

  async function loadReplay(url, options, label) {
    openDemo.disabled = sampleDemo.disabled = true;
    demoStatus.hidden = false;
    setStatus(demoStatus, label, 'loading');
    try {
      const response = await fetch(url, options);
      if (response.status === 404) throw new Error('找不到这份录像');
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
      if (replay) {
        scene.remove(replay.group);
        replay.dispose();
        replay = null;
      }
      const templates = Object.fromEntries(players.children.map(model => [model.userData.team, model]));
      if (!weaponLibrary) {
        try {
          weaponLibrary = await loadWeaponLibrary();
        } catch (error) {
          console.warn(error.message);
        }
      }
      if (effects) {
        scene.remove(effects.group);
        effects.dispose();
      }
      effects = new EffectsSystem(weaponLibrary);
      effects.setWorld(world);
      effects.showTrails = trailsToggle.checked;
      scene.add(effects.group);
      replay = bindReplay(data, templates, {
        enterFollow() {
          if (document.pointerLockElement === canvas) document.exitPointerLock();
          keys.clear();
        },
        leaveFollow,
        resolveWeapon: (name, side) => viewModel.resolve(name, side),
      }, weaponLibrary);
      scene.add(replay.group);
      players.visible = false;
      help.hidden = true;
      const readable = data.patch?.length === 5
        ? `${data.patch[0]}.${data.patch.slice(1, 3)}.${data.patch[3]}.${data.patch[4]}` : data.patch;
      setStatus(demoStatus, `${data.name} · ${data.rounds.length} 回合` +
        (data.patch && data.patch !== '14197' ? ` · 录像补丁 ${readable}，地图补丁 1.41.9.7` : '') +
        (weaponLibrary ? '' : ' · 武器模型库暂不可用') +
        (data.version < 3 ? ' · 此录像数据为旧版，没有道具与开火特效；重新导入 .dem 即可生成' : ''));
      return true;
    } catch (error) {
      setStatus(demoStatus, `加载录像失败 · ${error.message}`, 'error');
      return false;
    } finally {
      openDemo.disabled = sampleDemo.disabled = false;
      demoInput.value = '';
    }
  }

  sampleDemo.addEventListener('click', () => {
    void loadReplay('assets/demo-sample.json.gz', {}, '正在读取职业样例…');
  });
  openDemo.addEventListener('click', () => demoInput.click());
  demoInput.addEventListener('change', () => {
    const file = demoInput.files[0];
    if (!file) return;
    void loadReplay('/demo/parse', {
      method: 'POST', body: file,
      headers: { 'Content-Type': 'application/octet-stream', 'X-Demo-Name': encodeURIComponent(file.name) },
    }, '正在本机读取并解析 Demo…');
  });

  function setMode(next) {
    if (mode === next) return;
    position.z += next === 'fly' ? eyeHeight : -eyeHeight;
    mode = next;
    camera.far = mode === 'walk' ? 2800 : 7300;
    camera.updateProjectionMatrix();
    scene.fog.near = mode === 'walk' ? 1750 : 3900;
    scene.fog.far = camera.far;
    fallSpeed = 0;
    grounded = false;
    if (collisionToggle.checked) world.resolve(position, mode === 'walk' ? undefined : [0]);
    for (const button of modeButtons) button.setAttribute('aria-pressed', String(button.dataset.mode === mode));
    showHelp();
  }

  function leaveFollow() {
    if (!replay?.following) return;
    replay.freeCamera();
    setMode('fly');
    position.copy(camera.position);
    camera.getWorldDirection(lookDirection);
    yaw = Math.atan2(lookDirection.y, lookDirection.x);
    pitch = Math.atan2(lookDirection.z, Math.hypot(lookDirection.x, lookDirection.y));
  }

  for (const button of spawnButtons) button.addEventListener('click', () => {
    replay?.freeCamera();
    teleport(button.dataset.spawn);
  });
  for (const button of modeButtons) button.addEventListener('click', () => {
    leaveFollow();
    setMode(button.dataset.mode);
  });
  collisionToggle.addEventListener('change', () => {
    if (collisionToggle.checked) teleport(side);
  });
  for (const input of [...spawnButtons, ...modeButtons, collisionToggle]) input.disabled = false;
  document.addEventListener('keydown', event => {
    const editing = event.target instanceof HTMLElement && event.target.matches('input,select,textarea,[contenteditable]');
    if (editing && document.pointerLockElement !== canvas) return;
    if (event.code === 'Space' && document.pointerLockElement !== canvas) {
      if (event.target instanceof HTMLElement && event.target.matches('button')) return;
      if (replay) {
        event.preventDefault();
        if (!event.repeat) replay.togglePlayback();
        return;
      }
    }
    if (replay && (event.code === 'ArrowLeft' || event.code === 'ArrowRight')) {
      event.preventDefault();
      replay.seekBy(event.code === 'ArrowLeft' ? -5 : 5);
      return;
    }
    if (replay && !event.repeat && event.code === 'KeyF') {
      inspectRequested = true;
      return;
    }
    if (replay && !event.repeat && (event.code === 'KeyV' || event.code === 'KeyX')) {
      if (event.code === 'KeyV') replay.toggleView();
      else replay.toggleXray();
      return;
    }
    if (replay && !event.repeat && !event.ctrlKey && !event.altKey && !event.metaKey && /^Digit[0-9]$/.test(event.code)) {
      const digit = Number(event.code.at(-1));
      replay.selectNumber(digit === 0 ? 9 : digit - 1);
      return;
    }
    if (movementKeys.has(event.code)) {
      event.preventDefault();
      if (cameraMotionKeys.has(event.code)) leaveFollow();
      keys.add(event.code);
    }
  });
  document.addEventListener('keyup', event => keys.delete(event.code));
  window.addEventListener('blur', () => keys.clear());
  document.addEventListener('pointerlockchange', () => {
    keys.clear();
    drag = null;
  });
  canvas.addEventListener('pointerdown', event => {
    // 内嵌小窗里误点画面不应丢掉深链定位好的视角。
    if (event.button !== 0 || (embed && replay?.following)) return;
    leaveFollow();
    if (document.pointerLockElement === canvas) return;
    drag = { distance: 0 };
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointerup', event => {
    if (event.button !== 0) return;
    if (drag && drag.distance < 4) {
      Promise.resolve(canvas.requestPointerLock?.()).catch(() => {});
    }
    drag = null;
  });
  canvas.addEventListener('pointercancel', () => { drag = null; });
  document.addEventListener('mousemove', event => {
    if (document.pointerLockElement !== canvas && !drag) return;
    if (drag) drag.distance += Math.hypot(event.movementX, event.movementY);
    yaw -= event.movementX * sensitivity;
    pitch = THREE.MathUtils.clamp(pitch - event.movementY * sensitivity, -1.53, 1.53);
  });

  function frame(now) {
    const frameTime = (now - (lastFrame ?? now)) / 1000;
    const elapsed = Math.min(frameTime, .050);
    lastFrame = now;
    replay?.step(Math.min(frameTime, .25));
    if (frameTime > 0 && frameTime < .15) {
      frameAverage += (frameTime - frameAverage) * .045;
    }
    if (now > nextResolutionCheck) {
      nextResolutionCheck = now + 1800;
      const next = frameAverage > .025 ? Math.max(nativeRatio * .68, pixelRatio - .12) :
        frameAverage < .017 ? Math.min(nativeRatio, pixelRatio + .06) : pixelRatio;
      if (Math.abs(next - pixelRatio) > .01) {
        pixelRatio = next;
        renderer.setPixelRatio(pixelRatio);
        compositor.setSize(renderer);
      }
    }
    const verticalLook = mode === 'fly' ? pitch : 0;
    forward.set(Math.cos(yaw) * Math.cos(verticalLook), Math.sin(yaw) * Math.cos(verticalLook), Math.sin(verticalLook));
    right.set(Math.sin(yaw), -Math.cos(yaw), 0);
    motion.set(0, 0, 0);
    motion.addScaledVector(forward, Number(keys.has('KeyW')) - Number(keys.has('KeyS')));
    motion.addScaledVector(right, Number(keys.has('KeyD')) - Number(keys.has('KeyA')));
    if (mode === 'fly') motion.z += Number(keys.has('KeyE') || keys.has('Space')) - Number(keys.has('KeyQ') || keys.has('ControlLeft'));
    const speed = mode === 'walk' ? 180 : 430;
    const fast = keys.has('ShiftLeft') || keys.has('ShiftRight');
    motion.normalize().multiplyScalar(speed * (fast ? 2 : 1) * elapsed);
    if (mode === 'walk') {
      if (grounded && keys.has('Space')) fallSpeed = 260;
      fallSpeed = Math.max(-900, fallSpeed - 800 * elapsed);
      motion.z = fallSpeed * elapsed;
    }
    const followed = replay?.following;
    const firstPerson = replay?.firstPerson;
    const state = replay ? replay.viewState() : null;
    const weaponId = firstPerson && state?.alive ? replay.viewWeaponId : null;
    const zoomLevel = firstPerson && state?.alive ? state.zoom : 0;
    const zoomFov = scopedFov(weaponId, zoomLevel);
    const fov = firstPerson ? verticalFov(zoomFov) : 68;
    if (camera.fov !== fov) {
      camera.fov = fov;
      camera.updateProjectionMatrix();
    }
    if (!followed) {
      lastFollowed = null;
      if (collisionToggle.checked) grounded = world.move(position, motion, mode === 'walk');
      else position.add(motion);
      if (grounded && fallSpeed < 0) fallSpeed = 0;
      if (position.z < -1800) teleport(side);
      camera.position.copy(position);
      if (mode === 'walk') camera.position.z += eyeHeight;
      forward.set(Math.cos(yaw) * Math.cos(pitch), Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch));
      camera.lookAt(target.copy(camera.position).add(forward));
    } else if (firstPerson) {
      lastFollowed = null;
      const pose = replay.pov();
      if (pose) {
        camera.position.set(pose.x, pose.y, pose.z + 64 - 18 * pose.duck);
        // The camera shows the eye angles plus the view-kick share of the recoil
        // (aim punch × weapon_recoil_scale 2 × view_recoil_tracking 0.45).
        const [punchPitch, punchYaw] = pose.punch ?? [0, 0];
        const lookPitch = THREE.MathUtils.clamp(pose.pitch + THREE.MathUtils.degToRad(punchPitch * .9), -1.553, 1.553);
        const lookYaw = pose.yaw + THREE.MathUtils.degToRad(punchYaw * .9);
        forward.set(Math.cos(lookYaw) * Math.cos(lookPitch), Math.sin(lookYaw) * Math.cos(lookPitch), -Math.sin(lookPitch));
        camera.lookAt(target.copy(camera.position).add(forward));
        // Explosions nearby shake the view.
        shake = Math.max(shake * Math.exp(-elapsed * 9), explosionShake(replay, pose));
        if (shake > .01) {
          camera.rotateZ((Math.random() - .5) * .012 * shake);
          camera.rotateX((Math.random() - .5) * .012 * shake);
        }
      }
    } else if (followed.visible && followed.userData.alive !== false) {
      if (lastFollowed !== followed || lastFollowPosition.distanceToSquared(followed.position) > 160 ** 2) {
        followHeading = followed.rotation.z;
      } else {
        const delta = THREE.MathUtils.euclideanModulo(followed.rotation.z - followHeading + Math.PI, 2 * Math.PI) - Math.PI;
        followHeading += delta * (1 - Math.exp(-elapsed / .14));
      }
      lastFollowed = followed;
      lastFollowPosition.copy(followed.position);
      const heading = followHeading;
      followEye.copy(followed.position);
      followEye.z += 64 - 18 * followed.userData.duck;
      followOffset.set(-Math.cos(heading) * 125 + Math.sin(heading) * 24,
        -Math.sin(heading) * 125 - Math.cos(heading) * 24, 26);
      camera.position.copy(followEye);
      if (collisionToggle.checked) world.move(camera.position, followOffset, false);
      else camera.position.add(followOffset);
      target.set(followEye.x + Math.cos(heading) * 28, followEye.y + Math.sin(heading) * 28, followEye.z - 23);
      camera.lookAt(target);
    }
    const viewPosition = followed ? camera.position : position;
    const xyz = `X ${viewPosition.x.toFixed(0)}  Y ${viewPosition.y.toFixed(0)}  Z ${viewPosition.z.toFixed(0)}`;
    if (coordinate.value !== xyz) coordinate.value = xyz;
    camera.updateMatrixWorld();

    let smokeActive = false;
    if (effects && replay) {
      smokeActive = effects.update(replay.round, replay.tick, replay.tickRate, camera, replay, now / 1000);
    }
    const hideSelf = firstPerson && followed?.visible && followed.userData.alive;
    if (hideSelf) followed.visible = false;
    try {
      compositor.renderScene(renderer, scene, camera);
    } finally {
      if (hideSelf) followed.visible = true;
    }
    if (smokeActive) compositor.renderSmoke(renderer, effects.smoke, camera);

    // Flashbang: burn in the frame at the moment of the flash, then fade white and afterimage together.
    const blind = firstPerson ? state?.blind : null;
    if (blind?.amount > 0 && blind.start !== flashStart) {
      flashStart = blind.start;
      compositor.captureAfterimage(renderer);
    }
    if (!blind?.amount) flashStart = null;
    const white = blind?.amount ? Math.min(1, blind.amount * 1.15) ** .8 : 0;
    compositor.present(renderer, { smoke: smokeActive, white, after: blind?.amount ? Math.min(.85, blind.amount) : 0 });

    // First-person weapon.
    const scoped = isSniper(weaponId) && zoomLevel > 0;
    scope.hidden = !scoped;
    document.body.classList.toggle('scoped', scoped);
    if (firstPerson && state?.alive && weaponId) {
      viewModel.setWeapon(weaponId, replay.viewWeapon);
    } else {
      viewModel.setWeapon(null);
    }
    if (state) {
      if (state.reset) viewModel.reset();
      for (const event of state.events) {
        if (event.kind === 'shoot') viewModel.trigger('shoot', { silenced: event.silenced });
        else if (event.kind === 'reload') viewModel.trigger('reload');
      }
    }
    if (inspectRequested) {
      viewModel.trigger('inspect');
      inspectRequested = false;
    }
    // The view model follows playback speed and freezes while paused, except a manual inspect (F).
    const inspecting = viewModel.rig?.currentRole === 'inspect';
    const animationTime = Math.min(frameTime, .1) * (inspecting && !replay?.timeScale ? 1 : replay?.timeScale ?? 1);
    viewModel.update(animationTime, {
      speed: state?.speed ?? 0, landed: !!state?.landed, landingSpeed: state?.landingSpeed,
      yaw: Math.atan2(forward.y, forward.x), pitch: Math.asin(THREE.MathUtils.clamp(forward.z, -1, 1)),
      hidden: scoped,
    });
    if (viewModel.root.visible) {
      if (povCamera.fov !== viewModel.fov) {
        povCamera.fov = viewModel.fov;
        povCamera.updateProjectionMatrix();
      }
      const autoClear = renderer.autoClear;
      renderer.autoClear = false;
      try {
        renderer.clearDepth();
        renderer.render(povScene, povCamera);
      } finally {
        renderer.autoClear = autoClear;
      }
    }
    officialMap?.updateTextures(camera, now);
    window.requestAnimationFrame(frame);
  }

  if (query.has('debug')) {
    // Test hook for automated checks; not used by the page itself.
    window.roundmindDebug = { get replay() { return replay; }, get effects() { return effects; }, viewModel, camera };
  }
  showHelp();
  teleport('T');
  window.requestAnimationFrame(frame);
  if (query.has('official') && location.protocol !== 'file:') {
    setStatus(assetStatus, '正在读取官方地图包…', 'loading');
    try {
      const response = await fetch('assets/Inferno.rmin', { cache: 'no-store' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      await installOfficialMap(await response.blob());
    } catch (error) {
      setStatus(assetStatus, `官方地图包读取失败 · ${error.message}`, 'error');
    }
  }
  await openDeepLink();

  /** 按查询参数加载录像并定位。任何一步不成立都只给出提示，查看器照常可用。 */
  async function openDeepLink() {
    const slug = query.get('replay');
    const show = (text, state) => {
      linkStatus.hidden = false;
      setStatus(linkStatus, text, state);
    };
    if (slug === null) {
      if (['tick', 'player', 'view'].some(name => query.has(name))) show('深链缺少 replay 参数，未加载录像', 'error');
      else if (embed) show('内嵌模式需要 replay 参数才有录像可看', 'error');
      return;
    }
    if (location.protocol === 'file:') return show('深链需要从本机查看器服务（serve.py）打开', 'error');
    if (!/^[a-z0-9-]{1,80}$/.test(slug)) return show('replay 参数只能包含小写字母、数字和连字符', 'error');
    show('正在加载录像…', 'loading');
    if (!await loadReplay(`/replays/${slug}.json.gz`, {}, '正在读取录像…')) {
      return show(`${demoStatus.textContent}（replay=${slug}）`, 'error');
    }
    const tickText = query.get('tick');
    const located = replay.openAt({
      tick: tickText === null ? undefined : (/^\d+$/.test(tickText) ? Number(tickText) : NaN),
      player: query.get('player')?.trim(),
      view: query.get('view') ?? undefined,
      paused: query.get('paused') !== '0',
    });
    const viewName = { pov: '第一人称', follow: '跟随', free: '自由镜头' }[located.view];
    const summary = `第 ${located.round} 回合 · Tick ${located.tick}` +
      (located.player ? ` · ${located.player}` : '') + ` · ${viewName} · ${located.paused ? '已暂停' : '播放中'}`;
    if (located.problems.length) return show(`${located.problems.join('；')}。当前：${summary}`, 'error');
    show(`已定位 · ${summary}`, 'ready');
    window.setTimeout(() => { linkStatus.hidden = true; }, 6000);
  }
}

setup().catch(error => {
  setStatus(assetStatus, `无法启动场景：${error.message}`, 'error');
  console.error(error);
});
