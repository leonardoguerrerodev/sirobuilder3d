"""Restar no pinta: el hueco toma el material de la pieza, no el del cortador.

    blender -b --factory-startup --python tests/test_restar_material.py
"""

import os
import sys

import bpy

sys.path.insert(0, os.environ.get("SIRO_REPO", os.getcwd()))
import sirobuilder  # noqa: E402
from sirobuilder.operators import boolean_ops  # noqa: E402

sirobuilder.register()
M = {}


def mat(n):
    return None if n is None else M.setdefault(n, bpy.data.materials.new(n))


def cubo(loc, size, mats, idx=0):
    bpy.ops.mesh.primitive_cube_add(size=size, location=loc)
    o = bpy.context.object
    for m in mats:
        o.data.materials.append(mat(m))
    for p in o.data.polygons:
        p.material_index = idx
    return o


def boton(op, pieza, tools):
    for o in bpy.context.selected_objects:
        o.select_set(False)
    for t in tools:
        t.select_set(True)
    pieza.select_set(True)
    bpy.context.view_layer.objects.active = pieza
    bpy.ops.siro.boolean(operation=op)


def nombres(o):
    return [m and m.name for m in o.data.materials]


def limpiar():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)


fallos = []

# 1. el caso de Leo: cortador con una ranura vacía y otra con material, dos restas
limpiar()
pieza = cubo((0, 0, 0), 10, ["Plata"])
boton('DIFFERENCE', pieza, [cubo((5, 5, 5), 4, [None, "Q"], idx=1)])
boton('DIFFERENCE', pieza, [cubo((-5, -5, -5), 4, ["Q"])])
idx = {p.material_index for p in pieza.data.polygons}
if nombres(pieza) != ["Plata"] or idx != {0}:
    fallos.append(f"restar: {nombres(pieza)} {idx}")
if "siro_pieza" in pieza.data.attributes:
    fallos.append("restar: quedó la marca")

# 2. pieza de dos materiales: cada hueco toma el de su lado
limpiar()
pieza = cubo((0, 0, 0), 10, ["Plata", "Oro"])
for p in pieza.data.polygons:
    p.material_index = 1 if p.center.x > 0 else 0
boton('DIFFERENCE', pieza, [cubo((5, 0, 0), 4, [None])])
nuevas = {p.material_index for p in pieza.data.polygons if p.center.x > 2.9 and abs(p.center.y) < 2.1}
if nombres(pieza) != ["Plata", "Oro"] or nuevas != {1}:
    fallos.append(f"dos materiales: {nombres(pieza)} hueco {nuevas}")

# 3. corte por forma y relleno (_apply_bool): el cortador nunca pinta
for op in ('INTERSECT', 'DIFFERENCE', 'UNION'):
    limpiar()
    pieza = cubo((0, 0, 0), 10, [None, "Plata"], idx=1)
    corte = cubo((5, 5, 5), 4, ["Q"])
    boolean_ops._apply_bool(bpy.context, pieza, corte, op, 'MANIFOLD')
    idx = {p.material_index for p in pieza.data.polygons}
    if nombres(pieza) != [None, "Plata"] or idx != {1}:
        fallos.append(f"_apply_bool {op}: {nombres(pieza)} {idx}")

if fallos:
    print("FALLA:", *fallos, sep="\n  ")
    sys.exit(1)
print("OK test_restar_material")
