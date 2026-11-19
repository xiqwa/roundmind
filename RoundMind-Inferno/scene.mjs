import * as THREE from 'three';
import { CollisionWorld, decodeMesh } from './collision.mjs';
import { loadOfficialMap } from './official-map.mjs';
import { bindReplay, validateReplay } from './replay.mjs';
import { loadWeaponLibrary, previewWeaponLibrary } from './weapons.mjs';
import { prepareAgentMotion } from './motion.mjs';

const view = document.querySelector('#view');
const assetStatus = document.querySelector('#asset');
const help = document.querySelector('#help');
const coordinate = document.querySelector('#position');
const collisionToggle = document.querySelector('#collision');
const mapInput = document.querySelector('#map-file');
const demoInput = document.querySelector('#demo-file');
const openDemo = document.querySelector('#open-demo');
const openCache = document.querySelector('#open-cache');
const replayCache = document.querySelector('#replay-cache');
const sampleDemo = document.querySelector('#sample-demo');
const demoStatus = document.querySelector('#demo-status');
const scope = document.querySelector('#scope');
const spawnButtons = [...document.querySelectorAll('[data-spawn]')];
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
const povEyeHeight = duck => 64 - 18 * duck;
const defaultPovFov = 73.74;
const zoomLevels = {
  AWP: [40, 10], SSG08: [40, 15], SCAR20: [40, 15], G3SG1: [40, 15], AUG: [45], SG553: [45],
};
const viewOffsets = {
  pistol: [3.7, -5.5, -9.4],
  knife: [4.5, -8.8, -10],
  grenade: [4.3, -5.7, -10.3],
  long: [4.2, -6.6, -17.2],
};
const spawnViewpoints = { T: [-1448.58, 557.85, -64], CT: [2477.86, 2319.6, 128.12] };
let mode = 'walk';
let side = 'T';
let yaw = 0;
let pitch = 0;
let fallSpeed = 0;
let grounded = false;
let drag = null;
let lastFrame;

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
  const material = new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide });
  const tiles = new Map();
  const point = new THREE.Vector3();
  const tileSize = 448;
  for (let face = 0; face < indices.length; face += 3) {
    const a = indices[face], b = indices[face + 1], c = indices[face + 2];
    const x = Math.floor((vertices[a * 3] + vertices[b * 3] + vertices[c * 3]) / (3 * tileSize));
    const y = Math.floor((vertices[a * 3 + 1] + vertices[b * 3 + 1] + vertices[c * 3 + 1]) / (3 * tileSize));
    const key = x + ':' + y;
    let tile = tiles.get(key);
    if (!tile) {
      tile = { indices: [], bounds: new THREE.Box3() };
      tiles.set(key, tile);
    }
    tile.indices.push(a, b, c);
    tile.bounds.expandByPoint(point.fromArray(vertices, a * 3));
    tile.bounds.expandByPoint(point.fromArray(vertices, b * 3));
    tile.bounds.expandByPoint(point.fromArray(vertices, c * 3));
  }

  const preview = new THREE.Group();
  for (const tile of tiles.values()) {
    const part = new THREE.BufferGeometry();
    for (const [key, attribute] of Object.entries(geometry.attributes)) part.setAttribute(key, attribute);
    part.setIndex(new THREE.BufferAttribute(new Uint32Array(tile.indices), 1));
    part.boundingSphere = tile.bounds.getBoundingSphere(new THREE.Sphere());
    preview.add(new THREE.Mesh(part, material));
  }
  return preview;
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
      const part = (geometry, material, x, y, z, parent = player) => {
        const mesh = new THREE.Mesh(geometry, material);
        mesh.position.set(x, y, z);
        parent.add(mesh);
        return mesh;
      };
      part(shadowGeometry, shadowMaterial, 0, 0, .3);
      part(ringGeometry, ringMaterial, 0, 0, 1.2);
      const body = new THREE.Group();
      body.name = 'player-body';
      player.add(body);
      if (characters[team]) {
        body.add(characters[team].clone());
      } else {
        part(torsoGeometry, bodyMaterial[team], 0, 0, 43, body);
        part(vestGeometry, gear, 6, 0, 45, body);
        part(headGeometry, team === 'CT' ? gear : joints, 1, 0, 62, body);
        for (const [direction, side] of [[-1, 'right'], [1, 'left']]) {
          const leg = new THREE.Group();
          leg.name = 'leg-' + side;
          leg.position.set(0, direction * 6.5, 31);
          part(legGeometry, gear, 0, 0, -13, leg);
          part(bootGeometry, gear, 2, 0, -27, leg);
          const arm = new THREE.Group();
          arm.name = 'arm-' + side;
          arm.position.set(1, direction * 13.5, 50);
          part(armGeometry, bodyMaterial[team], 1, 0, -8, arm).rotation.y = -.23;
          body.add(leg, arm);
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

function observedView(pose) {
  const weapon = (pose?.weapon ?? '').replace(/[^a-z0-9]/gi, '').toUpperCase();
  const levels = zoomLevels[weapon];
  if (!pose?.zoom || !levels) return { fov: defaultPovFov, scope: false };
  const horizontal = levels[Math.min(pose.zoom - 1, levels.length - 1)];
  const vertical = 2 * Math.atan(.75 * Math.tan(THREE.MathUtils.degToRad(horizontal) / 2));
  return { fov: THREE.MathUtils.radToDeg(vertical), scope: levels.length === 2 };
}

function unpackMesh(element) {
  const encoded = element.textContent.trim();
  const bytes = Uint8Array.fromBase64 ?
    Uint8Array.fromBase64(encoded) : Uint8Array.from(atob(encoded), char => char.charCodeAt(0));
  element.remove();
  return bytes.buffer;
}

async function replayResponse(response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

async function readReplayCache(file) {
  const signature = new Uint8Array(await file.slice(0, 2).arrayBuffer());
  if (signature[0] === 0x1f && signature[1] === 0x8b) {
    return new Response(file.stream().pipeThrough(new DecompressionStream('gzip'))).json();
  }
  return new Response(file).json();
}

async function setup() {
  let sceneDirty = true;
  const invalidate = () => { sceneDirty = true; };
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
    invalidate();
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
  canvas.tabIndex = 0;
  canvas.setAttribute('aria-label', '3D 观战画面');
  const saturation = document.querySelector('#saturation');
  const saturationValue = document.querySelector('#saturation-value');
  saturation.addEventListener('input', () => {
    saturationValue.value = saturation.value + '%';
    canvas.style.filter = saturation.value === '100' ? '' : `saturate(${saturation.value}%)`;
  });
  const povScene = new THREE.Scene();
  const povCamera = new THREE.PerspectiveCamera(68, 1, .18, 150);
  const povMount = new THREE.Group();
  const baseViewPosition = new THREE.Vector3();
  const sourceFrame = new THREE.Group();
  sourceFrame.quaternion.setFromRotationMatrix(new THREE.Matrix4().set(
    0, -1, 0, 0,
    0, 0, 1, 0,
    -1, 0, 0, 0,
    0, 0, 0, 1,
  ));
  povMount.add(sourceFrame);
  povScene.add(povMount, new THREE.HemisphereLight(0xf7faff, 0xb6a38c, 2.8));
  const weaponKey = new THREE.DirectionalLight(0xffefe0, 2);
  weaponKey.position.set(-4, 6, -3);
  povScene.add(weaponKey);
  let displayedWeapon = null;
  const lastRenderPosition = new THREE.Vector3();
  const lastRenderRotation = new THREE.Quaternion();
  let lastRenderFov = 0;
  const resize = () => {
    camera.aspect = view.clientWidth / Math.max(1, view.clientHeight);
    camera.updateProjectionMatrix();
    povCamera.aspect = camera.aspect;
    povCamera.updateProjectionMatrix();
    renderer.setSize(view.clientWidth, view.clientHeight, false);
    invalidate();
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
  const canReplay = location.protocol !== 'file:';
  const autoLoadOfficial = canReplay && new URLSearchParams(location.search).has('official');
  let mapBuffer;
  let previewBuffer;
  let spawns;
  if (packed) {
    mapBuffer = unpackMesh(packed);
    const preview = document.querySelector('#packed-preview');
    if (preview) previewBuffer = unpackMesh(preview);
    spawns = JSON.parse(document.querySelector('#packed-spawns').textContent);
  } else {
    const [meshResponse, spawnResponse, previewResponse] = await Promise.all([
      fetch('assets/de_inferno.mesh'), fetch('assets/spawns.json'), fetch('assets/de_inferno.preview.mesh').catch(() => null),
    ]);
    if (!meshResponse.ok || !spawnResponse.ok) throw new Error('找不到地图或出生点数据。');
    mapBuffer = await meshResponse.arrayBuffer();
    if (previewResponse?.ok) previewBuffer = await previewResponse.arrayBuffer();
    spawns = await spawnResponse.json();
  }
  const mesh = decodeMesh(mapBuffer);
  const visual = previewBuffer ? decodeMesh(previewBuffer) : mesh;
  let world = new CollisionWorld(mesh.vertices, mesh.indices);
  let level = makePreview(visual.vertices, visual.indices);
  let players = makePlayers(spawns);
  let officialMap;
  let installingMap = false;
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
  openCache.hidden = false;
  if (canReplay && !autoLoadOfficial) openDemo.hidden = sampleDemo.hidden = false;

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
    if (installingMap || officialMap) return;
    installingMap = true;
    mapInput.disabled = true;
    setStatus(assetStatus, '正在读取官方地图和碰撞…', 'loading');
    try {
      const imported = await loadOfficialMap(file, invalidate);
      for (const character of Object.values(imported.characters)) prepareAgentMotion(character);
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
      let previewMaterial;
      level.traverse(mesh => {
        if (!mesh.isMesh) return;
        mesh.geometry.dispose();
        previewMaterial = mesh.material;
      });
      previewMaterial?.dispose();
      world = newWorld;
      spawns = groundedSpawns;
      level = imported.group;
      players = makePlayers(spawns, imported.characters);
      players.visible = !replay;
      scene.add(level, players);
      officialMap = imported;
      invalidate();
      setStatus(assetStatus, `竞技 5v5 · 官方地图 · 构建 ${imported.build}`);
      mapInput.closest('label').hidden = true;
      if (!replay) teleport(side);
    } catch (error) {
      setStatus(assetStatus, `官方地图加载失败 · ${error.message}`, 'error');
      console.error(error);
    } finally {
      installingMap = false;
      mapInput.disabled = false;
      mapInput.value = '';
    }
  }

  mapInput.disabled = false;
  mapInput.addEventListener('change', () => {
    if (mapInput.files[0]) void installOfficialMap(mapInput.files[0]);
  });

  async function loadReplay(read, label) {
    openDemo.disabled = sampleDemo.disabled = openCache.disabled = true;
    demoStatus.hidden = false;
    setStatus(demoStatus, label, 'loading');
    try {
      const data = validateReplay(await read());
      if (replay) {
        scene.remove(replay.group);
        replay.dispose();
        replay = null;
      }
      const templates = Object.fromEntries(players.children.map(model => [model.userData.team, model]));
      if (!weaponLibrary) {
        if (!canReplay) {
          weaponLibrary = previewWeaponLibrary();
        } else {
          try {
            weaponLibrary = await loadWeaponLibrary();
          } catch (error) {
            console.warn(error.message);
            weaponLibrary = previewWeaponLibrary();
          }
        }
      }
      replay = bindReplay(data, templates, {
        enterFollow() {
          if (document.pointerLockElement === canvas) document.exitPointerLock();
          keys.clear();
        },
        leaveFollow,
        invalidate,
        cameraPosition() { return camera.position; },
        locateLanding(point) {
          leaveFollow();
          setMode('fly');
          position.fromArray(point);
          followOffset.set(-72, -56, 70);
          if (collisionToggle.checked) world.move(position, followOffset, false);
          else position.add(followOffset);
          aimAt(target.fromArray(point));
          keys.clear();
        },
      }, weaponLibrary);
      scene.add(replay.group);
      players.visible = false;
      help.hidden = true;
      const readable = data.patch?.length === 5
        ? `${data.patch[0]}.${data.patch.slice(1, 3)}.${data.patch[3]}.${data.patch[4]}` : data.patch;
      setStatus(demoStatus, `${data.name} · ${data.rounds.length} 回合` +
        (data.patch && data.patch !== '14197' ? ` · 录像补丁 ${readable}，地图补丁 1.41.9.7` : '') +
        (weaponLibrary.preview ? ' · 武器简模' : ''));
    } catch (error) {
      setStatus(demoStatus, `加载录像失败 · ${error.message}`, 'error');
    } finally {
      openDemo.disabled = sampleDemo.disabled = openCache.disabled = false;
      demoInput.value = '';
      replayCache.value = '';
    }
  }

  sampleDemo.addEventListener('click', () => {
    void loadReplay(() => fetch('assets/demo-sample.json.gz').then(replayResponse), '正在读取职业样例…');
  });
  openCache.addEventListener('click', () => replayCache.click());
  replayCache.addEventListener('change', () => {
    const file = replayCache.files[0];
    if (file) void loadReplay(() => readReplayCache(file), '正在读取本机回放缓存…');
  });
  openDemo.addEventListener('click', () => demoInput.click());
  demoInput.addEventListener('change', () => {
    const file = demoInput.files[0];
    if (!file) return;
    void loadReplay(() => fetch('/demo/parse', {
      method: 'POST', body: file,
      headers: { 'Content-Type': 'application/octet-stream', 'X-Demo-Name': encodeURIComponent(file.name) },
    }).then(replayResponse), '正在本机读取并解析 Demo…');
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
    if (replay && event.code === 'Escape') replay.closeScoreboard();
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    if (replay && event.code === 'Tab' && !event.shiftKey &&
        (event.target === canvas || event.target === document.body || document.pointerLockElement === canvas)) {
      event.preventDefault();
      if (!event.repeat) replay.holdScoreboard(true);
      return;
    }
    if (replay && event.code === 'Space') {
      if (event.target instanceof HTMLElement && event.target.matches('button')) return;
      event.preventDefault();
      if (!event.repeat) replay.cycleView();
      return;
    }
    if (replay && (event.code === 'ArrowLeft' || event.code === 'ArrowRight')) {
      event.preventDefault();
      replay.seekBy(event.code === 'ArrowLeft' ? -5 : 5);
      return;
    }
    if (replay && !event.repeat && (event.code === 'KeyV' || event.code === 'KeyX' || event.code === 'KeyH')) {
      if (event.code === 'KeyV') replay.toggleView();
      if (event.code === 'KeyX') replay.toggleXray();
      if (event.code === 'KeyH') replay.toggleHud();
      return;
    }
    if (replay && !event.repeat && /^Digit[0-9]$/.test(event.code)) {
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
  document.addEventListener('keyup', event => {
    keys.delete(event.code);
    if (event.code === 'Tab') replay?.holdScoreboard(false);
  });
  window.addEventListener('blur', () => {
    keys.clear();
    replay?.holdScoreboard(false);
  });
  document.addEventListener('pointerlockchange', () => {
    keys.clear();
    drag = null;
  });
  document.addEventListener('visibilitychange', () => {
    lastFrame = undefined;
    if (document.hidden) replay?.silence();
  });
  canvas.addEventListener('pointerdown', event => {
    canvas.focus({ preventScroll: true });
    if (replay?.following && (event.button === 0 || event.button === 2)) {
      replay.cyclePlayer(event.button === 0 ? 1 : -1);
      return;
    }
    if (event.button !== 0) return;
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
  canvas.addEventListener('contextmenu', event => {
    if (replay?.following) event.preventDefault();
  });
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
    if (!document.hidden && frameTime > 0) {
      replay?.step(frameTime);
      frameAverage += (Math.min(frameTime, .12) - frameAverage) * .045;
    }
    if (now > nextResolutionCheck) {
      nextResolutionCheck = now + 1800;
      const next = frameAverage > .025 ? Math.max(nativeRatio * .68, pixelRatio - .12) :
        frameAverage < .017 ? Math.min(nativeRatio, pixelRatio + .06) : pixelRatio;
      if (Math.abs(next - pixelRatio) > .01) {
        pixelRatio = next;
        renderer.setPixelRatio(pixelRatio);
        invalidate();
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
    const pose = followed ? replay.playerPose() : null;
    const lens = firstPerson ? observedView(pose) : null;
    const fov = lens?.fov ?? 68;
    scope.hidden = !lens?.scope;
    document.body.classList.toggle('scoped', !scope.hidden);
    if (camera.fov !== fov) {
      camera.fov = fov;
      camera.updateProjectionMatrix();
    }
    if (!pose) {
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
      camera.position.set(pose.x, pose.y, pose.z + povEyeHeight(pose.duck));
      const elevation = -THREE.MathUtils.clamp(pose.pitch, -1.553, 1.553);
      forward.set(Math.cos(pose.yaw) * Math.cos(elevation), Math.sin(pose.yaw) * Math.cos(elevation), Math.sin(elevation));
      camera.lookAt(target.copy(camera.position).add(forward));
    } else {
      followEye.set(pose.x, pose.y, pose.z);
      if (lastFollowed !== followed || lastFollowPosition.distanceToSquared(followEye) > 160 ** 2) {
        followHeading = pose.yaw;
      } else {
        const delta = THREE.MathUtils.euclideanModulo(pose.yaw - followHeading + Math.PI, 2 * Math.PI) - Math.PI;
        followHeading += delta * (1 - Math.exp(-elapsed / .14));
      }
      lastFollowed = followed;
      lastFollowPosition.copy(followEye);
      const heading = followHeading;
      followEye.z += povEyeHeight(pose.duck);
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
    if (!sceneDirty && lastRenderFov === fov &&
        lastRenderPosition.equals(camera.position) && lastRenderRotation.equals(camera.quaternion)) {
      officialMap?.updateTextures(camera, now);
      window.requestAnimationFrame(frame);
      return;
    }
    lastRenderPosition.copy(camera.position);
    lastRenderRotation.copy(camera.quaternion);
    lastRenderFov = fov;
    sceneDirty = false;
    const hideSelf = firstPerson && followed?.visible;
    if (hideSelf) followed.visible = false;
    try {
      renderer.render(scene, camera);
    } finally {
      if (hideSelf) followed.visible = true;
    }
    const model = replay?.viewWeapon ?? null;
    if (model !== displayedWeapon) {
      displayedWeapon = model;
      sourceFrame.clear();
      if (model) {
        if (model.arms && !model.weapon.userData.preview) {
          model.arms.scale.setScalar(.46);
          model.arms.position.set(-2.5, -22, -9);
          model.arms.traverse(part => {
            if (part.isMesh) part.renderOrder = 999;
          });
        }
        if (model.arms) sourceFrame.add(model.arms);
        const viewWeapon = model.weapon;
        sourceFrame.add(viewWeapon);
        const offsets = viewOffsets[viewWeapon.userData.category] ?? viewOffsets.long;
        baseViewPosition.set(...offsets);
      }
    }
    if (displayedWeapon && !lens?.scope) {
      const { shot, reload } = replay.viewMotion();
      const kick = (1 - Math.min(1, (shot ?? 1) / .16)) ** 2;
      const lower = Math.sin(Math.PI * Math.min(1, reload ?? 1));
      povMount.position.copy(baseViewPosition);
      povMount.position.y -= lower * 3.4;
      povMount.position.z += kick * 2;
      povMount.rotation.set(kick * .14 - lower * .15, lower * -.14, lower * .2);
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

  showHelp();
  teleport('T');
  window.requestAnimationFrame(frame);
  if (autoLoadOfficial) {
    setStatus(assetStatus, '正在读取官方地图包…', 'loading');
    try {
      const response = await fetch('assets/Inferno.rmin', { cache: 'no-store' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      await installOfficialMap(await response.blob());
    } catch {
      if (!officialMap) setStatus(assetStatus, '碰撞网格预览 · 官方地图包暂不可用，可手动导入');
    } finally {
      openDemo.hidden = sampleDemo.hidden = false;
    }
  }
}

setup().catch(error => {
  setStatus(assetStatus, `无法启动场景：${error.message}`, 'error');
  console.error(error);
});
