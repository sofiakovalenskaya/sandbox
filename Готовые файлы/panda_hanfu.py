# -*- coding: utf-8 -*-
"""Blender 4.x. Scripting → Open → Run Script. F12 открывает рендер."""
import math

import bpy
from mathutils import Vector


# Создаём отдельную сцену, чтобы сохранить всё в уже открытом проекте.
scene = bpy.data.scenes.new("Панда в ханьфу")


def collection(name):
    group = bpy.data.collections.new(name)
    scene.collection.children.link(group)
    return group


panda = collection("Панда")
hanfu = collection("Ханьфу")
studio = collection("Свет и камера")


def material(name, color, roughness=0.55):
    """Записываем обычный RGB в линейное пространство Blender."""
    color = color.lstrip("#")
    rgb = [int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    rgba = tuple(v / 12.92 if v < 0.04045 else ((v + 0.055) / 1.055) ** 2.4
                 for v in rgb) + (1.0,)
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = rgba
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = rgba
    shader.inputs["Roughness"].default_value = roughness
    return mat


black = material("Панда · чёрный", "202126")
white = material("Панда · молочный", "F7EEE0")
pad = material("Подушечки лап", "54494B")
eye = material("Глаза", "101218", 0.23)
highlight = material("Блики в глазах", "FFFFFF")
ivory = material("Ханьфу · светлая ткань", "F7F1E9")
red = material("Ханьфу · красная ткань", "B82434", 0.46)
green = material("Бамбук", "668447")


def sphere(name, position, size, mat, group=panda, parent=None, tilt=0):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12)
    obj = bpy.context.object
    for old_group in tuple(obj.users_collection):
        old_group.objects.unlink(obj)
    group.objects.link(obj)
    obj.name = name
    obj.parent = parent
    obj.location = position
    obj.scale = size
    obj.rotation_euler.y = math.radians(tilt)
    obj.data.materials.append(mat)
    for face in obj.data.polygons:
        face.use_smooth = True
    return obj


def mesh(name, vertices, faces, mat, group):
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    group.objects.link(obj)
    data.materials.append(mat)
    return obj


def line(name, points, radius, mat, group=panda, parent=None):
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = radius
    curve.bevel_resolution = 2
    spline = curve.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    for vertex, point in zip(spline.bezier_points, points):
        vertex.co = point
        vertex.handle_left_type = vertex.handle_right_type = "AUTO"
    obj = bpy.data.objects.new(name, curve)
    group.objects.link(obj)
    obj.parent = parent
    curve.materials.append(mat)
    return obj


def ring_surface(name, rings, mat, closed=True):
    """Соединяем соседние кольца четырёхугольниками."""
    count = len(rings[0])
    vertices = [v for ring in rings for v in ring]
    faces = []
    for j in range(len(rings) - 1):
        start = j * count
        for i in range(count):
            following = (i + 1) % count
            faces.append((start + i, start + following,
                          start + count + following, start + count + i))
    if closed:
        faces.append(tuple(reversed(range(count))))
        faces.append(tuple(range(len(vertices) - count, len(vertices))))
    obj = mesh(name, vertices, faces, mat, hanfu)
    for face in obj.data.polygons:
        face.use_smooth = len(face.vertices) == 4
    return obj


def garment(name, levels, mat, folds=0):
    """Каждый уровень задаёт высоту, два радиуса и положение по глубине."""
    rings = []
    for z, rx, ry, y in levels:
        ring = []
        for i in range(40):
            angle = 2 * math.pi * i / 40
            wave = 1 + folds * max(0, 1.45 - z) * math.cos(8 * angle)
            ring.append((rx * math.cos(angle) * wave,
                         y + ry * math.sin(angle) * wave, z))
        rings.append(ring)
    return ring_surface(name, rings, mat)


def strip(name, path, width, mat, trim=None):
    """Полоса ткани по линии сгиба. Узкая кромка входит в ту же деталь."""
    vertices = []
    for i, point in enumerate(path):
        direction = Vector(path[min(i + 1, len(path) - 1)]) - Vector(path[max(i - 1, 0)])
        across = Vector((-direction.z, 0, direction.x)).normalized() * (width / 2)
        vertices.extend(Vector(point) + across * a for a in (-1, -0.78, 0.78, 1))
    faces = [(4 * row + k, 4 * row + k + 1, 4 * row + k + 5, 4 * row + k + 4)
             for row in range(len(path) - 1) for k in range(3)]
    obj = mesh(name, vertices, faces, mat, hanfu)
    if trim is not None:
        obj.data.materials.append(trim)
        for index, face in enumerate(obj.data.polygons):
            face.material_index = 0 if index % 3 == 1 else 1
    obj.modifiers.new("Толщина ткани", "SOLIDIFY").thickness = 0.022
    return obj


