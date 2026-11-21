"""Pack Source 2 Viewer exports of Valve's world-model animations."""

import math
import re

import numpy as np


GAME_UNITS = 1 / 0.0254
RATE = 24


def rotate_vectors(q, vectors):
    axis = q[:3]
    crosses = 2 * np.cross(axis, vectors)
    return vectors + q[3] * crosses + np.cross(axis, crosses)


def compose_rotation(q, rotations):
    xyz, w = rotations[:, :3], rotations[:, 3:]
    return np.column_stack((q[3] * xyz + w * q[:3] + np.cross(q[:3], xyz), q[3] * w[:, 0] - xyz @ q[:3]))


def animation_sources(directory):
    world = directory / "world"
    ground = r"idle(?:_crouch)?|(?:run|walk|crouch)_(?:n|ne|e|se|s|sw|w|nw)"
    air = r"(?:inair|jump)_(?:crouch_)?(?:stand|n|e|s|w)"
    for family in ("rifle", "pistol", "knife"):
        folder = world / family / f"_default_{family}"
        for path in sorted(folder.glob("*.gltf")):
            name = path.stem.removesuffix(f"_{family}")
            if re.fullmatch(f"{ground}|{air}", name):
                yield f"{family}.{name}", path
    for name in ("idle", "idle_crouch"):
        path = world / "grenade" / "_default_grenade" / f"{name}_grenade.vnmclip+non_additive.gltf"
        if path.is_file():
            yield f"grenade.{name}", path
    for name in ("death_lowviolence", "death_chest_a"):
        path = world / "shared" / f"{name}.gltf"
        if path.is_file():
            yield f"shared.{name}", path


def sample_channel(asset, channel, timeline, rotation):
    times = asset.accessor(channel["input"]).reshape(-1)
    values = asset.accessor(channel["output"])
    if channel.get("interpolation", "LINEAR") != "LINEAR":
        raise ValueError("Expected linear animation channels from Source 2 Viewer")
    if len(times) == 1:
        return np.repeat(values, len(timeline), axis=0)
    left = np.clip(np.searchsorted(times, timeline, side="right") - 1, 0, len(times) - 2)
    blend = np.clip((timeline - times[left]) / (times[left + 1] - times[left]), 0, 1)[:, None]
    begin, end = values[left], values[left + 1]
    if rotation:
        end = np.where((begin * end).sum(axis=1, keepdims=True) < 0, -end, end)
    result = begin + (end - begin) * blend
    return result / np.linalg.norm(result, axis=1, keepdims=True) if rotation else result


def pack_world_motion(directory, load, write):
    paths = list(animation_sources(directory))
    by_clip = dict(paths)
    for name in ("rifle", "pistol", "knife"):
        for stance in ("idle", "idle_crouch", "run_n", "walk_n", "crouch_n", "jump_stand", "inair_stand"):
            if f"{name}.{stance}" not in by_clip:
                raise ValueError(f"Missing official animation {name}.{stance}")
    reference = load(by_clip["rifle.idle"])
    bones = [reference.data["nodes"][index]["name"] for index in reference.data["skins"][0]["joints"]]
    bones.remove("root_motion")
    clips = {}
    for key, path in paths:
        asset = load(path)
        nodes = asset.data["nodes"]
        animation = asset.data["animations"][0]
        channels = {(target["node"], target["path"]): animation["samplers"][channel["sampler"]]
                    for channel in animation["channels"] if (target := channel["target"])}
        duration = max(float(asset.accessor(track["input"])[-1, 0]) for track in channels.values())
        count = max(1, math.ceil(duration * RATE)) + 1
        timeline = np.linspace(0, duration, count)
        by_name = {node["name"]: index for index, node in enumerate(nodes)}
        root = nodes[by_name["root_motion"]]
        root_rotation = np.asarray(root["rotation"], dtype=np.float32)
        root_rotation /= np.linalg.norm(root_rotation)
        root_children = set(root.get("children", ()))
        pose = np.empty((count, len(bones), 7), dtype=np.float32)
        for column, name in enumerate(bones):
            index = by_name[name]
            node = nodes[index]
            tracks = []
            for kind, default in (("translation", [0, 0, 0]), ("rotation", [0, 0, 0, 1])):
                channel = channels.get((index, kind))
                if channel is None:
                    tracks.append(np.tile(node.get(kind, default), (count, 1)))
                else:
                    tracks.append(sample_channel(asset, channel, timeline, rotation=kind == "rotation"))
            position, rotation = tracks
            if index in root_children:
                position = rotate_vectors(root_rotation, position)
                rotation = compose_rotation(root_rotation, rotation)
            pose[:, column, :3] = position * GAME_UNITS
            pose[:, column, 3:] = rotation
        # Signed shorts retain 1/256 game unit and quaternion component precision.
        scale = np.array([256] * 3 + [32767] * 4, dtype=np.float32)
        compressed = np.rint(pose * scale)
        if not np.isfinite(compressed).all() or np.max(np.abs(compressed)) > 32767:
            raise ValueError(f"Animation {key} exceeds packed pose range")
        clips[key] = {"count": count, "duration": duration, "pose": write(compressed.astype("<i2").tobytes())}
    print(f"Official world animations packed: {len(clips)}", flush=True)
    return {"bones": bones, "clips": clips}
