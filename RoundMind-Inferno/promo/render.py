"""RoundMind promo: build the Inferno B scene in Blender from the pro demo and render frames.

Usage (Blender's Python module, bpy 5.x):
  python render.py --start A --end B [--skip-existing] [--out frames]      # frames A..B-1 -> NNNN.png
Defaults are the approved look: EEVEE, 1280x720, 6 samples, AgX Medium High Contrast (see "Look / render
defaults" below). Assets: $ROUNDMIND_REPO (default /home/user/roundmind); timeline.json next to this file.
Any frame range can be rendered on its own: the script replays the shot from its cut to warm up the camera
and walk cycles, so chunks rendered on different machines match.
"""
import argparse
import bisect
import gzip
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
# Assets come from the RoundMind checkout: $ROUNDMIND_REPO (default /home/user/roundmind), either the folder
# that contains RoundMind-Inferno or RoundMind-Inferno itself. timeline.json sits next to this script.
_ROOT = Path(os.environ.get('ROUNDMIND_REPO', '/home/user/roundmind')).expanduser()
REPO = _ROOT / 'RoundMind-Inferno' if (_ROOT / 'RoundMind-Inferno' / 'assets').is_dir() else _ROOT
if not (REPO / 'assets' / 'de_inferno.mesh').is_file():
    raise SystemExit(f'RoundMind assets not found under {REPO} (set ROUNDMIND_REPO)')
# Headless EEVEE needs a surfaceless EGL context (Mesa llvmpipe on machines without a GPU).
if not os.environ.get('DISPLAY') and not os.environ.get('WAYLAND_DISPLAY'):
    os.environ.setdefault('EGL_PLATFORM', 'surfaceless')
OFFICIAL = REPO / 'assets' / 'official'
U = 0.0254  # game units (inches) -> metres
import bpy  # noqa: E402  (after EGL_PLATFORM is set)
from mathutils import Matrix, Quaternion, Vector  # noqa: E402

TIMELINE = json.loads((HERE / 'timeline.json').read_text(encoding='utf-8'))
FPS = TIMELINE['fps']

# ----------------------------------------------------------------------------------------------------------
# Demo data: player states at any video time.
# ----------------------------------------------------------------------------------------------------------
DEMO = json.loads(gzip.open(REPO / 'assets' / 'demo-sample.json.gz').read())
RATE = DEMO['tickRate']
NAMES = [p['name'] for p in DEMO['players']]
IDS = {p['id']: i for i, p in enumerate(DEMO['players'])}


def section_at(t):
    for section in TIMELINE['sections']:
        if section['start'] <= t < section['end'] or (section is TIMELINE['sections'][-1] and t >= section['start']):
            return section
    return TIMELINE['sections'][-1]


def demo_time(t):
    """Video seconds -> (round dict, demo seconds after round live)."""
    section = section_at(t)
    name = section['name']
    attack = next(s for s in TIMELINE['sections'] if s['name'] == 'attack')
    defense = next(s for s in TIMELINE['sections'] if s['name'] == 'defense')
    if name == 'intro':
        # The intro flies over B while the attackers are already walking in.
        return attack['round'], attack['demo_segments'][0][0] - (attack['start'] - t)
    if name == 'outro':
        return defense['round'], defense['demo_segments'][-1][1] + min(1.5, (t - section['start']) * .25)
    local = t - section['start']
    for start, end in section['demo_segments']:
        if local < end - start or (start, end) == tuple(section['demo_segments'][-1]):
            return section['round'], start + local
        local -= end - start
    return section['round'], section['demo_segments'][-1][1]


class Round:
    def __init__(self, number):
        self.data = DEMO['rounds'][number - 1]
        self.ticks = [frame[0] for frame in self.data['frames']]
        self.live = self.data['live']
        self.deaths = {}
        for tick, attacker, victim, *_ in self.data['kills']:
            if victim in IDS:
                self.deaths[IDS[victim]] = (tick, IDS.get(attacker))
        self.cache = {}

    def row(self, index, slot):
        for row in self.data['frames'][index][1]:
            if row[0] == slot:
                return row
        return None

    def pose(self, slot, tick):
        """Interpolated pose (game units, degrees) of a living player, or None."""
        index = max(0, bisect.bisect_right(self.ticks, tick) - 1)
        row = self.row(index, slot)
        if not row or row[2] <= 0:
            return None
        nxt = self.row(index + 1, slot) if index + 1 < len(self.ticks) else None
        if nxt and nxt[2] > 0 and math.dist(row[3:6], nxt[3:6]) < 96:
            f = (tick - self.ticks[index]) / max(1, self.ticks[index + 1] - self.ticks[index])
            f = min(1, max(0, f))
        else:
            nxt, f = row, 0
        lerp = lambda a, b: a + (b - a) * f  # noqa: E731
        dyaw = (nxt[6] - row[6] + 180) % 360 - 180
        return {
            'x': lerp(row[3], nxt[3]), 'y': lerp(row[4], nxt[4]), 'z': lerp(row[5], nxt[5]),
            'yaw': row[6] + dyaw * f, 'pitch': lerp(row[7], nxt[7]), 'duck': lerp(row[8], nxt[8]),
            'side': row[1], 'weapon': row[9] or '',
        }

    def speed(self, slot, tick):
        a, b = self.pose(slot, tick - 6), self.pose(slot, tick + 6)
        if not a or not b:
            return 0.0
        return math.hypot(b['x'] - a['x'], b['y'] - a['y']) / (12 / RATE)

    def side(self, slot):
        for row in self.data['frames'][0][1]:
            if row[0] == slot:
                return row[1]
        return None


ROUNDS = {n: Round(n) for n in {s['round'] for s in TIMELINE['sections'] if 'round' in s}}


def players_at(t):
    """State of all players for video time t: list of dicts with pose and death info."""
    number, seconds = demo_time(t)
    rnd = ROUNDS[number]
    tick = rnd.live + seconds * RATE
    result = []
    for slot in range(len(NAMES)):
        side = rnd.side(slot)
        if side is None:
            continue
        pose = rnd.pose(slot, tick)
        death = rnd.deaths.get(slot)
        state = {'slot': slot, 'side': side, 'round': number, 'tick': tick}
        if pose:
            pose['speed'] = rnd.speed(slot, tick)
            state.update(pose, alive=True)
        elif death and death[0] <= tick:
            last = rnd.pose(slot, death[0] - 1) or rnd.pose(slot, death[0] - 5)
            if not last:
                continue
            killer = rnd.pose(death[1], death[0]) if death[1] is not None else None
            state.update(last, alive=False, dead_for=(tick - death[0]) / RATE,
                         fall_from=(killer['x'], killer['y']) if killer else None)
        else:
            continue
        result.append(state)
    return result


def kill_shots(t, window=.12):
    """Shots visible at video time t: the killing shot of every kill and, for automatic rifles, the two
    shots of the burst before it. Each is a dict(attacker pose, victim pose, age, slot, ...)."""
    number, seconds = demo_time(t)
    rnd = ROUNDS[number]
    tick = rnd.live + seconds * RATE
    shots = []
    for index, (ktick, attacker, victim, *_) in enumerate(rnd.data['kills']):
        if attacker not in IDS or victim not in IDS:
            continue
        a = rnd.pose(IDS[attacker], ktick)
        if not a:
            continue
        burst = 1 if 'awp' in a['weapon'].lower() else 3
        for n in range(burst):
            stick = ktick - n * .1 * RATE
            age = (tick - stick) / RATE
            if not 0 <= age < window:
                continue
            a2 = rnd.pose(IDS[attacker], stick) or a
            v = rnd.pose(IDS[victim], min(stick, ktick - 1))
            if not v:
                continue
            seed = math.sin(index * 12.9898 + n * 78.233) * 43758.5453
            rand = seed - math.floor(seed)
            spread = Vector((0, 0, 0)) if n == 0 else Vector((rand - .5, .5 - rand, rand * .6 - .1)) * .5
            shots.append(dict(attacker=a2, victim=v, age=age, slot=IDS[attacker], spread=spread,
                              roll=rand * 6.28, size=1.5 if burst == 1 else .85 + .3 * rand))
    return shots


def game(x, y, z):
    return Vector((x * U, y * U, z * U))



# ----------------------------------------------------------------------------------------------------------
# Look / render defaults. A plain `python render.py --start A --end B` reproduces the approved look:
# EEVEE (software GL is fine), 1280x720, 6 TAA samples, AgX "Medium High Contrast".
# ----------------------------------------------------------------------------------------------------------
DEFAULT_ENGINE = 'BLENDER_EEVEE'
DEFAULT_WIDTH, DEFAULT_HEIGHT = 1280, 720
DEFAULT_SAMPLES = 6
EXPOSURE = 0.25           # scene.view_settings.exposure (AgX)
WORLD_STRENGTH = .09      # sky texture strength as a light source
SKY_VISIBLE_STRENGTH = .30  # sky texture strength as seen by the camera
SUN_STRENGTH = 12.0       # sun lamp, W/m2
HAZE_STRENGTH = 1.1       # emission of the distance haze
HAZE_DENSITY = .0042      # per metre
EEVEE_OVERRIDES = dict(shadow_resolution_scale=.5)


# ----------------------------------------------------------------------------------------------------------
# Scene
# ----------------------------------------------------------------------------------------------------------
HAZE = (.62, .72, .86)
SUN_ELEVATION = math.radians(44)
SUN_AZIMUTH = math.radians(250)   # direction the sun is seen in (from +X, counter-clockwise)
MAP_BVH = None


def image(name):
    path = next((p for p in sorted(OFFICIAL.glob(name))), None)
    if path is None:
        raise FileNotFoundError(name)
    key = path.name
    if key in bpy.data.images:
        return bpy.data.images[key]
    return bpy.data.images.load(str(path))


