# -*- coding: utf-8 -*-
"""Blender 3.6 и новее. Scripting → Text → Open → Run Script. F12 — рендер."""
import math
import random
from array import array
from itertools import accumulate

import bmesh
import bpy
from mathutils import Vector

try:
    import _cycles
except ImportError:
    _cycles = None


ПЛОТНОСТЬ_ШЕРСТИ = 1.0  # 0.5 — вдвое меньше прядей
BODY_Y, BODY_Z, BODY_HEIGHT = 0.12, 1.29, 1.24
HEAD_X, HEAD_Y, HEAD_Z = 1.26, 0.98, 1.00
EYE_X, EYE_Z = 0.473, 0.094
rng = random.Random(19)

curves_type = getattr(bpy.types, "Curves", None)
native_fur = (
    curves_type is not None
    and hasattr(bpy.data, "hair_curves")
    and "add_curves" in curves_type.bl_rna.functions
)

scene = bpy.data.scenes.new("Панда в ханьфу · пушистая")


def collection(name):
    group = bpy.data.collections.new(name)
    scene.collection.children.link(group)
    return group


panda = collection("Панда")
costume = collection("Ханьфу")
fur_group = collection("Шерсть")
studio = collection("Свет и камера")


def rgba(hex_color):
    srgb = [int(hex_color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
                 for v in srgb) + (1.0,)


def material(name, color, roughness=0.58, sheen=0.0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = rgba(color)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = mat.diffuse_color
    shader.inputs["Roughness"].default_value = roughness
    sheen_input = shader.inputs.get("Sheen Weight") or shader.inputs.get("Sheen")
    if sheen_input is not None:
        sheen_input.default_value = sheen
    return mat


def fur_material(name, color):
    if not native_fur or not hasattr(scene, "cycles"):
        return material(name, color, 0.76, 0.14)
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = rgba(color)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    hair = nodes.new("ShaderNodeBsdfHairPrincipled")
    hair.parametrization = "COLOR"
    hair.inputs["Color"].default_value = mat.diffuse_color
    hair.inputs["Roughness"].default_value = 0.45
    hair.inputs["Radial Roughness"].default_value = 0.54
    mat.node_tree.links.new(hair.outputs[0], nodes.get("Material Output").inputs["Surface"])
    nodes.remove(nodes.get("Principled BSDF"))
    return mat


black = material("Тёмная шерсть · основа", "25242A", 0.86)
white = material("Светлая шерсть · основа", "EDE4D7", 0.84)
dark_hair = fur_material("Чёрные пряди", "26242C")
light_hair = fur_material("Кремовые пряди", "EFE7DA")
pad = material("Подушечки", "514447", 0.66)
toe = material("Подушечки пальцев", "625357", 0.64)
for pad_mat in (pad, toe):
    nodes, links = pad_mat.node_tree.nodes, pad_mat.node_tree.links
    grain = nodes.new("ShaderNodeTexNoise")
    grain.inputs["Scale"].default_value = 72
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.24
    bump.inputs["Distance"].default_value = 0.025
    links.new(grain.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], nodes.get("Principled BSDF").inputs["Normal"])
eye = material("Глаза", "201B1C", 0.17)
iris = material("Радужка", "635043", 0.24)
pupil = material("Зрачок и нос", "14141A", 0.24)
highlight = material("Блики на глазах", "FFFFFF", 0.30)
ivory = material("Ханьфу · молочная ткань", "F0E7DB", 0.62, 0.24)
lining = material("Подкладка рукавов", "BCA99A", 0.75)
red = material("Ханьфу · киноварь", "B82137", 0.45, 0.25)
ribbon_red = material("Кайма и пояс", "C02839", 0.46, 0.20)
green = material("Бамбук · стебель", "526941", 0.52)
leaf_green = material("Бамбук · листья", "748A49", 0.56)


def make_mesh(name, vertices, faces, mat, group=panda, parent=None, smooth=True):
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    group.objects.link(obj)
    obj.parent = parent
    data.materials.append(mat)
    for face in data.polygons:
        face.use_smooth = smooth
    return obj


def sphere(name, position, size, mat, parent=None, shape=None, segments=40, rings=24):
    # Создаём геометрию напрямую, независимо от выделения и режима редактора.
    geometry = bmesh.new()
    try:
        bmesh.ops.create_uvsphere(geometry, u_segments=segments, v_segments=rings, radius=1.0)
        for vertex in geometry.verts:
            unit = shape(vertex.co) if shape else vertex.co
            vertex.co = tuple(value * scale for value, scale in zip(unit, size))
        data = bpy.data.meshes.new(name)
        geometry.to_mesh(data)
    finally:
        geometry.free()
    data.update()
    data.materials.append(mat)
    for face in data.polygons:
        face.use_smooth = True
    obj = bpy.data.objects.new(name, data)
    panda.objects.link(obj)
    obj.parent, obj.location = parent, position
    return obj


def empty(name, position, rotation):
    obj = bpy.data.objects.new(name, None)
    panda.objects.link(obj)
    obj.location = position
    obj.rotation_euler = tuple(math.radians(angle) for angle in rotation)
    obj.empty_display_size = 0.18
    return obj


def line(name, points, radius, mat, group=panda, parent=None):
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.bevel_depth, data.bevel_resolution = radius, 3
    spline = data.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    for vertex, point in zip(spline.bezier_points, points):
        vertex.co = point
        vertex.handle_left_type = vertex.handle_right_type = "AUTO"
    obj = bpy.data.objects.new(name, data)
    group.objects.link(obj)
    obj.parent = parent
    data.materials.append(mat)
    return obj


def sample_path(points, steps):
    """Мягкая интерполяция заданного ряда точек."""
    points = [Vector(point) for point in points]
    samples = []
    for i, (start, end) in enumerate(zip(points, points[1:])):
        prev = points[max(i - 1, 0)]
        following = points[min(i + 2, len(points) - 1)]
        for j in range(steps):
            t = j / steps
            samples.append(0.5 * (2 * start + (end - prev) * t
                           + (2 * prev - 5 * start + 4 * end - following) * t**2
                           + (-prev + 3 * start - 3 * end + following) * t**3))
    return samples + [points[-1]]


def ring_mesh(name, rings, mat, group, caps):
    width = len(rings[0])
    vertices = [point for ring in rings for point in ring]
    faces = []
    for start in range(0, len(vertices) - width, width):
        for i in range(width):
            following = (i + 1) % width
            faces.append((start + i, start + following,
                          start + width + following, start + width + i))
    if caps:
        faces.extend([tuple(reversed(range(width))),
                      tuple(range(len(vertices) - width, len(vertices)))])
    return make_mesh(name, vertices, faces, mat, group)


def add_fur(surface, count, length, radius, fur_mat, comb=(0.0, 0.45, -1.0), mask=None):
    """Раскладываем короткие пряди по площади граней и приглаживаем их."""
    data = surface.data
    data.calc_loop_triangles()
    vertices = data.vertices
    triangles = list(data.loop_triangles)
    weights = list(accumulate(triangle.area for triangle in triangles))
    direction = Vector(comb).normalized()
    buffers = {}
    density = ПЛОТНОСТЬ_ШЕРСТИ * (1.0 if native_fur else 0.43)
    for triangle in rng.choices(triangles, cum_weights=weights, k=int(count * density)):
        u, v = rng.random(), rng.random()
        if u + v > 1:
            u, v = 1 - u, 1 - v
        a, b, c = (vertices[i] for i in triangle.vertices)
        point = a.co * (1 - u - v) + b.co * u + c.co * v
        shade, factor = mask(point) if mask else (fur_mat, 1.0)
        if factor == 0:
            continue
        normal = (a.normal * (1 - u - v) + b.normal * u + c.normal * v).normalized()
        swipe = direction + Vector(tuple(rng.uniform(-0.54, 0.54) for _ in range(3)))
        tangent = (swipe - normal * swipe.dot(normal)).normalized()
        size = length * factor * rng.uniform(0.6, 1.3)
        thickness = radius * rng.uniform(0.65, 1.3)
        coords, radii = buffers.setdefault(shade, (array("f"), array("f")))
        for lift, bend, taper in ((-0.032, 0.0, 1.0), (0.33, 0.12, 0.83),
                                  (0.55, 0.37, 0.51), (0.66, 0.66, 0.11)):
            coords.extend(point + size * (normal * lift + tangent * bend))
            radii.append(thickness * taper)

    for shade, (coords, radii) in buffers.items():
        name = f"Шерсть · {surface.name} · {shade.name}"
        if native_fur:
            hair = bpy.data.hair_curves.new(name)
            hair.add_curves([4] * (len(radii) // 4))
            hair.attributes["position"].data.foreach_set("vector", coords)
            hair.attributes.new("radius", "FLOAT", "POINT").data.foreach_set("value", radii)
        else:
            # В версиях без редактирования Hair Curves строим пряди обычными кривыми.
            hair = bpy.data.curves.new(name, "CURVE")
            hair.dimensions, hair.resolution_u = "3D", 1
            hair.bevel_depth, hair.bevel_resolution = 0.003, 0
            for start in range(0, len(radii), 4):
                spline = hair.splines.new("POLY")
                spline.points.add(3)
                for index, point in enumerate(spline.points, start):
                    point.co = (*coords[3 * index:3 * index + 3], 1.0)
                    point.radius = radii[index] / hair.bevel_depth
        hair.materials.append(shade)
        obj = bpy.data.objects.new(name, hair)
        fur_group.objects.link(obj)
        obj.parent = surface


def body_radii(z):
    t = (z - BODY_Z) / BODY_HEIGHT
    base = math.sqrt(max(0.0, 1.0 - t * t))
    return base * (1.49 - 0.25 * t), base * (1.04 - 0.12 * t)


def body_ring(z, rx, ry, pleat=0.0):
    return [((rx + pleat * math.cos(8 * a)) * math.cos(a),
             BODY_Y + (ry + pleat * math.cos(8 * a)) * math.sin(a), z)
            for a in (2 * math.pi * i / 56 for i in range(56))]


def fitted_shell(name, low, high, clearance, mat, group=costume):
    rings = []
    for i in range(33):
        z = low + (high - low) * i / 32
        rx, ry = body_radii(z)
        rings.append(body_ring(z, rx + clearance, ry + clearance))
    return ring_mesh(name, rings, mat, group, caps=True)


def build_head():
    head = empty("Наклон головы", (-0.075, -0.02, 3.14), (3, -13, -4))
    face = sphere("Круглая голова", (0, 0, 0), (HEAD_X, HEAD_Y, HEAD_Z), white,
                  head, shape=lambda v: Vector((v.x * (1 - 0.13 * v.z), v.y, v.z)),
                  segments=96, rings=64)

    def eye_patch(x, y, z):
        dz = z + 0.045
        return math.hypot((abs(x) - (0.49 - 0.27 * dz)) / 0.304, dz / 0.347) if y < -0.42 else 2

    def head_fur(p):
        patch = eye_patch(*p)
        shade = dark_hair if patch < rng.uniform(0.96, 1.03) else light_hair
        eye_distance = math.hypot((abs(p.x) - EYE_X) / 0.165, (p.z - EYE_Z) / 0.160)
        if p.y < -0.63 and eye_distance < 1:
            return shade, 0.0
        return shade, 0.69 if p.y < -0.62 else 1.0

    # Окраска пятен прямо на голове, так что пятна повторяют выпуклость морды.
    face_mat = material("Окрас морды", "EDE4D7", 0.84)
    colors = face.data.color_attributes.new(name="Окрас", type="FLOAT_COLOR", domain="POINT")
    for vertex, slot in zip(face.data.vertices, colors.data):
        weight = min(1.0, max(0.0, (1.08 - eye_patch(*vertex.co)) / 0.15))
        slot.color = tuple(w + (b - w) * weight for w, b in zip(white.diffuse_color, black.diffuse_color))
    nodes = face_mat.node_tree.nodes
    vertex_color = nodes.new("ShaderNodeVertexColor")
    vertex_color.layer_name = colors.name
    face_mat.node_tree.links.new(vertex_color.outputs["Color"], nodes.get("Principled BSDF").inputs["Base Color"])
    face.data.materials[0] = face_mat
    add_fur(face, 49200, 0.088, 0.0026, light_hair, mask=head_fur)

    for sign, label in ((-1, "левое"), (1, "правое")):
        ear = sphere(f"Ухо · {label}", (sign * 0.945, 0.04, 0.72), (0.365, 0.285, 0.367), black, head)
        add_fur(ear, 5400, 0.082, 0.0027, dark_hair, comb=(sign * 0.6, 0.18, 0.75))
        x = sign * EYE_X
        y = -HEAD_Y * math.sqrt(1 - (x / (HEAD_X * (1 - 0.13 * EYE_Z)))**2 - EYE_Z**2)
        sphere(f"Глаз · {label}", (x, y + 0.016, EYE_Z), (0.162, 0.100, 0.154), eye, head)
        sphere(f"Радужка · {label}", (x - 0.016, y - 0.069, EYE_Z + 0.008), (0.108, 0.041, 0.109), iris, head)
        sphere(f"Зрачок · {label}", (x - 0.017, y - 0.103, EYE_Z + 0.012), (0.070, 0.024, 0.075), pupil, head)
        sphere(f"Блик · {label}", (x - 0.048, y - 0.121, EYE_Z + 0.055), (0.025, 0.012, 0.024), highlight, head, segments=24)
        sphere(f"Малый блик · {label}", (x + 0.013, y - 0.122, EYE_Z - 0.011), (0.010, 0.006, 0.010), highlight, head, segments=20)

    muzzle = sphere("Округлая мордочка", (0, -0.844, -0.370), (0.515, 0.298, 0.307), white, head)
    add_fur(muzzle, 5100, 0.039, 0.0021, light_hair,
            mask=lambda p: (light_hair, 0.40 if abs(p.x) < 0.28 and p.y < -0.22 else 1.0))
    sphere("Нос", (0, -1.117, -0.282), (0.173, 0.102, 0.099), pupil, head,
           shape=lambda v: Vector((v.x * (0.84 + 0.42 * v.z), v.y, v.z)))
    line("Желобок под носом", [(0, -1.170, -0.351), (0, -1.151, -0.435)], 0.010, eye, parent=head)
    for sign, label in ((-1, "слева"), (1, "справа")):
        line(f"Угол рта · {label}", [(0, -1.151, -0.435), (sign * 0.118, -1.136, -0.467),
                                     (sign * 0.229, -1.108, -0.429)], 0.011, eye, parent=head)


def sweep_arm(name, profile, side, mat, group, caps, fingers=False):
    points = [Vector((side * x, y, z)) for x, y, z, _, _ in profile]
    rings = []
    for i, (point, (_, _, _, width, height)) in enumerate(zip(points, profile)):
        forward = (points[min(i + 1, len(points) - 1)] - points[max(i - 1, 0)]).normalized()
        across = forward.cross(Vector((0, 0, 1))).normalized()
        upright = forward.cross(across)
        t = i / (len(points) - 1)
        digits = 0.039 * math.sin(math.pi * (t - 0.65) / 0.35) if fingers and t > 0.65 else 0
        ring = []
        for a in (2 * math.pi * j / 36 for j in range(36)):
            # У кончиков лапы задаём лёгкий рельеф пальцев.
            horizontal, vertical = math.cos(a), math.sin(a)
            relief = digits * math.cos(3 * math.pi * horizontal) * min(0, vertical)
            ring.append(point + width * horizontal * across + (height * vertical + relief) * upright)
        rings.append(ring)
    return ring_mesh(name, rings, mat, group, caps)


def build_arms():
    arm_points = [(1.02, 0.02, 2.08), (1.32, -0.22, 1.88), (1.49, -0.51, 1.70),
                  (1.39, -0.79, 1.53), (1.19, -1.01, 1.42), (1.01, -1.16, 1.31),
                  (0.79, -1.275, 1.235), (0.575, -1.324, 1.201), (0.494, -1.316, 1.196)]
    arm_size = [(0.23, 0.22), (0.33, 0.30), (0.35, 0.29), (0.32, 0.26),
                (0.28, 0.23), (0.32, 0.25), (0.30, 0.215), (0.172, 0.135), (0.011, 0.012)]
    sleeve_points = [(0.82, 0.02, 2.23), (1.12, -0.12, 2.05), (1.41, -0.36, 1.81),
                     (1.45, -0.57, 1.64), (1.37, -0.77, 1.50), (1.23, -0.95, 1.40),
                     (1.177, -1.012, 1.371), (1.134, -1.059, 1.350)]
    sleeve_size = [(0.35, 0.32), (0.43, 0.40), (0.44, 0.45), (0.43, 0.47),
                   (0.43, 0.48), (0.423, 0.47), (0.422, 0.47), (0.42, 0.466)]

    def profile(points, sizes):
        return [(*p, *s) for p, s in zip(sample_path(points, 3), sample_path(sizes, 3))]

    for side, label in ((-1, "левая"), (1, "правая")):
        reach = [(x, y, z - side * 0.015 * max(0, i - 4))
                 for i, (x, y, z) in enumerate(arm_points)]
        arm = sweep_arm(f"Передняя лапа · {label}", profile(reach, arm_size),
                        side, black, panda, True, fingers=True)
        add_fur(arm, 14600, 0.079, 0.0027, dark_hair, comb=(-side, -0.5, -0.35),
                mask=lambda p: (dark_hair, 0.77 if abs(p.x) < 0.80 else 1.0)
                if p.y < -0.93 else (dark_hair, 0.0))
        sleeve = sweep_arm(f"Широкий рукав · {label}", profile(sleeve_points, sleeve_size), side, ivory, costume, False)
        sleeve.data.materials.append(ribbon_red)
        sleeve.data.materials.append(lining)
        for face in sleeve.data.polygons[-108:]:
            face.material_index = 1
        solid = sleeve.modifiers.new("Толщина ткани и подкладка", "SOLIDIFY")
        solid.thickness, solid.material_offset, solid.material_offset_rim = 0.028, 2, 1


def foot_front(x, z):
    return -0.65 * math.sqrt(max(0.012, 1 - (x / (0.54 * (1 + 0.16 * z / 0.49)))**2 - (z / 0.49)**2))


def sole_pad(name, parent, x, z, width, height, mat, heel):
    # Подушечка повторяет кривизну ступни и мягко сходит к краям.
    vertices = [(x, foot_front(x, z) - 0.054, z)]
    for t, relief in ((0.43, 0.055), (0.76, 0.041), (0.93, 0.021), (1.00, -0.007)):
        for j in range(24):
            angle = 2 * math.pi * j / 24
            taper = 1 + 0.21 * math.sin(angle) + 0.063 * math.cos(3 * angle) if heel else 1
            px = x + t * width * taper * math.cos(angle)
            pz = z + t * height * (math.sin(angle) + (0.052 * math.cos(4 * angle) if heel else 0))
            vertices.append((px, foot_front(px, pz) - relief, pz))
    faces = [(0, 1 + j, 1 + (j + 1) % 24) for j in range(24)]
    for start in (1, 25, 49):
        for j in range(24):
            k = (j + 1) % 24
            faces.append((start + j, start + j + 24, start + k + 24, start + k))
    return make_mesh(name, vertices, faces, mat, parent=parent)


def build_legs():
    for side, label in ((-1, "левая"), (1, "правая")):
        thigh = sphere(f"Бедро · {label}", (side * 1.23, 0.04, 0.61), (0.665, 0.67, 0.59), black)
        thigh.rotation_euler.y = side * math.radians(12)
        add_fur(thigh, 9700, 0.083, 0.0029, dark_hair)
        joint = empty(f"Поворот ступни · {label}", (side * 1.305, -0.803, 0.526), (-11, -side * 9, side * 13))
        foot = sphere(f"Ступня · {label}", (0, 0, 0), (0.54, 0.65, 0.49), black, joint,
                      shape=lambda v: Vector((v.x * (1 + 0.16 * v.z), v.y, v.z)),
                      segments=64, rings=40)

        toes = [(-0.35, 0.151, 0.065, 0.082), (-0.211, 0.286, 0.073, 0.092),
                (-0.048, 0.338, 0.075, 0.093), (0.114, 0.326, 0.078, 0.093),
                (0.278, 0.249, 0.082, 0.093)]
        pads = [(0.0, -0.101, 0.319, 0.223)] + toes
        pads = [(side * x, z, w, h) for x, z, w, h in pads]

        def foot_fur(p):
            if p.y < -0.1 and any(((p.x - x) / w)**2 + ((p.z - z) / h)**2 < 0.96
                                  for x, z, w, h in pads):
                return dark_hair, 0.0
            return dark_hair, 0.70 if p.y < -0.39 else 1.0

        add_fur(foot, 10700, 0.079, 0.0027, dark_hair, comb=(side * 0.18, -0.10, -1.0), mask=foot_fur)
        for i, (x, z, width, height) in enumerate(pads):
            name = "Основная подушечка" if i == 0 else f"Подушечка пальца {i}"
            sole_pad(f"{name} · {label}", joint, x, z, width, height, pad if i == 0 else toe, i == 0)


def front_of_coat(x, z, extra):
    rx, ry = body_radii(z)
    side = x / (rx + extra)
    return BODY_Y - (ry + extra) * math.sqrt(max(0.025, 1 - side * side))


def collar(name, coordinates, width, layer):
    path = sample_path(coordinates, 5)
    vertices = []
    for i, point in enumerate(path):
        direction = path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]
        across = Vector((-direction.y, direction.x)).normalized() * (width / 2)
        for shift in (-1, -0.82, 0.87, 1):
            x, z = point + shift * across
            vertices.append((x, front_of_coat(x, z, layer), z))
    faces = [(4 * row + k, 4 * row + k + 1, 4 * row + k + 5, 4 * row + k + 4)
             for row in range(len(path) - 1) for k in range(3)]
    obj = make_mesh(name, vertices, faces, ivory, costume)
    obj.data.materials.append(ribbon_red)
    for face in obj.data.polygons:
        face.material_index = 0 if face.index % 3 == 1 else 1
    obj.modifiers.new("Толщина воротника", "SOLIDIFY").thickness = 0.016


def tie(name, points, widths):
    path = sample_path(points, 5)
    sizes = sample_path([(width, 0) for width in widths], 5)
    vertices = []
    for i, (point, size) in enumerate(zip(path, sizes)):
        direction = path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]
        across = Vector((-direction.z, 0, direction.x)).normalized() * size.x / 2
        vertices.extend([point - across, point + Vector((0, -0.023, 0)), point + across])
    faces = [(3 * row + k, 3 * row + k + 1, 3 * row + k + 4, 3 * row + k + 3)
             for row in range(len(path) - 1) for k in range(2)]
    obj = make_mesh(name, vertices, faces, ribbon_red, costume)
    obj.modifiers.new("Толщина ленты", "SOLIDIFY").thickness = 0.022


def build_hanfu():
    body = fitted_shell("Округлый корпус", BODY_Z - BODY_HEIGHT + 0.001,
                        BODY_Z + BODY_HEIGHT - 0.001, 0.0, white, panda)
    add_fur(body, 9300, 0.042, 0.0026, light_hair)
    fitted_shell("Верх ханьфу по фигуре", 1.50, 2.483, 0.082, ivory)

    # Юбка садится по бёдрам и мягко расходится у пола.
    top_x, top_y = body_radii(1.64)
    skirt = [(0.070, 1.34, 1.072), (0.14, 1.54, 1.17), (0.38, 1.62, 1.19),
             (0.71, 1.65, 1.179), (1.07, 1.607, 1.17), (1.40, 1.548, 1.14),
             (1.64, top_x + 0.091, top_y + 0.091)]
    rings = [body_ring(z, rx, ry, 0.034 * (1.64 - z)) for z, rx, ry in sample_path(skirt, 4)]
    ring_mesh("Красная юбка · мягкие складки", rings, red, costume, caps=True)

    collar("Нижняя пола воротника", [(-0.44, 2.395), (-0.37, 2.271), (-0.20, 2.106),
                                     (0.099, 1.955)], 0.233, 0.099)
    collar("Верхняя пола воротника", [(0.451, 2.402), (0.368, 2.264), (0.194, 2.079),
                                      (-0.073, 1.902), (-0.373, 1.708), (-0.465, 1.653)], 0.265, 0.123)
    fitted_shell("Красный пояс", 1.535, 1.738, 0.133, red)
    fitted_shell("Кромка пояса", 1.698, 1.732, 0.143, ribbon_red)
    # Две петли и два свободных конца пояса.
    tie("Левая петля банта", [(0.01, -1.108, 1.585), (-0.27, -1.099, 1.673),
                             (-0.37, -1.050, 1.617), (-0.247, -1.103, 1.518),
                             (-0.027, -1.16, 1.572)], [0.07, 0.17, 0.19, 0.15, 0.07])
    tie("Правая петля банта", [(0.038, -1.128, 1.596), (0.262, -1.101, 1.687),
                              (0.381, -1.058, 1.618), (0.257, -1.125, 1.529),
                              (0.046, -1.157, 1.586)], [0.07, 0.16, 0.20, 0.14, 0.07])
    knot = sphere("Узел банта", (0.023, -1.145, 1.593), (0.102, 0.075, 0.081), ribbon_red)
    costume.objects.link(knot)
    panda.objects.unlink(knot)
    tie("Левая лента пояса", [(-0.014, -1.15, 1.593), (-0.183, -1.171, 1.345),
                             (-0.19, -1.188, 1.133), (-0.32, -1.182, 0.879)], [0.074, 0.139, 0.161, 0.155])
    tie("Правая лента пояса", [(0.06, -1.174, 1.589), (0.15, -1.195, 1.337),
                              (0.19, -1.203, 1.10), (0.286, -1.186, 0.748)], [0.077, 0.14, 0.163, 0.159])


def build_bamboo():
    stem = [(0.11, -1.38, 0.27), (0.69, -1.452, 1.18), (0.96, -1.419, 1.60), (1.29, -1.363, 2.24)]
    line("Бамбук · стебель", stem, 0.023, green)
    for i, (start, tip) in enumerate((
        ((0.82, -1.434, 1.40), (1.24, -1.49, 1.47)),
        ((0.96, -1.419, 1.60), (0.75, -1.46, 1.91)),
        ((1.05, -1.405, 1.77), (1.54, -1.43, 1.86)),
        ((1.159, -1.386, 1.994), (1.052, -1.40, 2.32)),
        ((1.246, -1.372, 2.159), (1.61, -1.405, 2.34)),
    ), 1):
        a, b = Vector(start), Vector(tip)
        side = (b - a).cross(Vector((0, -1, 0))).normalized() * 0.044
        center = a.lerp(b, 0.47) + Vector((0, -0.021, 0))
        make_mesh(f"Бамбук · лист {i}", [a, a.lerp(b, 0.40) + side, b, a.lerp(b, 0.38) - side, center],
                  [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)], leaf_green)