def sleeve(side, name):
    # Широкое устье рукава и узкая красная кайма.
    profile = [(0.69, 0.07, 2.30, 0.28, 0.27),
               (0.91, -0.08, 2.14, 0.32, 0.30),
               (1.08, -0.27, 1.86, 0.38, 0.35),
               (1.05, -0.49, 1.58, 0.42, 0.42),
               (0.92, -0.72, 1.35, 0.43, 0.46),
               (0.89, -0.78, 1.31, 0.43, 0.46)]
    centers = [Vector((side * x, y, z)) for x, y, z, _, _ in profile]
    rings = []
    for j, (center, (_, _, _, width, height)) in enumerate(zip(centers, profile)):
        direction = centers[min(j + 1, len(centers) - 1)] - centers[max(j - 1, 0)]
        across = direction.cross(Vector((0, 0, 1))).normalized()
        vertical = direction.normalized().cross(across)
        rings.append([center + width * math.cos(a) * across + height * math.sin(a) * vertical
                      for a in (2 * math.pi * i / 24 for i in range(24))])
    obj = ring_surface("Широкий рукав · " + name, rings, ivory, closed=False)
    obj.data.materials.append(red)
    for face in obj.data.polygons[-24:]:
        face.material_index = 1
    obj.modifiers.new("Толщина ткани", "SOLIDIFY").thickness = 0.035


def build_character():
    # Оба бедра опущены на пол, ступни направлены вперёд.
    sphere("Туловище", (0, 0.11, 1.19), (0.85, 0.54, 1.06), white)
    for side, name in ((-1, "левая"), (1, "правая")):
        sphere("Бедро · " + name, (side * 0.94, 0.02, 0.48), (0.48, 0.56, 0.48), black)
        sphere("Ступня · " + name, (side * 0.98, -0.69, 0.39), (0.43, 0.54, 0.39), black)
        sphere("Подушечка · " + name, (side * 0.98, -1.20, 0.35), (0.25, 0.08, 0.18), pad)
        for i, (offset, z) in enumerate(((-0.19, 0.51), (-0.065, 0.58),
                                           (0.065, 0.58), (0.19, 0.51)), 1):
            sphere(f"Палец {i} · {name}", (side * 0.98 + offset, -1.15, z),
                   (0.061, 0.064, 0.065), pad)
        sphere("Лапа из рукава · " + name, (side * 0.80, -0.97, 1.20),
               (0.29, 0.28, 0.23), black, tilt=side * 12)

    # Пустышка наклоняет голову вместе с ушами и мордочкой.
    head = bpy.data.objects.new("Наклон головы", None)
    panda.objects.link(head)
    head.location = (0, -0.13, 3.08)
    head.rotation_euler.y = math.radians(-11)
    head.empty_display_size = 0.25
    sphere("Голова", (0, 0, 0), (1.11, 0.82, 0.93), white, parent=head)
    for side, name in ((-1, "левое"), (1, "правое")):
        sphere("Ухо · " + name, (side * 0.80, 0.025, 0.72), (0.34, 0.24, 0.34), black, parent=head)
        sphere("Пятно вокруг глаза · " + name, (side * 0.426, -0.715, -0.025),
               (0.268, 0.106, 0.335), black, parent=head, tilt=-side * 19)
        x = side * 0.395
        sphere("Глаз · " + name, (x, -0.814, 0.066), (0.104, 0.064, 0.109), eye, parent=head)
        sphere("Блик · " + name, (x - 0.028, -0.871, 0.104),
               (0.026, 0.014, 0.024), highlight, parent=head)
    sphere("Мордочка", (0, -0.721, -0.352), (0.448, 0.287, 0.30), white, parent=head)
    nose = sphere("Нос", (0, -0.987, -0.275), (0.162, 0.09, 0.095), eye, parent=head)
    for vertex in nose.data.vertices:
        vertex.co.x *= 0.85 + 0.27 * vertex.co.z
    line("Середина мордочки", [(0, -1.03, -0.329), (0, -1.019, -0.414)], 0.012, black, parent=head)
    for side, name in ((-1, "слева"), (1, "справа")):
        line("Улыбка · " + name, [(0, -1.019, -0.414), (side * 0.10, -1.008, -0.462),
                                  (side * 0.21, -0.963, -0.433)], 0.012, black, parent=head)