def texture_files(family):
    """(colour, orm, normal) file names of an official texture family; orm/normal may be None."""
    colour = orm = normal = None
    for path in sorted(OFFICIAL.glob(f'{family}_*.png')):
        rest = path.name[len(family):]
        if '_orm_' in rest:
            if rest.startswith('_color') and orm is None:
                orm = path.name
        elif rest.startswith('_color') and colour is None:
            colour = path.name
        elif rest.startswith('_normal') and normal is None:
            normal = path.name
    if colour is None:
        raise FileNotFoundError(family)
    return colour, orm, normal


class MaterialBuilder:
    """Node helpers for the world-space box-projected map materials."""

    def __init__(self, name):
        self.mat = bpy.data.materials.new(name)
        self.mat.use_nodes = True
        self.nodes, self.links = self.mat.node_tree.nodes, self.mat.node_tree.links
        self.nodes.clear()
        self.coords = self.nodes.new('ShaderNodeTexCoord')
        self.geometry = self.nodes.new('ShaderNodeNewGeometry')

    def node(self, kind, **props):
        node = self.nodes.new(kind)
        for key, value in props.items():
            setattr(node, key, value)
        return node

    def link(self, a, b):
        self.links.new(a, b)

    def mapping(self, scale):
        node = self.node('ShaderNodeMapping')
        node.inputs['Scale'].default_value = (1 / scale,) * 3
        self.link(self.coords.outputs['Object'], node.inputs['Vector'])
        return node.outputs['Vector']

    def tex(self, filename, vector, colour):
        node = self.node('ShaderNodeTexImage')
        node.image = image(filename)
        node.image.colorspace_settings.name = 'sRGB' if colour else 'Non-Color'
        node.projection = 'BOX'
        node.projection_blend = .2
        self.link(vector, node.inputs['Vector'])
        return node.outputs['Color']

    def family(self, family, scale):
        """Returns (colour socket, roughness socket or None, normal colour socket or None)."""
        colour, orm, normal = texture_files(family)
        vector = self.mapping(scale)
        c = self.tex(colour, vector, True)
        r = None
        if orm:
            sep = self.node('ShaderNodeSeparateColor')
            self.link(self.tex(orm, vector, False), sep.inputs['Color'])
            r = sep.outputs['Green']
        n = self.tex(normal, vector, False) if normal else None
        return c, r, n

    def mix(self, a, b, factor, blend='MIX'):
        node = self.node('ShaderNodeMix', data_type='RGBA', blend_type=blend)
        for socket, value in ((node.inputs['A'], a), (node.inputs['B'], b), (node.inputs['Factor'], factor)):
            if isinstance(value, (int, float)):
                socket.default_value = value
            elif isinstance(value, tuple):
                socket.default_value = value
            elif value is not None:
                self.link(value, socket)
        return node.outputs['Result']

    def noise(self, scale, detail=2.0, low=.4, high=.6):
        """Smooth 0..1 world-space mask."""
        node = self.node('ShaderNodeTexNoise')
        node.inputs['Scale'].default_value = scale
        node.inputs['Detail'].default_value = detail
        self.link(self.coords.outputs['Object'], node.inputs['Vector'])
        ramp = self.node('ShaderNodeMapRange')
        ramp.inputs['From Min'].default_value = low
        ramp.inputs['From Max'].default_value = high
        self.link(node.outputs['Fac'], ramp.inputs['Value'])
        return ramp.outputs['Result']

    def hsv(self, colour, saturation=1.0, value=1.0):
        node = self.node('ShaderNodeHueSaturation')
        node.inputs['Saturation'].default_value = saturation
        node.inputs['Value'].default_value = value
        self.link(colour, node.inputs['Color'])
        return node.outputs['Color']

    def finish(self, colour, rough, normal, rough_bias=0.0, specular=.3, normal_strength=.9):
        bsdf = self.node('ShaderNodeBsdfPrincipled')
        self.link(colour, bsdf.inputs['Base Color'])
        if rough is None:
            bsdf.inputs['Roughness'].default_value = .85
        else:
            add = self.node('ShaderNodeMath', operation='ADD', use_clamp=True)
            add.inputs[1].default_value = rough_bias
            self.link(rough, add.inputs[0])
            self.link(add.outputs['Value'], bsdf.inputs['Roughness'])
        if normal is not None:
            nmap = self.node('ShaderNodeNormalMap')
            nmap.inputs['Strength'].default_value = normal_strength
            self.link(normal, nmap.inputs['Color'])
            self.link(nmap.outputs['Normal'], bsdf.inputs['Normal'])
        bsdf.inputs['Specular IOR Level'].default_value = specular
        # Aerial perspective: fade to the haze colour with view distance (cheap, works in both engines).
        camera = self.node('ShaderNodeCameraData')
        density = self.node('ShaderNodeMath', operation='MULTIPLY')
        density.inputs[1].default_value = -HAZE_DENSITY
        self.link(camera.outputs['View Distance'], density.inputs[0])
        expo = self.node('ShaderNodeMath', operation='EXPONENT')
        self.link(density.outputs['Value'], expo.inputs[0])
        inverse = self.node('ShaderNodeMath', operation='SUBTRACT', use_clamp=True)
        inverse.inputs[0].default_value = 1.0
        self.link(expo.outputs['Value'], inverse.inputs[1])
        haze = self.node('ShaderNodeEmission')
        haze.inputs['Color'].default_value = (*HAZE, 1)
        haze.inputs['Strength'].default_value = HAZE_STRENGTH
        mix = self.node('ShaderNodeMixShader')
        self.link(inverse.outputs['Value'], mix.inputs['Fac'])
        self.link(bsdf.outputs['BSDF'], mix.inputs[1])
        self.link(haze.outputs['Emission'], mix.inputs[2])
        out = self.node('ShaderNodeOutputMaterial')
        self.link(mix.outputs['Shader'], out.inputs['Surface'])
        return self.mat


def map_materials():
    # 0 cobblestone floor
    b = MaterialBuilder('floor')
    c, r, n = b.family('inferno_stone_floor_08', 3.0)
    c2, _, _ = b.family('inferno_soil_04', 4.5)
    c = b.mix(c, c2, b.noise(.22, 3.0, .56, .72))          # dirt patches
    c = b.mix(c, (.80, .72, .62, 1), .55, 'MULTIPLY')       # grey-brown
    c = b.mix(c, (.55, .5, .45, 1), b.noise(1.3, 4.0, .45, .8), 'MULTIPLY')  # grime
    floor = b.finish(c, r, n, rough_bias=.08, specular=.25)

    # 1 plaster walls: warm beige / ochre / salmon varying slowly across the town, stone showing through.
    b = MaterialBuilder('plaster')
    c, r, n = b.family('inferno_plaster_house_02', 3.6)
    tone = b.node('ShaderNodeValToRGB')
    ramp = tone.color_ramp
    ramp.elements[0].position, ramp.elements[0].color = .30, (.86, .66, .40, 1)   # ochre
    ramp.elements[1].position, ramp.elements[1].color = .70, (.92, .80, .62, 1)   # cream
    e = ramp.elements.new(.50)
    e.color = (.90, .62, .46, 1)                                                   # salmon
    e = ramp.elements.new(.40)
    e.color = (.93, .78, .56, 1)                                                   # warm beige
    big = b.node('ShaderNodeTexNoise')
    big.inputs['Scale'].default_value = .055
    big.inputs['Detail'].default_value = 0.0
    b.link(b.coords.outputs['Object'], big.inputs['Vector'])
    b.link(big.outputs['Fac'], tone.inputs['Fac'])
    c = b.mix(c, tone.outputs['Color'], 1.0, 'MULTIPLY')
    c = b.hsv(c, 1.0, 1.25)
    c = b.mix(c, (.62, .56, .5, 1), b.noise(.9, 5.0, .48, .78), 'MULTIPLY')     # weathering streaks
    sc, sr, sn = b.family('inferno_stone_wall_09', 2.8)
    sc = b.mix(sc, (.82, .74, .64, 1), 1.0, 'MULTIPLY')
    patch = b.noise(.33, 4.0, .60, .66)
    c = b.mix(c, sc, patch)
    n = b.mix(n, sn, patch)
    plaster = b.finish(c, r, n, rough_bias=.1, specular=.2)

    # 2 terracotta roof tiles
    b = MaterialBuilder('roof')
    c, r, n = b.family('roofkit01_shingles_01', 2.4)
    c = b.mix(c, (.78, .52, .40, 1), .7, 'MULTIPLY')
    c = b.mix(c, (.6, .55, .5, 1), b.noise(.7, 4.0, .45, .8), 'MULTIPLY')
    roof = b.finish(c, r, n, rough_bias=.1, specular=.25)

    # 3 dark wood (undersides, beams)
    b = MaterialBuilder('wood')
    c, r, n = b.family('inferno_wood_floor_01', 2.0)
    c = b.mix(c, (.55, .42, .32, 1), 1.0, 'MULTIPLY')
    wood = b.finish(c, r, n, specular=.2)

    # 4 stone walls (low walls, wall tops, steps)
    b = MaterialBuilder('stone')
    c, r, n = b.family('inferno_stone_wall_09', 2.8)
    c = b.mix(c, (.78, .70, .60, 1), 1.0, 'MULTIPLY')
    c = b.mix(c, (.6, .55, .5, 1), b.noise(.8, 4.0, .45, .8), 'MULTIPLY')
    stone = b.finish(c, r, n, rough_bias=.05, specular=.2)

    # 5 crates / props: weathered wood
    b = MaterialBuilder('props')
    c, r, n = b.family('inferno_wood_floor_01', 1.1)
    c = b.mix(c, (.80, .62, .44, 1), 1.0, 'MULTIPLY')
    props = b.finish(c, r, n, specular=.25)
    return [floor, plaster, roof, wood, stone, props]