def aim(obj, point):
    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()


def build_studio():
    floor = material("Фон · тёпло-серый", "D6CFC4", 0.81)
    make_mesh("Пол", [(-80, -80, 0), (80, -80, 0), (80, 80, 0), (-80, 80, 0)],
              [(0, 1, 2, 3)], floor, studio)
    for name, position, power, size in (
        ("Основной свет", (-4.2, -4.7, 7.1), 720, 4.7),
        ("Заполняющий свет", (4.4, -3.4, 5.2), 435, 4.0),
        ("Свет на контур шерсти", (1.6, 3.14, 6.1), 580, 3.2),
    ):
        data = bpy.data.lights.new(name, "AREA")
        data.energy, data.size = power, size
        obj = bpy.data.objects.new(name, data)
        studio.objects.link(obj)
        obj.location = position
        aim(obj, (0, 0, 2.05))
    camera = bpy.data.objects.new("Камера", bpy.data.cameras.new("Камера"))
    studio.objects.link(camera)
    camera.location = (0.83, -11.2, 4.21)
    aim(camera, (0.015, -0.08, 2.19))
    camera.data.type, camera.data.ortho_scale = "ORTHO", 4.99
    scene.camera = camera
    scene.world = bpy.data.worlds.new("Мягкое окружение")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.28, 0.28, 0.28, 1.0)
    scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.55
    if hasattr(scene, "cycles"):
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 64
        scene.cycles.use_denoising = bool(getattr(_cycles, "with_openimagedenoise", False))
    scene.render.resolution_x = scene.render.resolution_y = 1000
    scene.render.resolution_percentage = 100


build_hanfu()
build_legs()
build_arms()
build_head()
build_bamboo()
build_studio()

if bpy.context.window is not None:
    bpy.context.window.scene = scene
if bpy.context.screen is not None:
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            viewport = area.spaces.active
            if viewport.region_3d is not None:
                viewport.region_3d.view_perspective = "CAMERA"
                viewport.shading.color_type = "MATERIAL"
