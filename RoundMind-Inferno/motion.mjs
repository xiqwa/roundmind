import { BufferAttribute, MathUtils } from 'three';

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
  const joints = [
    [model.getObjectByName('leg-left'), 1],
    [model.getObjectByName('leg-right'), -1],
    [model.getObjectByName('arm-left'), -.55],
    [model.getObjectByName('arm-right'), .55],
  ].filter(([joint]) => joint);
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
    if (joints.length) body.position.z -= duck * 10;
    for (const [joint, direction] of joints) {
      joint.rotation.y = cycle * direction * .6 + stance * (joint.name.startsWith('leg') ? -.34 : .19);
    }
    for (const influence of morphs) {
      influence[0] = stance;
      if (influence.length > 1) influence[1] = cycle;
    }
  };
}
