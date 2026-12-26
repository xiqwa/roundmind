import * as THREE from 'three';
import {OrbitControls} from '/vendor/three/OrbitControls.js';

const SIDE_COLORS = {T: 0xffc75f, CT: 0x60caff};
const RAY_COLORS = {clear: 0x54efa5, mixed: 0xffb75f, blocked: 0xff7f9e};
const EYE_HEIGHT = 64;

function readMesh(buffer) {
  const header = new DataView(buffer);
  if (header.byteLength < 16 || header.getUint32(0, false) !== 0x41574d48 || header.getUint32(4, true) !== 1) {
    throw new Error('地图碰撞网格格式无效。');
  }
  const points = header.getUint32(8, true);
  const triangles = header.getUint32(12, true);
  if (!points || !triangles || 16 + 12 * (points + triangles) !== buffer.byteLength) {
    throw new Error('地图碰撞网格大小无效。');
  }
  const vertices = new Float32Array(buffer, 16, points * 3);
  const indices = new Uint32Array(buffer, 16 + points * 12, triangles * 3);
  if (!vertices.every(Number.isFinite) || !indices.every(index => index < points)) {
    throw new Error('地图碰撞网格包含无效坐标。');
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(vertices, 3));
  geometry.setIndex(new THREE.BufferAttribute(indices, 1));
  geometry.computeVertexNormals();
  geometry.computeBoundingBox();
  return geometry;
}

function disposeObjects(group) {
  const geometries = new Set(), materials = new Set();
  group.traverse(item => {
    if (item.geometry) geometries.add(item.geometry);
    if (item.material) materials.add(item.material);
  });
  for (const geometry of geometries) geometry.dispose();
  for (const material of materials) {
    material.map?.dispose();
    material.dispose();
  }
  group.clear();
}

function playerLabel(name) {
  const canvas = document.createElement('canvas');
  const context = canvas.getContext('2d');
  const text = Array.from(name).slice(0, 20).join('');
  const font = 'bold 24px system-ui';
  context.font = font;
  canvas.width = Math.ceil(context.measureText(text).width) + 16;
  canvas.height = 36;
  context.font = font;
  context.fillStyle = '#14212ee8';
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = '#fff';
  context.textBaseline = 'middle';
  context.fillText(text, 8, 18);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const label = new THREE.Sprite(new THREE.SpriteMaterial({map: texture, depthWrite: false}));
  label.scale.set(canvas.width * 0.75, 27, 1);
  label.position.z = 85;
  return label;
}

