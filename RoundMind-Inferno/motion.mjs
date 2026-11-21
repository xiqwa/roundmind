import { Bone, BufferAttribute, Group, MathUtils, Matrix4, Quaternion, Skeleton, SkinnedMesh, Sphere, Vector3 } from 'three';

export function prepareAgentMotion(character) {
  character.traverse(mesh => {
    const geometry = mesh.geometry;
    if (!mesh.morphTargetInfluences || geometry.morphAttributes.position.length !== 1) return;
    const { position } = geometry.attributes;
    const stride = new Float32Array(position.count * 3);
    for (let index = 0; index < position.count; index++) {
      const leg = 1 - MathUtils.smoothstep(position.getZ(index), 3, 34);
      const side = MathUtils.clamp(position.getY(index) / 4, -1, 1);
      stride[index * 3] = 15 * side * leg;
    }
    geometry.morphAttributes.position.push(new BufferAttribute(stride, 3));
    geometry.morphAttributes.normal.push(new BufferAttribute(new Float32Array(stride.length), 3));
    mesh.updateMorphTargets();
  });
}

export function bindPlayerMotion(model) {
  const body = model.getObjectByName('player-body');
  const rig = agentInstances.get(body?.children[0]);
  if (rig) return bindRigMotion(rig);
  const morphs = [];
  body?.traverse(mesh => {
    if (mesh.morphTargetInfluences) morphs.push(mesh.morphTargetInfluences);
  });

  return ({ seconds, speed, duck, airborne, death }) => {
    if (!body) return;
    const stride = Math.sin(seconds * 2 * Math.PI * 2.15) * MathUtils.clamp(speed / 210, 0, 1);
    const cycle = airborne ? 0 : stride * (1 - .45 * duck);
    const falling = MathUtils.smoothstep(death ?? 0, 0, .46);
    const stance = airborne ? Math.max(.42, duck) : duck;
    body.rotation.y = Math.PI * -.48 * falling + Math.abs(cycle) * .065 * (1 - falling);
    body.rotation.x = Math.PI * .17 * falling;
    body.position.z = airborne || falling ? 0 : Math.abs(cycle) * 1.65;
    for (const influence of morphs) {
      influence[0] = stance;
      if (influence.length > 1) influence[1] = cycle;
    }
  };
}

const agentDefinitions = new WeakMap();
const agentInstances = new WeakMap();
const sphere = new Sphere(new Vector3(0, 0, 36), 61);
const directions = ['n', 'nw', 'w', 'sw', 's', 'se', 'e', 'ne'];
const airDirections = ['n', 'w', 's', 'e'];
const poseWidth = 7;

export function readWorldMotion(animation, data) {
  if (!animation) return null;
  const { bones, clips } = animation;
  return {
    bones,
    clips: Object.fromEntries(Object.entries(clips).map(([key, { count, duration, pose: [offset, length] }]) => [
      key, { count, duration, pose: new Int16Array(data, offset, length / 2) },
    ])),
  };
}

export function makeRiggedAgent(rig, surfaces, animation) {
  const group = new Group();
  const bones = rig.map(([name, , position, rotation]) => {
    const bone = new Bone();
    bone.name = name;
    bone.position.fromArray(position);
    bone.quaternion.fromArray(rotation).normalize();
    return bone;
  });
  for (const [index, [, parent]] of rig.entries()) {
    (parent < 0 ? group : bones[parent]).add(bones[index]);
  }
  group.updateMatrixWorld(true);
  const skeleton = new Skeleton(bones);
  for (const { geometry, material, materialId } of surfaces) {
    const mesh = new SkinnedMesh(geometry, material);
    mesh.boundingSphere = sphere;
    mesh.userData.materialId = materialId;
    mesh.bind(skeleton, new Matrix4());
    group.add(mesh);
  }
  agentDefinitions.set(group, { rig, surfaces, animation });
  const byName = new Map(bones.map(bone => [bone.name, bone]));
  agentInstances.set(group, { bones: animation.bones.map(name => byName.get(name)), byName, clips: animation.clips });
  return group;
}

export function clonePlayerModel(model) {
  const definition = agentDefinitions.get(model);
  if (definition) return makeRiggedAgent(definition.rig, definition.surfaces, definition.animation);
  const clone = model.clone(false);
  for (const child of model.children) clone.add(clonePlayerModel(child));
  return clone;
}