def build_map():
    global MAP_BVH
    raw = (REPO / 'assets' / 'de_inferno.mesh').read_bytes()
    count_v, count_t = np.frombuffer(raw, '<u4', 2, 8)
    vertices = np.frombuffer(raw, '<f4', count_v * 3, 16).reshape(-1, 3).astype(np.float64)
    triangles = np.frombuffer(raw, '<u4', count_t * 3, 16 + count_v * 12).reshape(-1, 3)
    # Keep the part of the map the cameras see (B site, banana, CT side, the roofs around them).
    centroid = vertices[triangles].mean(1)
    keep = (centroid[:, 0] > -1700) & (centroid[:, 0] < 2900) & (centroid[:, 1] > 300) & (centroid[:, 1] < 4300)
    triangles = triangles[keep]
    used, inverse = np.unique(triangles.reshape(-1), return_inverse=True)
    vertices = vertices[used] * U
    triangles = inverse.reshape(-1, 3)
    a, b, c = (vertices[triangles[:, i]] for i in range(3))
    cross = np.cross(b - a, c - a)
    area = np.linalg.norm(cross, axis=1) / 2
    normals = cross / (2 * area[:, None] + 1e-12)
    nz = normals[:, 2]
    cz = (a[:, 2] + b[:, 2] + c[:, 2]) / 3 / U
    zmin = np.minimum(np.minimum(a[:, 2], b[:, 2]), c[:, 2]) / U
    # 0 floor stone, 1 plaster walls, 2 roof tiles, 3 wood (undersides), 4 stone, 5 props
    material = np.full(len(triangles), 1, np.int32)
    flat = nz > .985
    slope = (nz > .2) & ~flat
    material[flat] = 0
    material[flat & (cz > 330)] = 4                # wall tops, flat roofs
    material[slope & (cz > 300)] = 2               # pitched roofs
    material[slope & (cz <= 300)] = 0              # ramps, stairs
    material[nz < -.3] = 3
    mesh = bpy.data.meshes.new('inferno')
    mesh.vertices.add(len(vertices))
    mesh.vertices.foreach_set('co', vertices.astype(np.float32).reshape(-1))
    mesh.loops.add(len(triangles) * 3)
    mesh.loops.foreach_set('vertex_index', triangles.astype(np.int32).reshape(-1))
    mesh.polygons.add(len(triangles))
    mesh.polygons.foreach_set('loop_start', np.arange(0, len(triangles) * 3, 3, dtype=np.int32))
    mesh.polygons.foreach_set('material_index', material)
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new('inferno', mesh)
    bpy.context.scene.collection.objects.link(obj)
    for mat in map_materials():
        mesh.materials.append(mat)
    for poly in mesh.polygons:
        poly.use_smooth = False
    from mathutils.bvhtree import BVHTree
    MAP_BVH = BVHTree.FromPolygons(vertices.tolist(), triangles.tolist())
    print(f'map: {len(vertices)} vertices, {len(triangles)} triangles', flush=True)
    return obj


def sun_vector():
    """Unit vector pointing from the scene toward the sun."""
    return Vector((math.cos(SUN_AZIMUTH) * math.cos(SUN_ELEVATION), math.sin(SUN_AZIMUTH) * math.cos(SUN_ELEVATION),
                   math.sin(SUN_ELEVATION)))


def build_world():
    scene = bpy.context.scene
    world = bpy.data.worlds.new('sky')
    scene.world = world
    world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new('ShaderNodeOutputWorld')
    bg = nodes.new('ShaderNodeBackground')
    sky = nodes.new('ShaderNodeTexSky')
    sky.sky_type = 'MULTIPLE_SCATTERING'
    sky.sun_disc = False
    sky.sun_elevation = SUN_ELEVATION
    # The sky texture measures its sun rotation clockwise from +Y.
    sky.sun_rotation = math.pi / 2 - SUN_AZIMUTH
    sky.altitude = 300.0
    sky.air_density = 1.0
    sky.aerosol_density = 1.6
    sky.ozone_density = 1.0
    # The camera sees a brighter sky than the one that lights the scene (keeps shadows deep, sky blue).
    path = nodes.new('ShaderNodeLightPath')
    strength = nodes.new('ShaderNodeMapRange')
    strength.inputs['To Min'].default_value = WORLD_STRENGTH
    strength.inputs['To Max'].default_value = SKY_VISIBLE_STRENGTH
    links.new(path.outputs['Is Camera Ray'], strength.inputs['Value'])
    links.new(strength.outputs['Result'], bg.inputs['Strength'])
    links.new(sky.outputs['Color'], bg.inputs['Color'])
    # Earth below the town so gaps in the collision mesh do not show the lower sky.
    bpy.ops.mesh.primitive_plane_add(size=3000, location=(15, 60, -7.6))
    ground = bpy.context.active_object
    ground.name = 'ground'
    ground.data.materials.append(simple_material('ground', (.20, .17, .12), 0, .9))
    links.new(bg.outputs['Background'], out.inputs['Surface'])
    sun_data = bpy.data.lights.new('sun', 'SUN')
    sun_data.energy = SUN_STRENGTH
    sun_data.color = (1.0, .87, .70)
    sun_data.angle = math.radians(2.2)
    for attr, value in (('use_shadow_jitter', True), ('shadow_jitter_overblur', 6.0), ('shadow_filter_radius', 1.5), ('shadow_maximum_resolution', .02)):
        if hasattr(sun_data, attr):
            setattr(sun_data, attr, value)
    sun = bpy.data.objects.new('sun', sun_data)
    sun.rotation_mode = 'QUATERNION'
    sun.rotation_quaternion = sun_vector().to_track_quat('Z', 'Y')
    scene.collection.objects.link(sun)



# ----------------------------------------------------------------------------------------------------------
# Weapons: low-poly silhouettes built from side profiles (gun space: +Y muzzle, +Z up, origin at the top of
# the pistol grip). Official weapon meshes are not part of the local export.
# ----------------------------------------------------------------------------------------------------------
def simple_material(name, colour, metallic=0.0, roughness=.5, grain=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value = (*colour, 1)
    bsdf.inputs['Metallic'].default_value = metallic
    bsdf.inputs['Roughness'].default_value = roughness
    if grain:
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        coords = nodes.new('ShaderNodeTexCoord')
        mapping = nodes.new('ShaderNodeMapping')
        mapping.inputs['Scale'].default_value = (60, 6, 60)
        links.new(coords.outputs['Object'], mapping.inputs['Vector'])
        noise = nodes.new('ShaderNodeTexNoise')
        noise.inputs['Scale'].default_value = 3.0
        noise.inputs['Detail'].default_value = 4.0
        links.new(mapping.outputs['Vector'], noise.inputs['Vector'])
        mix = nodes.new('ShaderNodeMix')
        mix.data_type = 'RGBA'
        mix.inputs['A'].default_value = (*colour, 1)
        mix.inputs['B'].default_value = (*grain, 1)
        links.new(noise.outputs['Fac'], mix.inputs['Factor'])
        links.new(mix.outputs['Result'], bsdf.inputs['Base Color'])
    return mat


class GunBuilder:
    def __init__(self):
        import bmesh
        self.bmesh = bmesh
        self.bm = bmesh.new()

    def profile(self, points, thickness, material, x=0.0, bevel=.004):
        """Extrude a side profile [(y, z), ...] to a slab `thickness` wide, centred on x."""
        bm, ops = self.bm, self.bmesh.ops
        verts = [bm.verts.new((x - thickness / 2, y, z)) for y, z in points]
        face = bm.faces.new(verts)
        result = ops.extrude_face_region(bm, geom=[face])
        new_verts = [g for g in result['geom'] if isinstance(g, self.bmesh.types.BMVert)]
        ops.translate(bm, vec=(thickness, 0, 0), verts=new_verts)
        faces = {face} | {f for v in new_verts for f in v.link_faces}
        edges = {e for f in faces for e in f.edges}
        if bevel:
            out = ops.bevel(bm, geom=list(edges), offset=min(bevel, thickness * .3), segments=1, affect='EDGES',
                            profile=.5, clamp_overlap=True)
            faces |= set(out['faces'])
            faces = {f for f in faces if f.is_valid}
            for v in {v for f in faces for v in f.verts}:
                faces |= set(v.link_faces)
        for f in faces:
            if f.is_valid:
                f.material_index = material

    def box(self, y0, y1, z0, z1, thickness, material, x=0.0, bevel=.003):
        self.profile([(y0, z0), (y1, z0), (y1, z1), (y0, z1)], thickness, material, x, bevel)

    def tube(self, y0, y1, z, radius, material, x=0.0, radius_end=None, segments=10):
        bm, ops = self.bm, self.bmesh.ops
        result = ops.create_cone(bm, cap_ends=True, segments=segments, radius1=radius,
                                 radius2=radius if radius_end is None else radius_end, depth=y1 - y0)
        verts = result['verts']
        ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(-math.pi / 2, 3, 'X'), verts=verts)
        ops.translate(bm, vec=(x, (y0 + y1) / 2, z), verts=verts)
        for f in {f for v in verts for f in v.link_faces}:
            f.material_index = material
            f.smooth = len(f.verts) == 4

    def mesh(self, name, materials, scale=1.0):
        bm = self.bm
        if scale != 1.0:
            self.bmesh.ops.scale(bm, vec=(scale,) * 3, verts=bm.verts)
        self.bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        for mat in materials:
            mesh.materials.append(mat)
        return mesh