export class Replay3D {
  constructor(host, buffer) {
    this.host = host;
    const geometry = readMesh(buffer);
    try {
      this.renderer = new THREE.WebGLRenderer({antialias: true});
    } catch (error) {
      geometry.dispose();
      throw new Error('浏览器当前无法启用 WebGL 2。');
    }
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
    this.renderer.localClippingEnabled = true;
    this.renderer.domElement.setAttribute('aria-label', 'CS2 碰撞地图与玩家录像重建');
    host.prepend(this.renderer.domElement);
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x14212e);
    this.bounds = geometry.boundingBox;
    this.size = Math.max(300, this.bounds.getSize(new THREE.Vector3()).length());
    this.cutPlane = new THREE.Plane(new THREE.Vector3(0, 0, -1), this.bounds.max.z + 1);
    const material = new THREE.MeshLambertMaterial({color: 0x708698, side: THREE.DoubleSide,
      clippingPlanes: [this.cutPlane]});
    this.scene.add(new THREE.Mesh(geometry, material));
    this.scene.add(new THREE.HemisphereLight(0xe5f4ff, 0x56617a, 1.4));
    const light = new THREE.DirectionalLight(0xfff2da, 1.3);
    light.position.set(-1100, -2000, 4000);
    this.scene.add(light);
    this.camera = new THREE.PerspectiveCamera(60, 1, 2, this.size * 5);
    this.camera.up.set(0, 0, 1);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.maxDistance = this.size * 2;
    this.controls.minDistance = 30;
    this.controls.addEventListener('change', () => this.paint());
    this.players = new THREE.Group();
    this.effects = new THREE.Group();
    this.rays = new THREE.Group();
    this.scene.add(this.players, this.effects, this.rays);
    this.eventMarker = new THREE.Mesh(new THREE.SphereGeometry(14, 12, 8),
      new THREE.MeshBasicMaterial({color: 0xff7997, transparent: true, opacity: 0.8}));
    this.scene.add(this.eventMarker);
    this.markers = new Map();
    this.body = new THREE.CapsuleGeometry(12, 36, 4, 8).rotateX(Math.PI / 2);
    this.heading = new THREE.ConeGeometry(8, 30, 6).rotateZ(-Math.PI / 2).translate(23, 0, 0);
    this.flashRing = new THREE.RingGeometry(16, 20, 20);
    this.flashMaterial = new THREE.MeshBasicMaterial({color: 0xffffdf, side: THREE.DoubleSide});
    this.sideMaterials = Object.fromEntries(Object.entries(SIDE_COLORS).map(([side, color]) =>
      [side, new THREE.MeshBasicMaterial({color})]));
    this.mode = 'orbit';
    this.cameraAvailable = true;
    this.reset();
    this.observer = new ResizeObserver(() => this.paint());
    this.observer.observe(host);
  }

  reset() {
    const target = this.bounds.getCenter(new THREE.Vector3());
    target.z = this.bounds.min.z + 120;
    this.controls.target.copy(target);
    this.camera.position.copy(target).add(new THREE.Vector3(0.38, -0.44, 0.42).multiplyScalar(this.size));
    this.controls.update();
  }

  paint() {
    const {clientWidth: width, clientHeight: height} = this.host;
    if (!width || !height) return;
    const canvas = this.renderer.domElement;
    const ratio = this.renderer.getPixelRatio();
    if (canvas.width !== Math.floor(width * ratio) || canvas.height !== Math.floor(height * ratio)) {
      this.renderer.setSize(width, height, false);
      this.camera.aspect = width / height;
      this.camera.updateProjectionMatrix();
    }
    if (this.cameraAvailable) this.renderer.render(this.scene, this.camera);
    else this.renderer.clear();
  }

  marker(id, side, name) {
    if (!this.markers.has(id)) {
      const group = new THREE.Group();
      const body = new THREE.Mesh(this.body, this.sideMaterials[side]);
      body.position.z = 31;
      const heading = new THREE.Mesh(this.heading, this.sideMaterials[side]);
      heading.position.z = 62;
      const flash = new THREE.Mesh(this.flashRing, this.flashMaterial);
      flash.position.z = 4;
      const label = playerLabel(name);
      group.add(body, heading, flash, label);
      this.players.add(group);
      this.markers.set(id, {group, body, heading, flash, label});
    }
    return this.markers.get(id);
  }

  drawEffects(effects) {
    const key = effects.map(effect => effect.id).join(',');
    if (key === this.effectsKey) return;
    this.effectsKey = key;
    disposeObjects(this.effects);
    for (const effect of effects) {
      if (effect.action === 'blind' || !effect.position?.every(Number.isFinite)) continue;
      const activeZone = effect.radius && effect.end_tick != null;
      const smoke = effect.type === 'smokegrenade';
      const geometry = activeZone ? (smoke ? new THREE.SphereGeometry(effect.radius, 16, 12)
        : new THREE.CircleGeometry(effect.radius, 24)) : new THREE.SphereGeometry(12, 8, 6);
      const color = smoke ? 0xb7cad8 : effect.type === 'fire' ? 0xff9a51 : 0xffe36c;
      const marker = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({
        color, transparent: true, opacity: activeZone ? 0.28 : 0.9, depthWrite: false, side: THREE.DoubleSide
      }));
      marker.position.fromArray(effect.position);
      marker.position.z += activeZone && smoke ? effect.center_height : 3;
      this.effects.add(marker);
    }
  }

  drawRays(lines) {
    const key = lines.map(line => [line.kind, line.source_id, line.target_id, line.state,
      ...line.source, ...line.target].join(':')).join(',');
    if (key === this.raysKey) return;
    this.raysKey = key;
    disposeObjects(this.rays);
    for (const line of lines) {
      if (!RAY_COLORS[line.state]) continue;
      const points = [line.source, line.target].map(([x, y, z]) => new THREE.Vector3(x, y, z + 46));
      this.rays.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points),
        new THREE.LineBasicMaterial({color: RAY_COLORS[line.state]})));
    }
  }

  frame({mode, player, states, names, effects, lines, cut, eventPosition}) {
    const focused = states.find(row => row[0] === player);
    const changed = this.mode !== mode;
    this.mode = mode;
    this.cameraAvailable = mode === 'orbit' || Boolean(focused);
    this.controls.enabled = mode === 'orbit';
    this.cutPlane.constant = mode === 'pov' ? this.bounds.max.z + 1 : cut;
    for (const item of this.markers.values()) item.group.visible = false;
    const flashed = new Set(effects.filter(effect => effect.action === 'blind').map(effect => effect.victim_id));
    for (const [id, side, , x, y, z, yaw] of states) {
      const item = this.marker(id, side, names[id] || id);
      item.group.position.set(x, y, z);
      item.group.visible = mode !== 'pov' || id !== player;
      item.body.material = item.heading.material = this.sideMaterials[side];
      item.heading.visible = Number.isFinite(yaw);
      if (item.heading.visible) item.heading.rotation.z = THREE.MathUtils.degToRad(yaw);
      item.flash.visible = flashed.has(id);
      item.label.visible = mode !== 'pov';
    }
    this.drawEffects(effects);
    this.drawRays(lines);
    this.eventMarker.visible = Boolean(eventPosition?.every(Number.isFinite));
    if (this.eventMarker.visible) {
      this.eventMarker.position.fromArray(eventPosition);
      this.eventMarker.position.z += 16;
    }
    if (mode === 'orbit') {
      if (changed) this.reset();
    } else if (focused) {
      const [, , , x, y, z, yaw, pitch] = focused;
      if (mode === 'pov' && (!Number.isFinite(yaw) || !Number.isFinite(pitch))) {
        this.cameraAvailable = false;
      } else if (mode === 'pov') {
        const heading = THREE.MathUtils.degToRad(yaw);
        const tilt = THREE.MathUtils.degToRad(pitch);
        this.camera.position.set(x, y, z + EYE_HEIGHT);
        this.camera.lookAt(x + Math.cos(heading) * Math.cos(tilt) * 100,
          y + Math.sin(heading) * Math.cos(tilt) * 100, z + EYE_HEIGHT - Math.sin(tilt) * 100);
      } else {
        this.camera.position.set(x + 120, y - 180, z + 160);
        this.camera.lookAt(x, y, z + 42);
      }
    }
    this.paint();
    return this.cameraAvailable;
  }

  dispose() {
    this.observer.disconnect();
    this.controls.dispose();
    disposeObjects(this.scene);
    this.body.dispose();
    this.heading.dispose();
    this.flashRing.dispose();
    this.flashMaterial.dispose();
    for (const material of Object.values(this.sideMaterials)) material.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }
}