export function disposePlayerSkins(group) {
  const skeletons = new Set();
  group.traverse(object => {
    if (object.isSkinnedMesh) skeletons.add(object.skeleton);
  });
  for (const skeleton of skeletons) skeleton.dispose();
}

export function poseWeaponBone(model) {
  const body = model.getObjectByName('player-body');
  return agentInstances.get(body?.children[0])?.byName.get('wpn') ?? null;
}

export function standAtSpawn(model) {
  const pose = bindPlayerMotion(model);
  pose({ category: 'knife', seconds: 0, speed: 0, duck: 0 });
}

function blendPose(target, source, amount) {
  for (let index = 0; index < target.length; index += poseWidth) {
    for (let i = index; i < index + 3; i++) target[i] = MathUtils.lerp(target[i], source[i], amount);
    const x = index + 3, y = x + 1, z = x + 2, w = x + 3;
    const sign = target[x] * source[x] + target[y] * source[y] + target[z] * source[z] + target[w] * source[w] < 0 ? -1 : 1;
    for (let i = x; i <= w; i++) target[i] = MathUtils.lerp(target[i], source[i] * sign, amount);
  }
}

function sampleClip(clip, phase, target) {
  const sample = MathUtils.clamp(phase, 0, 1) * (clip.count - 1);
  const low = Math.floor(sample);
  const high = Math.min(low + 1, clip.count - 1);
  const amount = sample - low;
  const before = low * target.length;
  const after = high * target.length;
  const { pose } = clip;
  for (let index = 0; index < target.length; index += poseWidth) {
    const a = before + index, b = after + index;
    for (let i = 0; i < 3; i++) target[index + i] = MathUtils.lerp(pose[a + i], pose[b + i], amount) / 256;
    const dot = pose[a + 3] * pose[b + 3] + pose[a + 4] * pose[b + 4] + pose[a + 5] * pose[b + 5] + pose[a + 6] * pose[b + 6];
    const sign = dot < 0 ? -1 : 1;
    for (let i = 3; i < 7; i++) target[index + i] = MathUtils.lerp(pose[a + i], pose[b + i] * sign, amount) / 32767;
  }
}

