import * as THREE from 'three';

const root = '/assets/weapons/';
const normalize = name => String(name ?? '').normalize('NFKD').toLowerCase().replace(/[^a-z0-9]/g, '');

function splitArms(model, bounds) {
  const arms = new THREE.Group();
  arms.userData = model.userData;
  const span = bounds.max.z - bounds.min.z;
  for (const side of [-1, 1]) {
    const arm = new THREE.Group();
    const palm = new THREE.Vector3();
    const shoulder = new THREE.Vector3();
    const point = new THREE.Vector3();
    let palmCount = 0;
    let shoulderCount = 0;
    for (const mesh of model.children) {
      const { position } = mesh.geometry.attributes;
      const source = mesh.geometry.index.array;
      const indices = [];
      for (let i = 0; i < source.length; i += 3) {
        const [a, b, c] = [source[i], source[i + 1], source[i + 2]];
        if ((position.getY(a) + position.getY(b) + position.getY(c)) * side > 0) indices.push(a, b, c);
      }
      if (!indices.length) continue;
      for (const vertex of new Set(indices)) {
        point.fromBufferAttribute(position, vertex);
        if (point.z <= bounds.min.z + span * .28) {
          palm.add(point);
          palmCount++;
        }
        if (point.z >= bounds.max.z - span * .22) {
          shoulder.add(point);
          shoulderCount++;
        }
      }
      const geometry = new THREE.BufferGeometry();
      for (const [name, attribute] of Object.entries(mesh.geometry.attributes)) geometry.setAttribute(name, attribute);
      geometry.setIndex(indices);
      arm.add(new THREE.Mesh(geometry, mesh.material));
    }
    if (!palmCount || !shoulderCount) continue;
    palm.divideScalar(palmCount);
    shoulder.divideScalar(shoulderCount);
    arm.userData = { side, palm: palm.toArray(), direction: palm.clone().sub(shoulder).normalize().toArray() };
    arms.add(arm);
  }
  return arms;
}

export function poseWeaponArms(arms, weapon) {
  const { category, bounds } = weapon.userData;
  const length = bounds.front - bounds.rear;
  const height = bounds.top - bounds.bottom;
  const grip = new THREE.Vector3();
  const palm = new THREE.Vector3();
  const direction = new THREE.Vector3();
  const reach = new THREE.Vector3();
  for (const arm of arms.children) {
    const { side } = arm.userData;
    const right = side < 0;
    arm.visible = right || (category !== 'knife' && category !== 'grenade');
    if (!arm.visible) continue;
    const fraction = right ? .29 : category === 'pistol' ? .42 : .58;
    grip.set(bounds.rear + length * fraction, bounds.lateral + side * .8, bounds.bottom + height * .37);
    direction.fromArray(arm.userData.direction);
    reach.set(1, -side * .28, .52).normalize();
    arm.quaternion.setFromUnitVectors(direction, reach);
    arm.scale.setScalar(.7);
    palm.fromArray(arm.userData.palm).multiplyScalar(.7).applyQuaternion(arm.quaternion);
    arm.position.copy(grip).sub(palm);
  }
}

async function readModel(id, category) {
  const response = await fetch(root + id + '.rmwp');
  if (!response.ok) throw new Error(`武器模型 ${id} 读取失败`);
  const file = await response.blob();
  const header = new DataView(await file.slice(0, 8).arrayBuffer());
  if (header.byteLength !== 8 || header.getUint32(0) !== 0x524d5750) throw new Error('武器模型格式错误');
  const size = header.getUint32(4, true);
  if (!size || size >= file.size - 8) throw new Error('武器模型索引错误');
  const manifest = JSON.parse(await file.slice(8, 8 + size).text());
  const base = Math.ceil((8 + size) / 4) * 4;
  const buffer = await file.slice(base).arrayBuffer();
  const textures = new Map();
  function loadTexture(span, colorSpace) {
    if (!span) return Promise.resolve(null);
    const key = `${span[0]}:${colorSpace}`;
    if (!textures.has(key)) {
      const image = file.slice(base + span[0], base + span[0] + span[1], 'image/webp');
      textures.set(key, createImageBitmap(image, { colorSpaceConversion: 'none' }).then(bitmap => {
        const texture = new THREE.Texture(bitmap);
        texture.colorSpace = colorSpace;
        texture.flipY = false;
        texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
        texture.anisotropy = 4;
        texture.needsUpdate = true;
        return texture;
      }));
    }
    return textures.get(key);
  }
  const materials = new Map(await Promise.all(Object.entries(manifest.materials).map(async ([key, definition]) => {
    const [map, normalMap] = await Promise.all([
      loadTexture(definition.map, THREE.SRGBColorSpace),
      loadTexture(definition.normal, THREE.NoColorSpace),
    ]);
    return [Number(key), new THREE.MeshStandardMaterial({
      map, normalMap, color: new THREE.Color().fromArray(definition.color),
      opacity: definition.color[3], transparent: definition.alpha === 'BLEND',
      alphaTest: definition.alpha === 'MASK' ? definition.cutoff : 0,
      side: definition.double ? THREE.DoubleSide : THREE.FrontSide,
      roughness: .72, metalness: .12,
    })];
  })));
  const item = new THREE.Group();
  item.userData = { weaponId: id, category };
  for (const part of manifest.parts) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(
      new Float32Array(buffer, part.position[0], part.vertices * 3), 3));
    geometry.setAttribute('normal', new THREE.BufferAttribute(
      new Int8Array(buffer, part.normal[0], part.vertices * 3), 3, true));
    geometry.setAttribute('uv', new THREE.Float16BufferAttribute(
      new Uint16Array(buffer, part.uv[0], part.vertices * 2), 2));
    geometry.setIndex(new THREE.BufferAttribute(new Uint32Array(buffer, part.index[0], part.count), 1));
    item.add(new THREE.Mesh(geometry, materials.get(part.material)));
  }
  const bounds = new THREE.Box3().setFromObject(item);
  item.userData.bounds = {
    rear: bounds.min.x, front: bounds.max.x, bottom: bounds.min.z, top: bounds.max.z,
    lateral: (bounds.min.y + bounds.max.y) / 2,
  };
  return category === 'arms' ? splitArms(item, bounds) : item;
}

export async function loadWeaponLibrary() {
  const response = await fetch(root + 'catalog.json');
  if (!response.ok) throw new Error('武器库索引读取失败');
  const { aliases, models, anchors } = await response.json();
  const cache = new Map();
  function resolve(name, side) {
    const id = aliases[normalize(name)];
    return id === 'team-knife' ? `weapon_knife_default_${side === 2 ? 't' : 'ct'}` : id;
  }
  return {
    anchors,
    resolve,
    category(name, side) {
      return models[resolve(name, side)];
    },
    load(id) {
      if (!models[id]) return Promise.resolve(null);
      if (!cache.has(id)) {
        cache.set(id, readModel(id, models[id]).catch(error => {
          cache.delete(id);
          throw error;
        }));
      }
      return cache.get(id);
    },
    loadArms() {
      return this.load('weapon_arms');
    },
  };
}