def build_guns():
    """name -> dict(mesh, butt, fore, muzzle): gun-space reference points (metres)."""
    metal = simple_material('gun-metal', (.045, .045, .05), .85, .38)
    steel = simple_material('gun-steel', (.16, .15, .14), .9, .42)
    wood = simple_material('gun-wood', (.30, .12, .045), 0, .42, grain=(.12, .045, .02))
    polymer = simple_material('gun-polymer', (.022, .022, .024), 0, .55)
    green = simple_material('gun-green', (.10, .15, .075), 0, .5)
    glass = simple_material('gun-glass', (.02, .03, .05), .2, .08)
    guns = {}

    g = GunBuilder()   # AK-47 / Galil
    g.profile([(-.10, 0), (.165, 0), (.165, .068), (.13, .082), (-.085, .082), (-.10, .068)], .036, 0)
    g.profile([(-.10, .066), (-.10, .012), (-.315, -.068), (-.325, -.06), (-.325, .03), (-.315, .04)], .034, 2, bevel=.008)
    g.profile([(-.012, 0), (.03, 0), (.008, -.105), (-.042, -.10)], .028, 2, bevel=.007)
    g.profile([(.03, -.004), (.03, -.04), (.10, -.04), (.105, -.004), (.098, -.004), (.094, -.033), (.037, -.033),
               (.037, -.004)], .014, 0, bevel=0)
    g.profile([(.105, 0), (.158, 0), (.186, -.075), (.228, -.15), (.272, -.198), (.236, -.232), (.180, -.172),
               (.138, -.09)], .026, 1, bevel=.004)
    g.profile([(.165, .012), (.385, .020), (.385, .054), (.165, .058)], .044, 2, bevel=.008)
    g.profile([(.175, .064), (.365, .064), (.365, .092), (.175, .092)], .034, 2, bevel=.008)
    g.tube(.165, .60, .050, .0085, 0)
    g.tube(.365, .475, .082, .009, 0)
    g.box(.468, .492, .045, .095, .022, 0)
    g.tube(.585, .625, .050, .0115, 0)
    g.box(.548, .566, .05, .118, .010, 0)
    g.box(.54, .574, .112, .122, .022, 0, bevel=0)
    g.box(.135, .16, .082, .098, .018, 0)
    g.box(.02, .06, .03, .045, .05, 0)      # charging handle / selector
    guns['ak'] = dict(mesh=g.mesh('gun-ak', [metal, steel, wood]), butt=-.325, fore=.275, fore_z=.012,
                      muzzle=(0, .625, .050), shoulder_z=.0)

    g = GunBuilder()   # M4A4 / M4A1-S
    g.profile([(-.09, .028), (.175, .028), (.175, .084), (-.09, .084)], .038, 0)
    g.profile([(-.09, .03), (-.09, -.006), (.10, -.006), (.175, .002), (.175, .03)], .034, 0)
    g.box(-.085, .17, .084, .094, .022, 0)
    g.profile([(-.08, .094), (-.03, .094), (-.035, .122), (-.07, .122)], .026, 0)
    g.tube(-.30, -.09, .058, .014, 0)
    g.profile([(-.305, .082), (-.305, -.05), (-.275, -.055), (-.205, .03), (-.16, .034), (-.16, .082)], .036, 1, bevel=.007)
    g.profile([(-.012, -.006), (.03, -.006), (.002, -.105), (-.045, -.098)], .03, 1, bevel=.007)
    g.profile([(.03, -.008), (.03, -.042), (.085, -.042), (.09, -.008), (.083, -.008), (.08, -.035), (.037, -.035),
               (.037, -.008)], .014, 0, bevel=0)
    g.profile([(.092, -.006), (.148, -.006), (.168, -.172), (.112, -.182)], .024, 2, bevel=.004)
    g.tube(.175, .43, .056, .027, 1, segments=10)
    g.tube(.43, .62, .056, .008, 0)
    g.profile([(.435, .056), (.48, .056), (.462, .128), (.452, .128)], .012, 0, bevel=0)
    g.tube(.60, .65, .056, .011, 0)
    guns['m4'] = dict(mesh=g.mesh('gun-m4', [metal, polymer, steel]), butt=-.305, fore=.30, fore_z=.028,
                      muzzle=(0, .65, .056), shoulder_z=.0)

    g = GunBuilder()   # AWP
    g.profile([(-.46, .062), (-.46, -.075), (-.43, -.085), (-.22, -.03), (-.065, -.022), (-.05, -.105), (0, -.105),
               (.022, -.012), (.30, -.002), (.44, .018), (.44, .05), (.10, .058), (-.10, .058), (-.17, .088),
               (-.40, .088)], .046, 1, bevel=.008)
    g.profile([(-.11, .05), (.22, .05), (.22, .09), (-.11, .09)], .036, 0)
    g.tube(.22, .88, .07, .0115, 0, radius_end=.0095)
    g.tube(.88, .95, .07, .0165, 0)
    g.tube(-.07, .25, .142, .0165, 0)
    g.tube(.20, .31, .142, .019, 0, radius_end=.027)
    g.tube(-.14, -.06, .142, .022, 0, radius_end=.017)
    g.tube(.308, .312, .142, .024, 2)
    g.box(-.02, .01, .088, .13, .02, 0)
    g.box(.15, .18, .088, .13, .02, 0)
    g.box(.06, .135, -.06, -.008, .03, 0)
    g.tube(-.12, -.09, .07, .008, 0, x=.035)
    guns['awp'] = dict(mesh=g.mesh('gun-awp', [metal, green, glass], scale=.9), butt=-.46 * .9, fore=.27,
                       fore_z=-.006, muzzle=(0, .95 * .9, .063), shoulder_z=.0)
    return guns


def gun_kind(weapon):
    weapon = weapon.lower()
    if 'awp' in weapon or 'ssg' in weapon or 'scar' in weapon or 'g3sg' in weapon:
        return 'awp'
    if any(k in weapon for k in ('m4', 'famas', 'aug', 'mp', 'p90', 'ump')):
        return 'm4'
    if any(k in weapon for k in ('ak', 'galil', 'sg', 'mac', 'nova', 'xm', 'negev', 'm249', 'bizon')):
        return 'ak'
    return None


# ----------------------------------------------------------------------------------------------------------
# Players: official agents posed procedurally (own FK bookkeeping + analytic two-bone arm IK; the imported
# bones do not point at their children, so Blender's IK constraint cannot be used on them).
# ----------------------------------------------------------------------------------------------------------
TORSO_TWIST = math.radians(-34)      # shooting stance: left shoulder forward
AGENT_FORWARD = Vector((0, -1, 0))   # the agent faces -Y in armature space, its right is -X


def rotation_between(a, b):
    return a.normalized().rotation_difference(b.normalized())


def frame_quaternion(forward, normal):
    """Rotation whose Y axis is `forward` and Z axis is `normal` (orthogonalised)."""
    y = forward.normalized()
    z = (normal - y * normal.dot(y)).normalized()
    x = y.cross(z)
    return Matrix((x, y, z)).transposed().to_quaternion()