function bindRigMotion({ bones, byName, clips }) {
  const length = bones.length * poseWidth;
  const standing = new Float32Array(length), crouch = new Float32Array(length);
  const blend = new Float32Array(length), directional = new Float32Array(length);
  const upperBody = byName.get('spine_3');
  const head = byName.get('head_0');
  const weapon = byName.get('wpnPivot');
  const spine = ['pelvis', 'spine_0', 'spine_1', 'spine_2'].map(name => byName.get(name));
  const pitchAxis = new Vector3(1, 0, 0);
  const rotation = new Quaternion(), parent = new Quaternion(), local = new Quaternion();
  const chest = new Vector3(), segment = new Vector3();

  function aimUpperBody(pitch) {
    const aim = MathUtils.clamp(pitch, -1.3, 1.3);
    chest.set(0, 0, 0);
    parent.identity();
    for (const joint of spine) {
      chest.add(segment.copy(joint.position).applyQuaternion(parent));
      parent.multiply(joint.quaternion);
    }
    chest.add(segment.copy(upperBody.position).applyQuaternion(parent));
    rotation.setFromAxisAngle(pitchAxis, aim * .72);
    local.copy(parent).invert().multiply(rotation).multiply(parent);
    upperBody.quaternion.premultiply(local);
    weapon.position.sub(chest).applyQuaternion(rotation).add(chest);
    weapon.quaternion.premultiply(rotation);
    head.quaternion.multiply(rotation.setFromAxisAngle(pitchAxis, aim * .18));
  }

  function directionalMotion(family, action, angle, phase, target) {
    const choices = action === 'walk' || action === 'run' || action === 'crouch' ? directions : airDirections;
    const index = MathUtils.euclideanModulo(angle / (2 * Math.PI) * choices.length, choices.length);
    const before = Math.floor(index);
    const fallback = clips[`${family}.${action}_${choices === directions ? 'n' : 'stand'}`];
    sampleClip(clips[`${family}.${action}_${choices[before]}`] ?? fallback, phase, target);
    const amount = index - before;
    if (amount > .01) {
      sampleClip(clips[`${family}.${action}_${choices[(before + 1) % choices.length]}`] ?? fallback, phase, directional);
      blendPose(target, directional, amount);
    }
  }

  return ({ seconds, speed, duck, category, angle = 0, phase = 0, airborne, airTime, death, pitch = 0 }) => {
    const family = category === 'pistol' || category === 'knife' ? category : category === 'grenade' ? 'knife' : 'rifle';
    const idleFamily = category === 'grenade' && clips['grenade.idle'] && clips['grenade.idle_crouch'] ? 'grenade' : family;
    const idle = clips[`${idleFamily}.idle`];
    const lowIdle = clips[`${idleFamily}.idle_crouch`];
    sampleClip(idle, seconds / idle.duration % 1, standing);
    if (duck > .001) sampleClip(lowIdle, seconds / lowIdle.duration % 1, crouch);

    if (airborne && death === undefined) {
      const jump = clips[`${family}.jump_stand`];
      const action = airTime < jump.duration ? 'jump' : 'inair';
      const highPhase = Math.min(1, (action === 'jump' ? airTime / jump.duration : (airTime - jump.duration) * 2) || 0);
      const moving = speed > 45;
      if (moving && clips[`${family}.${action}_n`]) directionalMotion(family, action, angle, highPhase, blend);
      else sampleClip(clips[`${family}.${action}_stand`], highPhase, blend);
      blendPose(standing, blend, MathUtils.smoothstep(airTime, 0, .08));
      if (duck > .001) {
        const lowAction = `${action}_crouch`;
        if (moving && clips[`${family}.${lowAction}_n`]) directionalMotion(family, lowAction, angle, highPhase, blend);
        else sampleClip(clips[`${family}.${lowAction}_stand`], highPhase, blend);
        blendPose(crouch, blend, MathUtils.smoothstep(airTime, 0, .08));
      }
    } else if (speed > 8 && death === undefined) {
      const locomotion = MathUtils.smoothstep(speed, 8, 65);
      const running = MathUtils.smoothstep(speed, 103, 188);
      directionalMotion(family, 'walk', angle, phase, blend);
      blendPose(standing, blend, locomotion * (1 - running));
      if (running > .001) {
        directionalMotion(family, 'run', angle, phase, blend);
        blendPose(standing, blend, running);
      }
      if (duck > .001) {
        directionalMotion(family, 'crouch', angle, phase, blend);
        blendPose(crouch, blend, locomotion);
      }
    }
    if (duck > .001) blendPose(standing, crouch, duck);
    if (death !== undefined) {
      const clip = clips['shared.death_lowviolence'] ?? clips['shared.death_chest_a'];
      if (clip) {
        sampleClip(clip, death / clip.duration, blend);
        blendPose(standing, blend, MathUtils.smoothstep(death, 0, .12));
      }
    }
    for (let index = 0; index < bones.length; index++) {
      const bone = bones[index];
      if (!bone) continue;
      const offset = index * poseWidth;
      bone.position.fromArray(standing, offset);
      bone.quaternion.fromArray(standing, offset + 3).normalize();
    }
    if (death === undefined && Math.abs(pitch) > .01) aimUpperBody(pitch);
  };
}

export function canInterpolateRow(row, next, gap, sampleStep) {
  return next?.[1] === row[1] && row[2] > 0 && next[2] > 0 && gap > 0 && gap <= sampleStep * 2 &&
    Math.hypot(next[3] - row[3], next[4] - row[4], next[5] - row[5]) < 96;
}

export function trackPlayerMotion(round, tickRate, sampleStep) {
  const previous = new Map();
  return round.frames.map(([time, rows]) => {
    const samples = new Map();
    for (const row of rows) {
      const slot = row[0];
      const last = previous.get(slot);
      const airborne = Boolean(row[14]);
      const continuous = last && canInterpolateRow(last.row, row, time - last.time, sampleStep);
      const sample = { row, time, phase: 0, airStart: time, vx: 0, vy: 0 };
      if (continuous) {
        const dt = (time - last.time) / tickRate;
        sample.vx = (row[3] - last.row[3]) / dt;
        sample.vy = (row[4] - last.row[4]) / dt;
        const speed = Math.hypot(sample.vx, sample.vy);
        const stride = MathUtils.lerp(103, 159, MathUtils.smoothstep(speed, 103, 188));
        const phase = last.phase + (row[14] || last.row[14] ? 0 : speed * dt / MathUtils.lerp(stride, 60, row[8]));
        sample.phase = phase;
        if (airborne && last.row[14]) sample.airStart = last.airStart;
      }
      previous.set(slot, sample);
      samples.set(slot, sample);
    }
    return samples;
  });
}
