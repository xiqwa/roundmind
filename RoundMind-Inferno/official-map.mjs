import * as THREE from 'three';
import { decodeMesh } from './collision.mjs';
import { makeRiggedAgent, readWorldMotion } from './motion.mjs';

const signature = 0x524d494e;
const textureConcurrency = 6;

export function loadOfficialMap(file, invalidate) {
  return loadPack(file, invalidate, 'competitive');
}

export async function loadOfficialAgents(file, invalidate) {
  const { characters } = await loadPack(file, invalidate, 'agents');
  if (!characters.T || !characters.CT) throw new Error('角色包缺少 T 或 CT 模型');
  return characters;
}

async function loadPack(file, invalidate, mode) {
  const header = new DataView(await file.slice(0, 8).arrayBuffer());
  if (header.byteLength !== 8 || header.getUint32(0) !== signature) throw new Error('地图包格式无效');
  const length = header.getUint32(4, true);
  if (length < 1 || length > 8_000_000 || 8 + length >= file.size) throw new Error('地图包索引无效');
  const manifest = JSON.parse(await file.slice(8, 8 + length).text());
  if (manifest.version !== 3) throw new Error('请选择支持蹲姿的新版地图包');
  if (manifest.mode !== mode) throw new Error('资源包用途不匹配');
  const base = Math.ceil((8 + length) / 4) * 4;
  const data = await file.slice(base).arrayBuffer();
  const { build, patch, spawns, materials, textures, parts, agents } = manifest;
  const group = new THREE.Group();
  const textureCache = new Map();
  const frustum = new THREE.Frustum();
  const cameraProjection = new THREE.Matrix4();
  let pending = 0;
  let lastRefresh = -Infinity;

  function readTexture(key, normal) {
    if (!textureCache.has(key)) {
      const [start, bytes] = textures[key];
      const source = file.slice(base + start, base + start + bytes, 'image/webp');
      const promise = createImageBitmap(source, { colorSpaceConversion: 'none' }).then(bitmap => {
        const texture = new THREE.Texture(bitmap);
        if (!normal) texture.colorSpace = THREE.SRGBColorSpace;
        texture.flipY = false;
        texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
        texture.anisotropy = 4;
        texture.needsUpdate = true;
        return texture;
      });
      textureCache.set(key, promise);
    }
    return textureCache.get(key);
  }

  const renderMaterials = new Map();
  const queuedMaterials = new Set();
  const projectedMaterials = new Set();
  const priorityMaterials = new Set();
  function materialFor(index, colors) {
    const id = index * 2 + Number(Boolean(colors));
    if (!renderMaterials.has(id)) {
      const definition = materials[index];
      const color = new THREE.Color().fromArray(definition.factor);
      const material = new THREE.MeshStandardMaterial({
        color, vertexColors: !!colors, metalness: 0, roughness: Math.max(.3, definition.roughness),
        opacity: definition.factor[3], alphaTest: definition.alpha === 'MASK' ? definition.cutoff : 0,
        transparent: definition.alpha === 'BLEND',
        side: definition.double || definition.overlay ? THREE.DoubleSide : THREE.FrontSide,
        depthWrite: definition.alpha !== 'BLEND',
        polygonOffset: definition.overlay,
        polygonOffsetFactor: definition.overlay ? -1 : 0,
        polygonOffsetUnits: definition.overlay ? -2 : 0,
      });
      renderMaterials.set(id, material);
      if (definition.color || definition.normal) queuedMaterials.add(id);
    }
    return renderMaterials.get(id);
  }

  function makeMesh(part) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(data, part.positions[0], part.vertices * 3), 3));
    geometry.setAttribute('normal', new THREE.BufferAttribute(new Int8Array(data, part.normals[0], part.vertices * 3), 3, true));
    geometry.setAttribute('uv', new THREE.Float16BufferAttribute(new Uint16Array(data, part.uvs[0], part.vertices * 2), 2));
    if (part.colors) {
      geometry.setAttribute('color', new THREE.BufferAttribute(new Uint8Array(data, part.colors[0], part.vertices * 4), 4, true));
    }
    if (part.joints) {
      geometry.setAttribute('skinIndex', new THREE.BufferAttribute(new Uint8Array(data, part.joints[0], part.vertices * 4), 4));
      geometry.setAttribute('skinWeight', new THREE.BufferAttribute(new Float32Array(data, part.weights[0], part.vertices * 4), 4));
    }
    if (part.crouchPositions) {
      geometry.morphTargetsRelative = true;
      geometry.morphAttributes.position = [
        new THREE.BufferAttribute(new Float32Array(data, part.crouchPositions[0], part.vertices * 3), 3),
      ];
      geometry.morphAttributes.normal = [
        new THREE.BufferAttribute(new Float32Array(data, part.crouchNormals[0], part.vertices * 3), 3),
      ];
    }
    const IndexArray = part.vertices > 65536 ? Uint32Array : Uint16Array;
    geometry.setIndex(new THREE.BufferAttribute(new IndexArray(data, part.indices[0], part.faces * 3), 1));
    geometry.computeBoundingSphere();
    const mesh = new THREE.Mesh(geometry, materialFor(part.material, part.colors));
    mesh.matrixAutoUpdate = false;
    mesh.userData.materialId = part.material * 2 + Number(!!part.colors);
    return mesh;
  }

  for (let i = 0; i < parts.length; i++) {
    group.add(makeMesh(parts[i]));
    if (i && i % 512 === 0) await new Promise(resolve => setTimeout(resolve, 0));
  }
  const characters = {};
  const animation = readWorldMotion(manifest.animation, data);
  for (const [team, modelParts] of Object.entries(agents)) {
    const meshes = modelParts.map(makeMesh);
    const surfaces = meshes.map(({ geometry, material, userData: { materialId } }) => {
      priorityMaterials.add(materialId);
      return { geometry, material, materialId };
    });
    const rig = manifest.agentRigs?.[team];
    const character = rig ? makeRiggedAgent(rig, surfaces, animation) : new THREE.Group().add(...meshes);
    characters[team] = character;
  }
  let collision;
  if (mode === 'competitive') {
    const [offset, bytes] = manifest.collision;
    collision = decodeMesh(data.slice(offset, offset + bytes));
  }

  async function loadMaterialTextures(id) {
    const material = renderMaterials.get(id);
    const definition = materials[Math.floor(id / 2)];
    const [map, normalMap] = await Promise.all([
      definition.color ? readTexture(definition.color, false) : null,
      definition.normal ? readTexture(definition.normal, true) : null,
    ]);
    material.map = map;
    material.normalMap = normalMap;
    material.needsUpdate = true;
    invalidate();
  }

  if (mode === 'agents') {
    const ids = Array.from(priorityMaterials);
    for (let index = 0; index < ids.length; index += textureConcurrency) {
      await Promise.all(ids.slice(index, index + textureConcurrency).map(loadMaterialTextures));
    }
  }

  function streamVisibleTextures() {
    for (const id of projectedMaterials) {
      if (pending >= textureConcurrency) break;
      if (!queuedMaterials.delete(id)) continue;
      pending++;
      void loadMaterialTextures(id).catch(error => console.error(error)).finally(() => {
        pending--;
        streamVisibleTextures();
      });
    }
  }

  function updateTextures(camera, now) {
    if (now - lastRefresh < 75 || !queuedMaterials.size) return;
    lastRefresh = now;
    frustum.setFromProjectionMatrix(cameraProjection.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
    projectedMaterials.clear();
    for (const id of priorityMaterials) {
      if (queuedMaterials.has(id)) projectedMaterials.add(id);
    }
    for (const mesh of group.children) {
      const id = mesh.userData.materialId;
      if (queuedMaterials.has(id) && frustum.intersectsSphere(mesh.geometry.boundingSphere)) projectedMaterials.add(id);
    }
    streamVisibleTextures();
  }

  return { group, collision, spawns, build, patch, characters, updateTextures };
}