def build_hanfu():
    garment("Красная юбка со складками",
            [(0.09, 1.02, 0.76, 0.15), (0.17, 1.11, 0.84, 0.13),
             (0.44, 1.13, 0.84, 0.09), (0.84, 1.06, 0.76, 0.07),
             (1.20, 0.97, 0.67, 0.05), (1.49, 0.84, 0.57, 0.04)], red, folds=0.036)
    garment("Светлый верх",
            [(1.37, 0.83, 0.57, 0.04), (1.70, 0.83, 0.58, 0.04),
             (2.02, 0.93, 0.61, 0.05), (2.24, 0.88, 0.55, 0.06),
             (2.43, 0.70, 0.44, 0.06), (2.53, 0.40, 0.31, 0.06)], ivory)
    sleeve(-1, "левый")
    sleeve(1, "правый")

    # Воротник с запахом. Нижний край заканчивается под верхней полой.
    strip("Нижняя половина воротника",
          [(-0.49, -0.384, 2.48), (-0.36, -0.510, 2.27), (-0.18, -0.595, 2.07),
           (0.00, -0.617, 1.89)],
          0.23, ivory, red)
    strip("Верхняя половина воротника с запахом",
          [(0.49, -0.404, 2.48), (0.36, -0.535, 2.27), (0.18, -0.624, 2.07),
           (0.00, -0.645, 1.89), (-0.19, -0.621, 1.71), (-0.42, -0.552, 1.55)],
          0.27, ivory, red)
    garment("Широкий красный пояс",
            [(1.38, 0.848, 0.605, 0.04), (1.41, 0.872, 0.622, 0.04),
             (1.57, 0.866, 0.627, 0.04), (1.60, 0.847, 0.609, 0.04)], red)
    for side, name in ((-1, "левый"), (1, "правый")):
        sphere("Бант · " + name, (side * 0.18, -0.649, 1.49),
               (0.224, 0.095, 0.103), red, group=hanfu, tilt=-side * 14)
    sphere("Узел банта", (0.02, -0.719, 1.50), (0.107, 0.085, 0.105), red, group=hanfu)
    strip("Левая лента пояса", [(0.00, -0.708, 1.47), (-0.10, -0.727, 1.24),
                               (-0.17, -0.754, 1.04), (-0.22, -0.749, 0.83)], 0.14, red)
    strip("Правая лента пояса", [(0.065, -0.744, 1.47), (0.11, -0.761, 1.25),
                                (0.12, -0.79, 0.99), (0.22, -0.813, 0.65)], 0.14, red)


def build_bamboo():
    stem = [(0.48, -1.06, 0.40), (0.83, -1.208, 1.18),
            (1.15, -1.12, 1.58), (1.38, -1.00, 1.94)]
    line("Стебель бамбука", stem, 0.023, green)
    for i, (start, end) in enumerate((
        ((1.02, -1.161, 1.43), (1.44, -1.13, 1.48)),
        ((1.15, -1.12, 1.58), (0.98, -1.10, 1.88)),
        ((1.26, -1.08, 1.74), (1.73, -1.03, 1.83)),
        ((1.34, -1.03, 1.88), (1.24, -0.99, 2.19)),
        ((1.38, -1.00, 1.94), (1.67, -0.97, 2.22)),
    ), 1):
        a, b = Vector(start), Vector(end)
        delta = b - a
        across = delta.cross(Vector((0, -1, 0))).normalized() * 0.046
        center = a + 0.51 * delta + Vector((0, -0.025, 0))
        mesh(f"Лист бамбука {i}", [a, a + 0.42 * delta + across, b,
                                    a + 0.42 * delta - across, center],
             [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)], green, panda)


def aim(obj, point):
    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()


def build_studio():
    floor = material("Фон · тёплый серый", "D9D5CF")
    mesh("Пол", [(-100, -100, 0), (100, -100, 0), (100, 100, 0), (-100, 100, 0)],
         [(0, 1, 2, 3)], floor, studio)
    for name, position, power, size in (
        ("Основной свет", (-3.5, -4.5, 6.7), 535, 4.0),
        ("Заполняющий свет", (4.0, -2.7, 4.6), 255, 4.5),
        ("Свет сзади", (1.0, 3.1, 5.4), 340, 3.2),
    ):
        data = bpy.data.lights.new(name, "AREA")
        data.energy, data.size = power, size
        light = bpy.data.objects.new(name, data)
        studio.objects.link(light)
        light.location = position
        aim(light, (0, 0, 2))
    camera = bpy.data.objects.new("Камера", bpy.data.cameras.new("Камера"))
    studio.objects.link(camera)
    camera.location = (1.39, -10.0, 4.70)
    aim(camera, (0.05, -0.08, 2.06))
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = 4.94
    scene.camera = camera
    scene.world = bpy.data.worlds.new("Мягкий свет")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.30
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 64
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = 1000
    scene.render.resolution_percentage = 100


if bpy.context.window is not None:
    bpy.context.window.scene = scene
with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
    build_character()
    build_hanfu()
    build_bamboo()
    build_studio()
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = None

# В режиме Layout сразу виден кадр камеры, объекты остаются редактируемыми.
if bpy.context.window is not None and bpy.context.screen is not None:
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            area.spaces.active.region_3d.view_perspective = "CAMERA"
            area.spaces.active.shading.color_type = "MATERIAL"