class Agent:
    """One player: a copy of the official T or CT agent with its own pose."""
    templates = {}
    guns = {}

    @classmethod
    def load_templates(cls):
        for side, folder in ((2, 'T'), (3, 'CT')):
            before = set(bpy.data.objects)
            bpy.ops.import_scene.gltf(filepath=str(OFFICIAL / 'agents' / folder / 'agent.gltf'))
            new = [o for o in bpy.data.objects if o not in before]
            armature = next(o for o in new if o.type == 'ARMATURE')
            meshes = []
            for obj in new:
                if obj.type == 'MESH' and 'thirdperson' in obj.name:
                    meshes.append(obj)
                elif obj is not armature:
                    bpy.data.objects.remove(obj, do_unlink=True)
            for obj in [armature, *meshes]:
                for collection in obj.users_collection:
                    collection.objects.unlink(obj)
            cls.templates[side] = (armature, meshes)
        cls.guns = build_guns()

    def __init__(self, slot, side):
        armature, meshes = self.templates[side]
        scene = bpy.context.scene
        self.root = bpy.data.objects.new(f'player-{slot}-{side}', None)
        self.root.rotation_mode = 'QUATERNION'
        scene.collection.objects.link(self.root)
        self.arm = armature.copy()
        self.arm.data = armature.data  # pose lives on the object; the rest pose can be shared
        self.arm.parent = self.root
        # The agent faces -Y; the game's yaw 0 is +X.
        self.arm.rotation_mode = 'XYZ'
        self.arm.location = (0, 0, 0)
        self.arm.rotation_euler = (0, 0, math.radians(90))
        self.arm_matrix = Matrix.Rotation(math.radians(90), 4, 'Z')
        scene.collection.objects.link(self.arm)
        for mesh in meshes:
            copy = mesh.copy()
            copy.parent = self.arm
            for mod in copy.modifiers:
                if mod.type == 'ARMATURE':
                    mod.object = self.arm
            scene.collection.objects.link(copy)
        self.gun = bpy.data.objects.new(f'gun-{slot}-{side}', self.guns['ak']['mesh'])
        self.gun.parent = self.arm
        self.gun.rotation_mode = 'QUATERNION'
        scene.collection.objects.link(self.gun)
        self.side = side
        self.pose_bones = self.arm.pose.bones
        self.rest = {b.name: b.matrix_local.copy() for b in self.arm.data.bones}
        self.rest_q = {name: m.to_quaternion() for name, m in self.rest.items()}
        self.head = {b.name: b.head_local.copy() for b in self.arm.data.bones}
        self.parents = {b.name: (b.parent.name if b.parent else None) for b in self.arm.data.bones}
        for bone in self.pose_bones:
            bone.rotation_mode = 'QUATERNION'
        self.touched = set()
        self.phase = slot * 1.7
        self.muzzle_world = None
        self.gun_matrix = Matrix()
        self.hands = {}
        for s in 'LR':
            wrist = self.head[f'hand_{s}']
            fingers = (self.head[f'finger_middle_0_{s}'] - wrist).normalized()
            thumbward = (self.head[f'finger_index_0_{s}'] - self.head[f'finger_pinky_0_{s}']).normalized()
            palm = thumbward.cross(fingers) if s == 'R' else fingers.cross(thumbward)
            self.hands[s] = dict(fingers=fingers, palm=palm.normalized(), frame=frame_quaternion(fingers, palm))
        # Reference pose of the chest for the weapon carry frame.
        self.reset()
        self.stance(0.0, 0.0, 0.0, 0.0)
        self.chest0 = self.delta('spine_3')
        self.pivot0 = self.chest0 @ Vector((0, .07, 1.50))
        self.shoulder0 = self.chest0 @ self.head['arm_upper_R']

    # -- forward kinematics ---------------------------------------------------------------------------
    def reset(self):
        for name in self.touched:
            bone = self.pose_bones[name]
            bone.rotation_quaternion = (1, 0, 0, 0)
            bone.location = (0, 0, 0)
        self.touched.clear()
        self.cache = {}

    def rotate(self, name, quaternion):
        """Apply an armature-space rotation (about the bone's head, on top of the current pose)."""
        bone = self.pose_bones[name]
        rest = self.rest_q[name]
        bone.rotation_quaternion = (rest.inverted() @ quaternion @ rest) @ bone.rotation_quaternion
        self.touched.add(name)
        self.cache = {}

    def bone_rotate(self, name, axis, angle):
        self.rotate(name, Quaternion(Vector(axis).normalized(), angle))

    def delta(self, name):
        """Armature-space transform taking the rest pose of bone `name` to its current pose."""
        if name is None:
            return Matrix()
        if name in self.cache:
            return self.cache[name]
        bone = self.pose_bones[name]
        rest = self.rest[name]
        local = rest @ bone.matrix_basis @ rest.inverted() if name in self.touched else Matrix()
        result = self.delta(self.parents[name]) @ local
        self.cache[name] = result
        return result

    # -- body -----------------------------------------------------------------------------------------
    def stance(self, crouch, speed, pitch, twist_scale=1.0):
        lateral = (1, 0, 0)
        up = (0, 0, 1)
        phase = self.phase
        swing = math.sin(phase) * .62 * speed
        knee_l = (max(0.0, math.cos(phase)) * .95 + .12) * speed
        knee_r = (max(0.0, -math.cos(phase)) * .95 + .12) * speed
        stand = 1 - crouch
        self.bone_rotate('leg_upper_L', lateral, -swing * (1 - .4 * crouch) - crouch * 1.15 - .1 * speed * stand)
        self.bone_rotate('leg_upper_R', lateral, swing * (1 - .4 * crouch) - crouch * 1.15 - .1 * speed * stand)
        self.bone_rotate('leg_lower_L', lateral, knee_l * (1 - .5 * crouch) + crouch * 2.1)
        self.bone_rotate('leg_lower_R', lateral, knee_r * (1 - .5 * crouch) + crouch * 2.1)
        self.bone_rotate('ankle_L', lateral, -crouch * .95 + swing * .25)
        self.bone_rotate('ankle_R', lateral, -crouch * .95 - swing * .25)
        # Feet slightly apart for a planted stance when standing still.
        still = (1 - speed) * stand
        self.bone_rotate('leg_upper_L', (0, 1, 0), -.07 * still)
        self.bone_rotate('leg_upper_R', (0, 1, 0), .07 * still)
        self.bone_rotate('leg_upper_L', lateral, -.16 * still)
        self.bone_rotate('leg_lower_L', lateral, .22 * still)
        self.bone_rotate('leg_upper_R', lateral, .10 * still)
        self.bone_rotate('leg_lower_R', lateral, .12 * still)
        drop = Vector((0, 0, -crouch * .44 - (1 - math.cos(2 * phase)) * .018 * speed - .03 * still - .03 * speed * stand))
        pelvis = self.pose_bones['pelvis']
        pelvis.location = self.rest['pelvis'].to_3x3().inverted() @ drop
        self.touched.add('pelvis')
        self.cache = {}
        # Hips counter-rotate with the legs; the torso leans into the run and is bladed toward the target.
        self.bone_rotate('pelvis', up, -math.sin(phase) * .10 * speed)
        lean = crouch * .30 + speed * .10 + .04
        twist = TORSO_TWIST * twist_scale
        self.bone_rotate('pelvis', lateral, lean * .35)
        for name, share in (('spine_1', .3), ('spine_2', .35), ('spine_3', .35)):
            self.bone_rotate(name, up, twist * share + math.sin(phase) * .05 * speed)
            self.bone_rotate(name, lateral, pitch * share * .9 + lean * .22)
        self.bone_rotate('neck_0', up, -twist * .5)
        self.bone_rotate('head_0', up, -twist * .5)
        self.bone_rotate('neck_0', lateral, pitch * .1 - lean * .5)

    def solve_arm(self, s, target, pole, fingers, palm, curl):
        """Two-bone IK in armature space: wrist of side `s` to `target`, elbow toward `pole`, hand oriented
        so the fingers point along `fingers` and the palm faces `palm`."""
        parent = self.delta(f'clavicle_{s}')
        inverse = parent.inverted()
        parent_q = parent.to_quaternion()
        shoulder, elbow, wrist = (self.head[f'{n}_{s}'] for n in ('arm_upper', 'arm_lower', 'hand'))
        goal = inverse @ target
        hint = parent_q.inverted() @ Vector(pole)
        a, b = (elbow - shoulder).length, (wrist - elbow).length
        reach = goal - shoulder
        d = min(max(reach.length, abs(a - b) + .02), (a + b) * .985)
        direction = reach.normalized()
        goal = shoulder + direction * d
        along = (a * a - b * b + d * d) / (2 * d)
        height = math.sqrt(max(0.0, a * a - along * along))
        side = hint - direction * hint.dot(direction)
        side = side.normalized() if side.length > 1e-5 else direction.orthogonal().normalized()
        new_elbow = shoulder + direction * along + side * height
        q1 = rotation_between(elbow - shoulder, new_elbow - shoulder)
        # Twist the upper arm so the elbow hinge plane contains the target.
        axis = (new_elbow - shoulder).normalized()
        w1 = shoulder + q1 @ (wrist - shoulder) - new_elbow
        w2 = goal - new_elbow
        p1 = w1 - axis * w1.dot(axis)
        p2 = w2 - axis * w2.dot(axis)
        if p1.length > 1e-4 and p2.length > 1e-4:
            angle = math.atan2(axis.dot(p1.cross(p2)), p1.dot(p2))
            q1 = Quaternion(axis, angle) @ q1
        q2 = rotation_between(shoulder + q1 @ (wrist - shoulder) - new_elbow, goal - new_elbow)
        self.rotate(f'arm_upper_{s}', q1)
        self.rotate(f'arm_lower_{s}', q1.inverted() @ q2 @ q1)
        # Hand orientation.
        total = parent_q @ q2 @ q1
        wanted = frame_quaternion(Vector(fingers), Vector(palm)) @ self.hands[s]['frame'].inverted()
        hand_q = total.inverted() @ wanted
        self.rotate(f'hand_{s}', hand_q)
        # Half of the wrist twist goes into the forearm twist bones so the sleeve does not candy-wrap.
        hand = self.hands[s]
        curl_axis = hand['fingers'].cross(hand['palm']).normalized()
        for finger, amount in (('index', .8), ('middle', 1.0), ('ring', 1.05), ('pinky', 1.1)):
            for joint, share in ((0, .9), (1, 1.0), (2, .6)):
                name = f'finger_{finger}_{joint}_{s}'
                if name in self.rest:
                    self.bone_rotate(name, curl_axis, curl * amount * share)
        for joint in (1, 2):
            name = f'finger_thumb_{joint}_{s}'
            if name in self.rest:
                self.bone_rotate(name, curl_axis, curl * .35)

    def pose(self, state, dt):
        self.reset()
        yaw = math.radians(state['yaw'])
        heading = Quaternion((0, 0, 1), yaw)
        self.root.location = game(state['x'], state['y'], state['z'])
        self.root.rotation_quaternion = heading
        kind = gun_kind(state.get('weapon', ''))
        self.gun.hide_render = kind is None
        self.muzzle_world = None
        if not state['alive']:
            self.pose_dead(state)
            return
        duck = min(1.0, max(0.0, state.get('duck', 0.0)))
        speed = min(1.0, state.get('speed', 0.0) / 240)
        speed = speed * speed * (3 - 2 * speed)
        self.phase += dt * (.9 + 1.5 * speed) * 2 * math.pi * (.8 if duck > .5 else 1.0) * (1 if speed > .03 else 0)
        pitch = math.radians(max(-70, min(70, state.get('pitch', 0.0))))
        self.stance(duck, speed, pitch, 1.0 if kind else .35)
        chest = self.delta('spine_3')
        pivot = chest @ Vector((0, .07, 1.50))
        sway = Matrix.Rotation(math.sin(self.phase) * .025 * speed, 4, 'Z')
        aim = Matrix.Translation(pivot) @ Matrix.Rotation(pitch, 4, 'X') @ sway @ Matrix.Translation(-self.pivot0)
        if kind:
            gun = self.guns[kind]
            self.gun.data = gun['mesh']
            # Butt in the right shoulder pocket, barrel along the view direction (-Y), sights near eye line.
            butt = self.shoulder0 + Vector((.05, .02, -.02))
            origin = butt + Vector((0, gun['butt'], -.055))
            bob = Vector((0, 0, math.sin(2 * self.phase) * .008 * speed))
            carry = Matrix.Translation(origin + bob) @ Matrix.Rotation(math.pi, 4, 'Z')
            lower = Matrix.Rotation(math.radians(7) * speed, 4, 'X')   # muzzle dips a little on the run
            matrix = aim @ Matrix.Translation(butt) @ lower @ Matrix.Translation(-butt) @ carry
            self.gun.matrix_basis = matrix
            self.gun_matrix = matrix
            q = matrix.to_quaternion()
            self.solve_arm('R', matrix @ Vector((.012, -.092, -.088)), aim.to_quaternion() @ Vector((-.75, .35, -.6)),
                           q @ Vector((-.12, .86, .50)), q @ Vector((-1, -.1, .1)), 1.05)
            fore = Vector((0, gun['fore'], gun['fore_z']))
            self.solve_arm('L', matrix @ (fore + Vector((-.068, -.02, -.035))), aim.to_quaternion() @ Vector((.55, .1, -.85)),
                           q @ Vector((.90, .25, .28)), q @ Vector((-.2, 0, 1)), .95)
            world = self.root.matrix_basis @ self.arm_matrix
            self.muzzle_world = world @ (matrix @ Vector(gun['muzzle']))
            self.muzzle_dir = (world.to_quaternion() @ (q @ Vector((0, 1, 0)))).normalized()
        else:
            # Knife / grenade / pistol: hands low in front of the body.
            q = aim.to_quaternion()
            self.solve_arm('R', aim @ Vector((-.17, -.30, 1.27)), q @ Vector((-.7, .5, -.5)),
                           q @ Vector((.25, -.8, .5)), q @ Vector((1, .2, 0)), .9)
            self.solve_arm('L', aim @ Vector((.15, -.24, 1.20)), q @ Vector((.7, .5, -.5)),
                           q @ Vector((-.3, -.8, .4)), q @ Vector((-1, .2, 0)), .7)

    def pose_dead(self, state):
        age = state['dead_for']
        fall = min(1.0, max(0.0, (age - .04) / .50))
        fall = fall * fall
        settle = min(1.0, age / .7)
        buckle = min(1.0, age / .22)
        lateral = (1, 0, 0)
        knees = buckle * (1 - .75 * fall)       # legs give way first, then stretch out on the ground
        self.bone_rotate('leg_upper_L', lateral, -knees * .9 - .25 * fall)
        self.bone_rotate('leg_upper_R', lateral, -knees * .6 + .1 * fall)
        self.bone_rotate('leg_lower_L', lateral, knees * 1.4 + .5 * fall)
        self.bone_rotate('leg_lower_R', lateral, knees * 1.0 + .15 * fall)
        self.bone_rotate('leg_upper_L', (0, 1, 0), -.25 * fall)
        self.bone_rotate('leg_upper_R', (0, 1, 0), .18 * fall)
        self.bone_rotate('spine_2', lateral, buckle * .3 * (1 - fall) - .12 * fall)
        self.bone_rotate('neck_0', lateral, buckle * .4 * (1 - fall) - .2 * fall)
        self.bone_rotate('head_0', (0, 0, 1), .5 * fall)
        # Arms go limp and end up spread on the ground.
        self.bone_rotate('arm_upper_L', (0, 1, 0), .55 * settle)
        self.bone_rotate('arm_upper_R', (0, 1, 0), -.35 * settle)
        self.bone_rotate('arm_lower_L', lateral, -.7 * settle)
        self.bone_rotate('arm_lower_R', lateral, -.3 * settle)
        pelvis = self.pose_bones['pelvis']
        pelvis.location = self.rest['pelvis'].to_3x3().inverted() @ Vector((0, 0, -knees * .30))
        self.touched.add('pelvis')
        # Fall away from the killer, pivoting at the feet.
        yaw = math.radians(state['yaw'])
        if state.get('fall_from'):
            dx, dy = state['x'] - state['fall_from'][0], state['y'] - state['fall_from'][1]
        else:
            dx, dy = -math.cos(yaw), -math.sin(yaw)
        length = math.hypot(dx, dy) or 1
        direction = Vector((dx / length, dy / length, 0))
        # Turn the body so it lands on its back or front, never balanced on a shoulder.
        forward = Vector((math.cos(yaw), math.sin(yaw), 0))
        back = -1.0 if forward.dot(direction) < 0 else 1.0
        land_yaw = math.atan2(direction.y * back, direction.x * back)
        dyaw = (land_yaw - yaw + math.pi) % (2 * math.pi) - math.pi
        heading = Quaternion((0, 0, 1), yaw + dyaw * min(1.0, age / .3))
        axis = Vector((0, 0, 1)).cross(direction)
        tilt = Quaternion(axis, (math.pi / 2 - .06) * fall)
        self.root.rotation_quaternion = tilt @ heading
        ground = game(state['x'], state['y'], state['z'])
        if MAP_BVH is not None:
            hit = MAP_BVH.ray_cast(ground + Vector((0, 0, .6)), Vector((0, 0, -1)), 2.0)
            if hit[0] is not None:
                ground.z = hit[0].z
        self.root.location = ground + Vector((0, 0, .13 * fall))
        self.gun.hide_render = True


