import * as THREE from 'three';

const root = '/assets/weapons/';
const normalize = name => String(name ?? '').normalize('NFKD').toLowerCase().replace(/[^a-z0-9]/g, '');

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
  return item;
}

export async function loadWeaponLibrary() {
  const response = await fetch(root + 'catalog.json');
  if (!response.ok) throw new Error('武器库索引读取失败');
  const { aliases, models, anchors } = await response.json();
  const cache = new Map();
  return {
    anchors,
    resolve(name, side) {
      const id = aliases[normalize(name)];
      return id === 'team-knife' ? `weapon_knife_default_${side === 2 ? 't' : 'ct'}` : id;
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
