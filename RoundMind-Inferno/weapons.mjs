import * as THREE from 'three';

const root = '/assets/weapons/';
const normalize = name => String(name ?? '').normalize('NFKD').toLowerCase().replace(/[^a-z0-9]/g, '');

const pistols = new Set(['glock18', 'usps', 'p2000', 'p250', 'deserteagle', 'cz75auto',
  'dualberettas', 'fiveseven', 'tec9', 'r8revolver', 'zeusx27']);

function previewCategory(name) {
  const id = normalize(name);
  if (!id) return null;
  if (/knife|bayonet|karambit|dagger|tanto/.test(id)) return 'knife';
  if (/grenade|flashbang|molotov|^c4/.test(id)) return 'grenade';
  return pistols.has(id) ? 'pistol' : 'long';
}

export function previewWeaponLibrary() {
  const steel = new THREE.MeshStandardMaterial({ color: 0x566473, roughness: .42, metalness: .24 });
  const grip = new THREE.MeshStandardMaterial({ color: 0x29343c, roughness: .86 });
  const fabric = new THREE.MeshStandardMaterial({ color: 0x65717b, roughness: .92 });
  const models = new Map();
  const anchors = [[7, -10, 39], [7, -10, 29]];

  function block(group, material, dimensions, position, tilt = 0) {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(...dimensions), material);
    mesh.position.set(...position);
    mesh.rotation.y = tilt;
    group.add(mesh);
  }

  function barrel(group, radius, length, x) {
    const geometry = new THREE.CylinderGeometry(radius, radius, length, 8).rotateZ(Math.PI / 2);
    const mesh = new THREE.Mesh(geometry, steel);
    mesh.position.set(x, 0, 1);
    group.add(mesh);
  }

  const arms = new THREE.Group();
  block(arms, fabric, [15, 3.6, 4], [-6, 2.3, -5.1], -.3);
  block(arms, fabric, [15, 3.6, 4], [0, -4, -5.4], -.2);

  return {
    preview: true,
    anchors: { T: anchors, CT: anchors },
    resolve: previewCategory,
    async load(category) {
      if (!models.has(category)) {
        const model = new THREE.Group();
        model.userData = { category, preview: true };
        if (category === 'knife') {
          block(model, grip, [5, 1.6, 1.5], [0, 0, 0]);
          block(model, steel, [7, .45, 1.7], [5, 0, .35], -.09);
        } else if (category === 'grenade') {
          const shell = new THREE.Mesh(new THREE.CylinderGeometry(2.1, 2.1, 5.4, 10), grip);
          shell.rotation.x = Math.PI / 2;
          model.add(shell);
          block(model, steel, [1.7, 1.4, 2], [0, 0, 2.8]);
        } else {
          const pistol = category === 'pistol';
          block(model, steel, [pistol ? 8 : 17, pistol ? 2.1 : 3.15, 2.5], [pistol ? 2.1 : 7, 0, .65]);
          block(model, grip, [2.2, 2.2, 4.7], [0, 0, -2.35], -.23);
          barrel(model, pistol ? .55 : .85, pistol ? 3 : 11, pistol ? 6.4 : 18.7);
          if (!pistol) {
            block(model, grip, [4.8, 2.5, 5.7], [6.7, 0, -3], -.19);
            block(model, grip, [8, 2, 2.6], [-5.3, 0, .3]);
            block(model, steel, [7, 2.1, 1.5], [4.8, 0, 2.4]);
          }
        }
        models.set(category, model);
      }
      return models.get(category);
    },
    async loadArms() { return arms; },
  };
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