# ----------------------------------------------------------------------------------------------------------
# Effects for kill shots: muzzle flash (emissive core + glow sprite + light) and an emissive tracer.
# ----------------------------------------------------------------------------------------------------------
class Shots:
    def __init__(self, count=6):
        self.items = []
        scene = bpy.context.scene

        def emissive(name, colour, strength, glow=False):
            mat = bpy.data.materials.new(name)
            mat.use_nodes = True
            nodes, links = mat.node_tree.nodes, mat.node_tree.links
            nodes.clear()
            emit = nodes.new('ShaderNodeEmission')
            emit.inputs['Color'].default_value = (*colour, 1)
            emit.inputs['Strength'].default_value = strength
            out = nodes.new('ShaderNodeOutputMaterial')
            if not glow:
                links.new(emit.outputs['Emission'], out.inputs['Surface'])
                return mat
            # Additive radial falloff: a cheap bloom that works without the compositor.
            coords = nodes.new('ShaderNodeTexCoord')
            gradient = nodes.new('ShaderNodeTexGradient')
            gradient.gradient_type = 'SPHERICAL'
            links.new(coords.outputs['Object'], gradient.inputs['Vector'])
            power = nodes.new('ShaderNodeMath')
            power.operation = 'POWER'
            power.inputs[1].default_value = 2.6
            links.new(gradient.outputs['Fac'], power.inputs[0])
            scale = nodes.new('ShaderNodeMath')
            scale.operation = 'MULTIPLY'
            scale.inputs[1].default_value = strength
            links.new(power.outputs['Value'], scale.inputs[0])
            links.new(scale.outputs['Value'], emit.inputs['Strength'])
            transparent = nodes.new('ShaderNodeBsdfTransparent')
            add = nodes.new('ShaderNodeAddShader')
            links.new(emit.outputs['Emission'], add.inputs[0])
            links.new(transparent.outputs['BSDF'], add.inputs[1])
            links.new(add.outputs['Shader'], out.inputs['Surface'])
            mat.surface_render_method = 'BLENDED'
            mat.use_transparent_shadow = True
            return mat

        tracer_mat = emissive('tracer', (1.0, .72, .35), 60)
        core_mat = emissive('flash-core', (1.0, .80, .45), 120)
        glow_mat = emissive('flash-glow', (1.0, .55, .22), 14, glow=True)
        import bmesh
        for i in range(count):
            bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=.010, depth=1.0)
            tracer = bpy.context.active_object
            tracer.name = f'tracer-{i}'
            tracer.data.materials.append(tracer_mat)
            # Star-shaped flash: a forward cone and four side petals (gun space, +Y forward).
            bm = bmesh.new()
            for axis, length, radius in (((0, 1, 0), .34, .05), ((1, 0, .25), .15, .028), ((-1, 0, .25), .15, .028),
                                         ((0, 0, 1), .15, .028), ((0, .2, -1), .11, .024)):
                result = bmesh.ops.create_cone(bm, cap_ends=False, segments=6, radius1=radius, radius2=0, depth=length)
                rotation = Vector((0, 0, 1)).rotation_difference(Vector(axis).normalized()).to_matrix()
                bmesh.ops.translate(bm, vec=(0, 0, length / 2 - .01), verts=result['verts'])
                bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=rotation, verts=result['verts'])
            mesh = bpy.data.meshes.new(f'flash-{i}')
            bm.to_mesh(mesh)
            bm.free()
            mesh.materials.append(core_mat)
            flash = bpy.data.objects.new(f'flash-{i}', mesh)
            scene.collection.objects.link(flash)
            bpy.ops.mesh.primitive_plane_add(size=2.0)
            glow = bpy.context.active_object
            glow.name = f'glow-{i}'
            glow.data.materials.append(glow_mat)
            glow.visible_shadow = False
            flash.visible_shadow = False
            tracer.visible_shadow = False
            light_data = bpy.data.lights.new(f'muzzle-{i}', 'POINT')
            light_data.color = (1.0, .66, .32)
            light_data.shadow_soft_size = .08
            light = bpy.data.objects.new(f'muzzle-{i}', light_data)
            scene.collection.objects.link(light)
            for obj in (tracer, flash, glow):
                obj.rotation_mode = 'QUATERNION'
                obj.hide_render = True
            self.items.append((tracer, flash, glow, light))

    def update(self, shots, agents, camera):
        for i, (tracer, flash, glow, light) in enumerate(self.items):
            if i >= len(shots):
                tracer.hide_render = flash.hide_render = glow.hide_render = True
                light.data.energy = 0
                light.hide_render = True
                continue
            shot = shots[i]
            a, v, age = shot['attacker'], shot['victim'], shot['age']
            yaw = math.radians(a['yaw'])
            eye = game(a['x'], a['y'], a['z'] + 64 - 18 * a['duck'])
            target = game(v['x'], v['y'], v['z'] + 50 - 14 * v['duck']) + shot['spread']
            agent = agents.get((shot['slot'], a['side']))
            if agent is not None and agent.muzzle_world is not None:
                muzzle = agent.muzzle_world.copy()
            else:
                forward = Vector((math.cos(yaw), math.sin(yaw), 0))
                right = Vector((math.sin(yaw), -math.cos(yaw), 0))
                muzzle = eye + forward * .8 + right * .12 + Vector((0, 0, -.18))
            direction = (target - muzzle).normalized()
            strength = max(0.0, 1 - age / .075)
            # The tracer flies toward the victim; draw the segment it covers in this frame.
            total = (target - muzzle).length
            head = min(total, age * 220 + 2.0)
            tail = max(0.0, min(head - .5, age * 220 - 4.0))
            start = muzzle + direction * tail
            end = muzzle + direction * head
            tracer.hide_render = age * 220 - 4.0 > total
            tracer.location = (start + end) / 2
            tracer.scale = (1, 1, max(.01, (end - start).length))
            tracer.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(direction)
            flash.hide_render = glow.hide_render = strength <= 0
            flash.location = muzzle
            flash.rotation_quaternion = Vector((0, 1, 0)).rotation_difference(direction) @ Quaternion((0, 1, 0), shot['roll'])
            flash.scale = Vector((1, 1, 1)) * (.55 + .6 * strength) * shot['size']
            glow.location = muzzle + direction * .08
            glow.rotation_quaternion = camera.rotation_quaternion
            glow.scale = Vector((1, 1, 1)) * (.35 + .5 * strength) * shot['size']
            light.hide_render = strength <= 0
            light.location = muzzle + direction * .15
            light.data.energy = 700 * strength * shot['size']


