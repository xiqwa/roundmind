import argparse
from collections import defaultdict
import io
import json
import math
import re
import shutil
import struct
from pathlib import Path

import numpy as np
from PIL import Image

from motion_pack import pack_world_motion


SOURCE_UNITS = 1 / 0.0254
IDENTITY = np.eye(4, dtype=np.float32)
TYPES = {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
TILE = 768


class Export:
    def __init__(self, path):
        self.directory = path.parent
        self.data = json.loads(path.read_text(encoding="utf-8-sig"))
        self.buffers = [
            np.memmap(self.directory / buffer["uri"], mode="r", dtype="u1")
            for buffer in self.data["buffers"]
        ]

    def accessor(self, index):
        definition = self.data["accessors"][index]
        view = self.data["bufferViews"][definition["bufferView"]]
        dtype = np.dtype(TYPES[definition["componentType"]])
        width = WIDTHS[definition["type"]]
        return np.ndarray(
            (definition["count"], width), dtype=dtype, buffer=self.buffers[view["buffer"]],
            offset=view.get("byteOffset", 0) + definition.get("byteOffset", 0),
            strides=(view.get("byteStride", dtype.itemsize * width), dtype.itemsize),
        )

    def nodes(self):
        def visit(index, parent):
            node = self.data["nodes"][index]
            if "matrix" in node:
                transform = parent @ np.asarray(node["matrix"], dtype=np.float32).reshape(4, 4).T
            else:
                transform = parent
                if "mesh" in node and any(key in node for key in ("translation", "rotation", "scale")):
                    raise ValueError("Unexpected TRS transform on Source 2 export mesh")
            if "mesh" in node:
                yield node, transform
            for child in node.get("children", ()):
                yield from visit(child, transform)

        for root in self.data["scenes"][self.data.get("scene", 0)]["nodes"]:
            yield from visit(root, IDENTITY)


def game_positions(points, transform):
    gltf = points @ transform[:3, :3].T + transform[:3, 3]
    return gltf[:, [2, 0, 1]] * SOURCE_UNITS


def parse_entities(path):
    return [
        {key: value.strip().removeprefix('"').removesuffix('"')
         for key, value in re.findall(r"^(\w+)[ \t]+(.+)$", block, re.M)}
        for block in re.split(r"^====\d+====\s*$", path.read_text(encoding="utf-8-sig"), flags=re.M)
    ]


def entity_vector(entity, field):
    return tuple(map(float, entity[field].strip("[] ").split(",")))


class CompetitiveLayout:
    def __init__(self, entities):
        self.disabled = []
        for entity in entities:
            if entity.get("targetname") not in {"[PR#]props.2v2", "[PR#]brush.blocker"}:
                continue
            if entity.get("startdisabled") != "true":
                continue
            model = re.search(r'/([^/"]+)\.vmdl$', entity["model"])[1]
            self.disabled.append((entity["classname"], model, entity_vector(entity, "origin")))
        self.skipped = {"visual": 0, "collision": 0}

    def excludes(self, node, transform, layer):
        name = node["name"]
        origin = transform[[2, 0, 1], 3] * SOURCE_UNITS
        for classname, model, location in self.disabled:
            expected = name.startswith(model + ".") if layer == "visual" else name == classname
            if expected and math.dist(origin, location) <= 0.05:
                self.skipped[layer] += 1
                return True
        return False


def build_collision(exports, layout):
    positions = []
    for path in exports:
        export = Export(path)
        for node, transform in export.nodes():
            tags = node.get("extras", {}).get("InteractAs", [])
            if path.name != "world_physics_physics.gltf" and node["name"] not in {
                "func_brush", "prop_door_rotating", "prop_dynamic", "prop_physics_multiplayer"
            }:
                continue
            if path.name != "world_physics_physics.gltf" and layout.excludes(node, transform, "collision"):
                continue
            if any(tag in tags for tag in ("csgo_grenadeclip", "sky")):
                continue
            for part in export.data["meshes"][node["mesh"]]["primitives"]:
                points = export.accessor(part["attributes"]["POSITION"])
                indices = export.accessor(part["indices"]).reshape(-1)
                positions.append(game_positions(points[indices], transform))
    points = np.concatenate(positions)
    # Weld sub-millimetre export round-off without changing the collision surface.
    unique, inverse = np.unique(np.round(points * 128).astype(np.int32), axis=0, return_inverse=True)
    triangles = inverse.reshape(-1, 3)
    valid = (triangles[:, 0] != triangles[:, 1]) & (triangles[:, 1] != triangles[:, 2]) & (triangles[:, 2] != triangles[:, 0])
    triangles = triangles[valid]
    _, first = np.unique(np.sort(triangles, axis=1), axis=0, return_index=True)
    triangles = triangles[first].astype("<u4")
    vertices = (unique.astype("<f4") / 128).astype("<f4")
    header = struct.pack("<4sIII", b"AWMH", 1, len(vertices), len(triangles))
    return header + vertices.tobytes() + triangles.tobytes()


def get_spawns(entities):
    spawns = {"T": [], "CT": []}
    sides = {"info_player_terrorist": "T", "info_player_counterterrorist": "CT"}
    for entity in entities:
        side = sides.get(entity.get("classname"))
        if not side or entity.get("targetname") != "[PR#]spawnpoints.standard":
            continue
        if entity.get("enabled") != "true" or entity.get("priority") != "0":
            continue
        spawns[side].append([*entity_vector(entity, "origin"), entity_vector(entity, "angles")[1]])
    if min(map(len, spawns.values())) < 5:
        raise ValueError("Expected at least five enabled standard spawns per team")
    return {side: points[:5] for side, points in spawns.items()}


def quaternion_matrix(rotation):
    x, y, z, w = rotation / np.linalg.norm(rotation)
    return np.asarray([
        [1 - 2 * (y*y + z*z), 2 * (x*y - z*w), 2 * (x*z + y*w)],
        [2 * (x*y + z*w), 1 - 2 * (x*x + z*z), 2 * (y*z - x*w)],
        [2 * (x*z - y*w), 2 * (y*z + x*w), 1 - 2 * (x*x + y*y)],
    ], dtype=np.float32)


def align_segment(source, target):
    a = source / np.linalg.norm(source)
    b = target / np.linalg.norm(target)
    x, y, z = np.cross(a, b)
    cross = np.asarray([[0, -z, y], [z, 0, -x], [-y, x, 0]], dtype=np.float32)
    return IDENTITY[:3, :3] + cross + cross @ cross / (1 + np.dot(a, b))


def agent_skins(export, index):
    skin = export.data["skins"][index]
    nodes = export.data["nodes"]
    skeleton = {}

    def visit(index, parent):
        node = nodes[index]
        local = IDENTITY.copy()
        local[:3, :3] = quaternion_matrix(np.asarray(node.get("rotation", [0, 0, 0, 1])))
        local[:3, 3] = node.get("translation", [0, 0, 0])
        matrix = parent @ local
        name = node["name"]
        if name in {"arm_upper_L", "arm_upper_R"}:
            angle = math.radians(-30 if name.endswith("_L") else 30)
            rotation = quaternion_matrix(np.asarray([0, 0, math.sin(angle / 2), math.cos(angle / 2)]))
            matrix[:3, :3] = rotation @ matrix[:3, :3]
        skeleton[index] = matrix
        for child in node.get("children", ()):
            visit(child, matrix)

    for root in export.data["scenes"][0]["nodes"]:
        visit(root, IDENTITY)
    inverse = export.accessor(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
    names = {nodes[i]["name"]: i for i in skeleton}
    pelvis_offset = np.array([0, -.46, -.17], dtype=np.float32)
    overrides = {}
    for side in ("L", "R"):
        upper, lower, foot = (names[f"{joint}_{side}"] for joint in ("leg_upper", "leg_lower", "ankle"))
        hip, knee, ankle = (skeleton[joint][:3, 3] for joint in (upper, lower, foot))
        bent_hip = hip + pelvis_offset
        # Solve the two leg segments with a planted ankle and a forward knee.
        direction = ankle - bent_hip
        distance = np.linalg.norm(direction)
        axis = direction / distance
        femur = np.linalg.norm(knee - hip)
        shin = np.linalg.norm(ankle - knee)
        along = (femur**2 - shin**2 + distance**2) / (2 * distance)
        forward = np.array([0, 0, 1], dtype=np.float32) - axis * axis[2]
        bent_knee = bent_hip + axis * along + forward / np.linalg.norm(forward) * math.sqrt(max(0, femur**2 - along**2))
        for joint, start, end, posed_start, posed_end in (
            (upper, hip, knee, bent_hip, bent_knee), (lower, knee, ankle, bent_knee, ankle),
        ):
            transformed = skeleton[joint].copy()
            transformed[:3, :3] = align_segment(end - start, posed_end - posed_start) @ transformed[:3, :3]
            transformed[:3, 3] = posed_start
            overrides[joint] = transformed
        overrides[foot] = skeleton[foot]

    crouched = {}
    lean = math.radians(14)
    lean_rotation = quaternion_matrix(np.asarray([math.sin(lean / 2), 0, 0, math.cos(lean / 2)]))

    def crouch(index, carry):
        matrix = carry @ skeleton[index]
        if nodes[index]["name"] == "pelvis":
            matrix[:3, 3] += pelvis_offset
        if nodes[index]["name"] == "spine_0":
            matrix[:3, :3] = lean_rotation @ matrix[:3, :3]
        matrix = overrides.get(index, matrix)
        crouched[index] = matrix
        updated = matrix @ np.linalg.inv(skeleton[index])
        for child in nodes[index].get("children", ()):
            crouch(child, updated)

    for root in export.data["scenes"][0]["nodes"]:
        crouch(root, IDENTITY)
    return tuple(np.stack([pose[joint] for joint in skin["joints"]]) @ inverse for pose in (skeleton, crouched))


def extract_part(export, part, transform, colors, skin=None):
    attributes = part["attributes"]
    indices = export.accessor(part["indices"]).reshape(-1)
    used, indices = np.unique(indices, return_inverse=True)
    position = export.accessor(attributes["POSITION"])[used]
    normal = export.accessor(attributes["NORMAL"])[used]
    if skin is not None:
        source_position, source_normal = position, normal
        position, normal = np.zeros_like(position), np.zeros_like(normal)
        weight_sum = np.zeros((len(used), 1), dtype=np.float32)
        for set_index in (0, 1):
            weight_key = f"WEIGHTS_{set_index}"
            if weight_key not in attributes:
                continue
            joints = export.accessor(attributes[f"JOINTS_{set_index}"])[used]
            weights = export.accessor(attributes[weight_key])[used].astype(np.float32)
            if export.data["accessors"][attributes[weight_key]].get("normalized"):
                weights /= 255
            for joint, weight in zip(joints.T, weights.T):
                matrices = skin[joint]
                weight = weight[:, None]
                weight_sum += weight
                position += (np.einsum("nij,nj->ni", matrices[:, :3, :3], source_position) + matrices[:, :3, 3]) * weight
                normal += np.einsum("nij,nj->ni", matrices[:, :3, :3], source_normal) * weight
        position = np.where(weight_sum > 0, position / np.maximum(weight_sum, 1e-8), source_position)
        normal = np.where(weight_sum > 0, normal, source_normal)
    position = game_positions(position, transform).astype("<f4")
    normal = (normal @ np.linalg.inv(transform[:3, :3]))[:, [2, 0, 1]]
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-8)
    normal = np.rint(np.clip(normal, -1, 1) * 127).astype("i1")
    uv = export.accessor(attributes["TEXCOORD_0"])[used].astype("<f2")
    vertex_color = export.accessor(attributes["COLOR_0"])[used] if colors and "COLOR_0" in attributes else None
    return position, normal, uv, indices.astype("u4"), vertex_color


def tiles(part):
    positions, normals, uv, indices, colors = part
    lower, upper = positions.min(axis=0), positions.max(axis=0)
    if (upper - lower).max() <= TILE or len(indices) < 180:
        yield tuple(np.floor((lower + upper) * (0.5 / TILE)).astype(int)), part
        return
    centers = positions[indices.reshape(-1, 3)].mean(axis=1)
    cells = np.floor(centers / TILE).astype(int)
    addresses, bins = np.unique(cells, axis=0, return_inverse=True)
    faces = indices.reshape(-1, 3)
    for index, address in enumerate(addresses):
        subset = faces[bins == index].ravel()
        vertices, remapped = np.unique(subset, return_inverse=True)
        yield tuple(address), (
            positions[vertices], normals[vertices], uv[vertices], remapped.astype("u4"),
            colors[vertices] if colors is not None else None,
        )


def agent_rig(assets, floor):
    nodes = assets.data["nodes"]
    joints = assets.data["skins"][0]["joints"]
    indices = {node: index for index, node in enumerate(joints)}
    parents = {child: index for index, node in enumerate(nodes) for child in node.get("children", ())}
    rig = []
    for joint in joints:
        node = nodes[joint]
        parent = indices.get(parents.get(joint), -1)
        if parent == -1:
            if node["name"] != "root_motion" or "translation" in node or "rotation" in node:
                raise ValueError("Unexpected root of the official agent skeleton")
            translation, rotation = [0, 0, -floor], [.5, .5, .5, .5]
        else:
            translation = [value * SOURCE_UNITS for value in node.get("translation", [0, 0, 0])]
            rotation = node.get("rotation", [0, 0, 0, 1])
        rig.append([node["name"], parent, translation, rotation])
    return rig


def pack(source, entities, out, *, build=2000943, patch=None, motion_exports=None):
    export = Export(source / "de_inferno.gltf") if entities is not None else None
    map_entities = parse_entities(entities) if entities is not None else None
    layout = CompetitiveLayout(map_entities) if map_entities is not None else None
    textures = {}
    parts = []
    materials = []
    with out.with_suffix(".payload").open("w+b") as payload:
        def write(data):
            payload.write(b"\0" * (-payload.tell() % 4))
            span = [payload.tell(), len(data)]
            payload.write(data)
            return span

        collision = None
        if layout is not None:
            collision = write(build_collision([
                source / "world_physics_physics.gltf", source / "de_inferno_physics.gltf"
            ], layout))
            print(f"Collision bytes: {collision[1]:,}", flush=True)

        def texture(assets, prefix, definition, kind, preserve_alpha=False):
            if definition is None:
                return None
            if definition.get("texCoord", 0) != 0:
                raise ValueError(f"Unsupported UV channel for {kind}")
            image_index = assets.data["textures"][definition["index"]]["source"]
            key = f"{prefix}-{image_index}-{kind}-{int(preserve_alpha)}"
            if key not in textures:
                name = assets.data["images"][image_index]["uri"]
                with Image.open(assets.directory / name) as image:
                    image = image.convert("RGBA" if preserve_alpha else "RGB")
                    dimension = 1024 if kind == "color" else 512
                    image.thumbnail((dimension, dimension), Image.Resampling.LANCZOS)
                    compressed = io.BytesIO()
                    image.save(compressed, format="WEBP", quality=88 if kind == "color" else 85, method=2)
                textures[key] = write(compressed.getbuffer())
            return key

        def append_materials(assets, prefix):
            offset = len(materials)
            for material in assets.data["materials"]:
                pbr = material.get("pbrMetallicRoughness", {})
                alpha = material.get("alphaMode", "OPAQUE")
                shader = material.get("extras", {}).get("vmat", {}).get("ShaderName", "")
                materials.append({
                    "color": texture(assets, prefix, pbr.get("baseColorTexture"), "color", alpha != "OPAQUE"),
                    "normal": texture(assets, prefix, material.get("normalTexture"), "normal"),
                    "factor": pbr.get("baseColorFactor", [1, 1, 1, 1]),
                    "roughness": pbr.get("roughnessFactor", 1),
                    "alpha": alpha,
                    "cutoff": material.get("alphaCutoff", 0.5),
                    "double": material.get("doubleSided", False),
                    "overlay": "overlay" in shader,
                })
            return offset

        def write_part(attributes, material):
            positions, normals, uvs, indices, colors = attributes
            span = {
                "material": material, "vertices": len(positions), "faces": len(indices) // 3,
                "positions": write(positions.tobytes()),
                "normals": write(normals.tobytes()),
                "uvs": write(uvs.tobytes()),
                "indices": write(indices.astype("<u2" if len(positions) <= 65536 else "<u4").tobytes()),
            }
            if colors is not None:
                span["colors"] = write(colors.tobytes())
            return span

        if export is not None:
            append_materials(export, "map")
            batches = defaultdict(list)

            for node, transform in export.nodes():
                if "matrix" in node and layout.excludes(node, transform, "visual"):
                    continue
                for part in export.data["meshes"][node["mesh"]]["primitives"]:
                    if part.get("mode", 4) != 4:
                        raise ValueError("Expected triangle-list primitives")
                    material = part["material"]
                    definition = materials[material]
                    geometry = extract_part(export, part, transform, definition["overlay"])
                    if definition["alpha"] == "BLEND" or definition["overlay"]:
                        parts.append(write_part(geometry, material))
                    else:
                        for address, tile in tiles(geometry):
                            batches[(material, address)].append(tile)

            for (material, _), group in batches.items():
                positions, normals, uvs, indices, _ = zip(*group)
                offsets = np.cumsum([0, *(len(pos) for pos in positions[:-1])], dtype=np.uint32)
                batch = (
                    np.concatenate(positions), np.concatenate(normals), np.concatenate(uvs),
                    np.concatenate([index + offset for index, offset in zip(indices, offsets)]), None,
                )
                parts.append(write_part(batch, material))

        agents = {}
        rigs = {}
        animation = pack_world_motion(motion_exports, Export, write) if motion_exports else None
        for team in ("T", "CT"):
            assets = Export(source / "agents" / team / "agent.gltf")
            offset = append_materials(assets, team)
            standing, crouched = (None, None) if animation else agent_skins(assets, 0)
            models = []
            for node, transform in assets.nodes():
                if not any(tag in node["name"] for tag in (".thirdperson_body", ".thirdperson_default_gloves")):
                    continue
                for part in assets.data["meshes"][node["mesh"]]["primitives"]:
                    geometry = extract_part(assets, part, transform, False, standing)
                    models.append((geometry, part, transform))
            minimum_z = min(geometry[0][:, 2].min() for geometry, _, _ in models)
            if animation:
                rigs[team] = agent_rig(assets, float(minimum_z))
            agents[team] = []
            for geometry, part, transform in models:
                geometry[0][:, 2] -= minimum_z
                packed = write_part(geometry, offset + part["material"])
                if animation:
                    if not np.array_equal(transform, IDENTITY):
                        raise ValueError("Expected the agent meshes to share their skeleton's coordinates")
                    used = np.unique(assets.accessor(part["indices"]))
                    joint_ids = assets.accessor(part["attributes"]["JOINTS_0"])[used]
                    weight_accessor = part["attributes"]["WEIGHTS_0"]
                    weights = assets.accessor(weight_accessor)[used].astype(np.float32)
                    weights /= np.maximum(weights.sum(axis=1, keepdims=True), 1e-8)
                    packed["joints"] = write(joint_ids.astype("u1").tobytes())
                    packed["weights"] = write(weights.astype("<f4").tobytes())
                else:
                    bend = extract_part(assets, part, transform, False, crouched)
                    bend[0][:, 2] -= minimum_z
                    packed["crouchPositions"] = write((bend[0] - geometry[0]).astype("<f4").tobytes())
                    packed["crouchNormals"] = write(((bend[1].astype("<f4") - geometry[1]) / 127).tobytes())
                agents[team].append(packed)

        if layout is not None:
            print(f"Competitive filter removed nodes: {layout.skipped}", flush=True)
        print(f"Textures packed: {len(textures):,}", flush=True)
        manifest = json.dumps({
            "version": 3, "build": build, "patch": patch,
            "mode": "competitive" if layout is not None else "agents",
            "collision": collision, "spawns": get_spawns(map_entities) if layout is not None else None,
            "textures": textures, "materials": materials, "parts": parts, "agents": agents,
            **({"agentRigs": rigs, "animation": animation} if animation else {}),
        }, separators=(",", ":"), allow_nan=False).encode()
        with out.with_suffix(".tmp").open("wb") as output:
            output.write(struct.pack("<4sI", b"RMIN", len(manifest)))
            output.write(manifest)
            output.write(b"\0" * (-output.tell() % 4))
            payload.seek(0)
            shutil.copyfileobj(payload, output, 8 * 1024 * 1024)
    out.with_suffix(".tmp").replace(out)
    out.with_suffix(".payload").unlink()
    print(f"{len(parts):,} meshes, {math.ceil(out.stat().st_size / 1024**2):,} MiB", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("entities", type=Path, nargs="?")
    parser.add_argument("output", type=Path)
    parser.add_argument("--agents-only", action="store_true")
    parser.add_argument("--build", type=int, default=2000943)
    parser.add_argument("--patch")
    parser.add_argument("--motion-exports", type=Path)
    args = parser.parse_args()
    if args.agents_only == (args.entities is not None):
        parser.error("Specify an entity export for a map or --agents-only for a character pack")
    if args.motion_exports and not args.agents_only:
        parser.error("Ship optional native animation data in the standalone character pack")
    pack(args.source, args.entities, args.output, build=args.build, patch=args.patch, motion_exports=args.motion_exports)