# ----------------------------------------------------------------------------------------------------------
# Camera direction.
# ----------------------------------------------------------------------------------------------------------
B_SITE = game(372, 2766, 150)
BANANA = game(600, 2050, 150)


def ease(x):
    x = min(1, max(0, x))
    return x * x * (3 - 2 * x)


def centroid(states, side=None, alive=True):
    points = [game(s['x'], s['y'], s['z']) for s in states if (side is None or s['side'] == side) and s['alive'] == alive]
    if not points:
        return None
    return sum(points, Vector()) / len(points)


def by_name(states, name):
    slot = NAMES.index(name)
    return next((s for s in states if s['slot'] == slot), None)


def free_distance(origin, target, margin=.35):
    """How far one can go from origin toward target before the map blocks the way (<= full distance)."""
    delta = target - origin
    full = delta.length
    if MAP_BVH is None or full < 1e-4:
        return full
    hit = MAP_BVH.ray_cast(origin, delta / full, full + margin)
    if hit[0] is None:
        return full
    return max(.0, hit[3] - margin)


def over_shoulder(state, back=1.9, up=.55, side=.45, ahead=6.0):
    """Follow camera around a player. Returns candidates [(position, look)] in order of preference (behind
    the preferred shoulder first, then the other shoulder, then swinging round to the open side) and the
    anchor (head) used for collision."""
    yaw = math.radians(state['yaw'])
    forward = Vector((math.cos(yaw), math.sin(yaw), 0))
    eye = game(state['x'], state['y'], state['z'] + 64 - 18 * state.get('duck', 0))
    pitch = math.radians(max(-35, min(35, state.get('pitch', 0))))
    front = eye + forward * ahead * math.cos(pitch) + Vector((0, 0, -ahead * math.sin(pitch) - .15))
    base = math.degrees(math.atan2(side, back))        # camera azimuth off the player's back (+ = right)
    distance = math.hypot(side, back)
    sign = 1 if side >= 0 else -1
    candidates = []
    for offset in (base, -base):
        angle = yaw + math.pi - math.radians(offset)
        direction = Vector((math.cos(angle), math.sin(angle), 0))
        candidates.append((eye + direction * distance + Vector((0, 0, up)), front))
    return candidates, eye + Vector((0, 0, .12)), dict(eye=eye, forward=forward, front=front)


def find_tripod(subject):
    """A free-standing camera position on the open side of a player whose back is against a wall: clear
    line to the head, away from walls, preferably behind/beside him and seeing what he aims at."""
    eye, forward, front = subject['eye'], subject['forward'], subject['front']
    best, best_score = None, -1e9
    for radius in (2.4, 3.2, 4.2, 5.5):
        for k in range(24):
            angle = k * math.tau / 24
            direction = Vector((math.cos(angle), math.sin(angle), 0))
            for lift in (.15, .6, 1.2):
                position = eye + direction * radius + Vector((0, 0, lift))
                if free_distance(eye, position, .3) < radius:
                    continue
                nearest = MAP_BVH.find_nearest(position, 1.2)
                clear = 1.2 if nearest[0] is None else nearest[3]
                if clear < .45:
                    continue
                sees_front = free_distance(position, front, 0) >= (front - position).length - .01
                score = (-direction.dot(forward) * .5 + (.6 if sees_front else 0) + min(1.0, clear) * .4
                         - abs(radius - 3.2) * .12 - lift * .1)
                if score > best_score:
                    best, best_score = position, score
    return best


def view_score(anchor, position, look):
    """0..1: how usable a camera position is (line to the subject free, not hugging or staring at a wall)."""
    full = (position - anchor).length
    ratio = free_distance(anchor, position) / full if full > 1e-4 else 1.0
    nearest = MAP_BVH.find_nearest(position, 1.0) if MAP_BVH is not None else (None,) * 4
    clear = 1.0 if nearest[0] is None else min(1.0, nearest[3] / .7)
    span = (look - position).length
    open_view = min(1.0, (free_distance(position, look, 0) + .01) / min(span, 5.0))
    return ratio * (.3 + .7 * clear) * (.35 + .65 * open_view)


def shot_for(t, states):
    """Camera for video time t: dict(candidates=[(position, look)], lens, anchor or None, key)."""
    def fixed(position, look, lens, key, focus=None):
        return dict(candidates=[(position, look)], lens=lens, anchor=None, key=key, focus=focus)

    def follow(name, lens, key, **kw):
        player = by_name(states, name)
        if player and player['alive']:
            candidates, anchor, subject = over_shoulder(player, **kw)
            return dict(candidates=candidates, lens=lens, anchor=anchor, key=key, focus=None, subject=subject)
        return None

    if t < 4.0:      # intro: drone over the rooftops toward B site
        u = ease(t / 4.0)
        start, end = game(1750, 1150, 1250), game(1250, 1850, 900)
        return fixed(start.lerp(end, u), B_SITE.lerp(BANANA, .3), 22, 'intro')
    if t < 9.0:      # attackers pushing up banana, from behind and above
        c = centroid(states, 2) or BANANA
        u = ease((t - 4.0) / 5.0)
        shot = fixed(c + Vector((-1.6 + 1.0 * u, -4.6, 2.5 - .5 * u)), c + Vector((.4, 5.0, .7)), 26, 'banana', focus=c + Vector((0, 0, 1.2)))
        shot['anchor'] = c + Vector((0, 0, 1.7))
        return shot
    if t < 13.0:     # the AWP holding B, over his shoulder
        shot = follow('KSCERATO', 30, 'awp', back=1.7, up=.32, side=-.5, ahead=8)
        if shot:
            return shot
    if t < 17.0:     # kyousuke trading, close follow
        shot = follow('kyousuke', 27, 'trade', back=2.2, up=.45, side=.6)
        if shot:
            return shot
    if t < 20.0:     # wide angle of the site and the plant, drifting sideways
        u = ease((t - 17.0) / 3.0)
        return fixed(game(736 - 70 * u, 2600 - 90 * u, 300 + 40 * u), B_SITE + Vector((.5, 0, .3)), 21, 'plant')
    if t < 26.0:     # defence: over kyousuke watching banana
        shot = follow('kyousuke', 29, 'hold', back=1.9, up=.38, side=.55, ahead=8)
        if shot:
            return shot
        return fixed(game(500, 3100, 400), BANANA, 26, 'hold-wide')
    if t < 31.0:     # the fight at the site from a low wide angle, tracking sideways
        u = ease((t - 26.0) / 5.0)
        return fixed(game(725 - 95 * u, 2566 + 45 * u, 250), game(640 - 90 * u, 2880, 185), 21, 'fight')
    if t < 36.0:     # NiKo finishing the round
        shot = follow('NiKo', 29, 'niko', back=2.1, up=.42, side=.55)
        if shot:
            return shot
    # Outro: rise above B site.
    u = ease((max(t, 36.0) - 36.0) / 6.0)
    return fixed(game(1000, 2200, 560 + 1000 * u), B_SITE + Vector((0, 0, -.5)), 25, 'outro')


class Director:
    def __init__(self):
        data = bpy.data.cameras.new('camera')
        data.lens = 28
        data.sensor_width = 36
        data.clip_start = .08
        data.clip_end = 600
        data.dof.use_dof = True
        data.dof.aperture_fstop = 3.2
        self.camera = bpy.data.objects.new('camera', data)
        self.camera.rotation_mode = 'QUATERNION'
        bpy.context.scene.collection.objects.link(self.camera)
        bpy.context.scene.camera = self.camera
        self.position = self.look = self.lens = self.key = None
        self.choice = 0
        self.tripod = None
        self.anchor = None
        self.focus = None

    @staticmethod
    def resolve(anchor, position):
        if anchor is None:
            return position, 1.0
        full = (position - anchor).length
        free = free_distance(anchor, position)
        if free >= full:
            return position, 1.0
        return anchor + (position - anchor) * (free / full), free / full

    def update(self, t, states, dt, cut):
        shot = shot_for(t, states)
        anchor = shot['anchor']
        fresh = self.position is None or cut or shot['key'] != self.key
        if fresh:
            self.tripod = None
            self.choice = 0
        subject = shot.get('subject')
        jump = fresh
        resolved = [self.resolve(anchor, position) for position, _ in shot['candidates']]
        if subject is None:
            position, look = resolved[0][0], shot['candidates'][0][1]
        else:
            # Follow over a shoulder while that view is clear; otherwise stand on the open side and pan.
            if self.tripod is None:
                scores = [view_score(anchor, position, look) for position, look in shot['candidates']]
                good = next((i for i, score in enumerate(scores) if score >= .75), None)
                if fresh and good is not None:
                    self.choice = good
                elif fresh or scores[self.choice] < .45:
                    self.tripod = find_tripod(subject)
                    jump = True
            elif (free_distance(anchor, self.tripod, .1) < (self.tripod - anchor).length - .01
                  or (self.tripod - anchor).length > 9.0):
                self.tripod = find_tripod(subject) or self.tripod
                jump = True
            if self.tripod is not None:
                position = self.tripod
                eye, front = subject['eye'], subject['front']
                # Pan toward what he aims at only when standing behind him; always keep him in frame.
                behind = max(0.0, (position - eye).normalized().dot(-subject['forward']))
                sees = free_distance(position, front, 0) >= (front - position).length - .01
                look = eye.lerp(front, .3 * behind if sees else 0.0) + subject['forward'] * .5 + Vector((0, 0, -.3))
            else:
                position, look = resolved[self.choice][0], shot['candidates'][self.choice][1]
        lens = shot['lens']
        if jump:
            self.position, self.look, self.lens = position.copy(), look.copy(), lens
        else:
            # Critically damped camera: smooth follow without lag on cuts.
            k = 1 - math.exp(-dt / .22)
            # Following a player: damp only the motion relative to him, so jumps and drops stay framed.
            carry = (anchor - self.anchor) if (subject is not None and self.tripod is None and self.anchor is not None) else Vector()
            self.position = (self.position + carry).lerp(position, k)
            self.look = (self.look + carry).lerp(look, 1 - math.exp(-dt / .15))
            self.lens += (lens - self.lens) * k
        self.anchor = anchor.copy() if anchor is not None else None
        self.key = shot['key']
        # The smoothed position may lag into a wall: clamp it against the map again.
        final, _ = self.resolve(anchor, self.position) if self.tripod is None else (self.position, 1.0)
        self.position = final
        cam = self.camera
        cam.location = final
        direction = self.look - final
        cam.rotation_quaternion = direction.to_track_quat('-Z', 'Y')
        cam.data.lens = self.lens
        focus = shot.get('focus') or self.look
        distance = max(1.0, (focus - final).dot(direction.normalized()))
        self.focus = distance if self.focus is None or jump else self.focus + (distance - self.focus) * (1 - math.exp(-dt / .3))
        cam.data.dof.focus_distance = self.focus


CUTS = [0.0, 4.0, 9.0, 13.0, 17.0, 20.0, 26.0, 31.0, 36.0]


# ----------------------------------------------------------------------------------------------------------
def configure(width, height, samples, engine='BLENDER_EEVEE'):
    scene = bpy.context.scene
    scene.render.engine = engine
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    if engine == 'CYCLES':
        scene.cycles.samples = samples
        scene.cycles.use_adaptive_sampling = False
        scene.cycles.max_bounces = 3
        scene.cycles.diffuse_bounces = 2
        scene.cycles.glossy_bounces = 1
        scene.cycles.caustics_reflective = scene.cycles.caustics_refractive = False
        scene.cycles.sample_clamp_indirect = 4
        scene.cycles.use_denoising = False
        scene.render.threads_mode = 'AUTO'
    eevee = scene.eevee
    eevee.taa_render_samples = samples
    settings = dict(
        use_shadows=True, shadow_ray_count=1, shadow_step_count=6, shadow_resolution_scale=1.0,
        use_raytracing=True, ray_tracing_method='SCREEN',
        use_fast_gi=True, fast_gi_method='GLOBAL_ILLUMINATION', fast_gi_resolution='2', fast_gi_ray_count=2,
        fast_gi_step_count=8, fast_gi_quality=.25, fast_gi_distance=6.0, fast_gi_thickness_near=.25,
        use_volumetric_shadows=False, use_bokeh_jittered=False, bokeh_max_size=40.0,
        use_overscan=True, overscan_size=4.0,
    )
    settings.update(EEVEE_OVERRIDES)
    for attr, value in settings.items():
        if hasattr(eevee, attr):
            try:
                setattr(eevee, attr, value)
            except Exception as error:  # an enum of another Blender version
                print('eevee setting skipped', attr, error, flush=True)
    options = eevee.ray_tracing_options
    for attr, value in (('resolution_scale', '2'), ('use_denoise', True), ('trace_max_roughness', .5)):
        try:
            setattr(options, attr, value)
        except Exception as error:
            print('raytracing setting skipped', attr, error, flush=True)
    view = scene.view_settings
    view.view_transform = 'AgX'
    try:
        view.look = 'AgX - Medium High Contrast'
    except TypeError:
        try:
            view.look = 'Medium High Contrast'
        except TypeError:
            print('no contrast look available', flush=True)
    view.exposure = EXPOSURE
    view.gamma = 1.0
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.compression = 30
    scene.render.film_transparent = False
    scene.render.use_compositing = False
    scene.render.use_sequencer = False



def build_scene():
    """Build everything; returns (agents, shots, director)."""
    build_map()
    build_world()
    Agent.load_templates()
    agents = {}
    for slot in range(len(NAMES)):
        for rnd in ROUNDS.values():
            side = rnd.side(slot)
            if side is not None and (slot, side) not in agents:
                agents[(slot, side)] = Agent(slot, side)
    return agents, Shots(), Director()


def pose_frame(frame, agents, shots, director, first=False, effects=True):
    """Pose players, camera and effects for one video frame."""
    dt = 1 / FPS
    t = frame / FPS
    states = players_at(t)
    present = set()
    for state in states:
        agent = agents[(state['slot'], state['side'])]
        agent.pose(state, dt)
        present.add((state['slot'], state['side']))
    for key, agent in agents.items():
        hidden = key not in present
        agent.root.hide_render = hidden
        for child in agent.root.children_recursive:
            child.hide_render = hidden or (child is agent.gun and agent.gun.hide_render)
    cut = any(abs(t - c) < dt / 2 for c in CUTS)
    director.update(t, states, dt, cut or first)
    if effects:
        shots.update(kill_shots(t), agents, director.camera)
    return states


def main():
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser()
    parser.add_argument('--start', type=int, default=0)
    parser.add_argument('--end', type=int, default=int(TIMELINE['duration'] * FPS), help='exclusive')
    parser.add_argument('--step', type=int, default=1)
    parser.add_argument('--width', type=int, default=DEFAULT_WIDTH)
    parser.add_argument('--height', type=int, default=DEFAULT_HEIGHT)
    parser.add_argument('--samples', type=int, default=DEFAULT_SAMPLES)
    parser.add_argument('--engine', default=DEFAULT_ENGINE, choices=['BLENDER_EEVEE', 'CYCLES'])
    parser.add_argument('--out', default=str(HERE / 'frames'))
    parser.add_argument('--frames', default='', help='comma-separated frame numbers instead of a range')
    parser.add_argument('--skip-existing', action='store_true', help='do not re-render frames whose PNG exists')
    args = parser.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    wanted = [f for f in range(args.start, args.end) if (f - args.start) % args.step == 0]
    if args.frames:
        wanted = sorted({int(f) for f in args.frames.split(',')})
    if args.skip_existing:
        wanted = [f for f in wanted if not (os.path.exists(os.path.join(args.out, f'{f:04d}.png'))
                                            and os.path.getsize(os.path.join(args.out, f'{f:04d}.png')) > 0)]
    if not wanted:
        print('nothing to render', flush=True)
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    started = time.time()
    configure(args.width, args.height, args.samples, args.engine)
    agents, shots, director = build_scene()
    print(f'scene ready in {time.time() - started:.1f}s; {len(wanted)} frames to render', flush=True)
    # Warm the camera smoothing and walk phases from the start of the shot of the first wanted frame.
    shot_start = max(c for c in CUTS if c <= wanted[0] / FPS + 1e-6)
    warm = int(round(shot_start * FPS))
    todo = set(wanted)
    scene = bpy.context.scene
    for frame in range(warm, wanted[-1] + 1):
        if frame not in todo and not any(f > frame and max(c for c in CUTS if c <= f / FPS + 1e-6) <= frame / FPS + 1e-6
                                         for f in wanted):
            continue   # no wanted frame left in this shot
        cut_frame = any(abs(frame / FPS - c) < .5 / FPS for c in CUTS)
        pose_frame(frame, agents, shots, director, first=frame == warm or cut_frame, effects=frame in todo)
        if frame not in todo:
            continue
        final = os.path.join(args.out, f'{frame:04d}.png')
        partial = os.path.join(args.out, f'.{frame:04d}.partial.png')
        scene.render.filepath = partial
        clock = time.time()
        bpy.ops.render.render(write_still=True)
        os.replace(partial, final)   # a frame file only ever appears complete
        print(f'frame {frame} t={frame / FPS:.2f}s rendered in {time.time() - clock:.1f}s', flush=True)
    print(f'done in {time.time() - started:.0f}s', flush=True)


if __name__ == '__main__':
    main()
