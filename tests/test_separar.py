"""SiroBuilder: Separar deja cada parte suelta como pieza propia, sin moverla.

    blender -b --factory-startup --python tests/test_separar.py
"""
import os
import sys

import bmesh
import bpy

sys.path.insert(0, os.environ.get("SIRO_REPO", os.getcwd()))
import sirobuilder  # noqa: E402

sirobuilder.register()
FALLOS = []


def check(nombre, ok, detalle=""):
    print(f"  [{'OK ' if ok else 'FALLA'}] {nombre} {detalle}")
    if not ok:
        FALLOS.append(nombre)


bpy.ops.wm.read_factory_settings(use_empty=True)
bm = bmesh.new()
for x in (0.0, 5.0, 10.0):  # tres «letras» que no se tocan
    v = bmesh.ops.create_cube(bm, size=2.0)["verts"]
    bmesh.ops.translate(bm, vec=(x, 1.0, 0.0), verts=v)
me = bpy.data.meshes.new("texto")
bm.to_mesh(me)
bm.free()
obj = bpy.data.objects.new("texto", me)
bpy.context.scene.collection.objects.link(obj)
obj.location = (0.0, 0.0, 3.0)
obj["siro_group"] = 7
obj.select_set(True)
bpy.context.view_layer.objects.active = obj

bpy.ops.siro.separar()
piezas = sorted(bpy.context.selected_objects, key=lambda o: o.location.x)
check("tres piezas", len(piezas) == 3, str(len(piezas)))
check("cada una con su origen al centro, sin moverse",
      all((p.location - p.matrix_world.translation).length < 1e-6 and abs(p.location.x - x) < 1e-5
          and abs(p.location.y - 1.0) < 1e-5 and abs(p.location.z - 3.0) < 1e-5
          for p, x in zip(piezas, (0.0, 5.0, 10.0))),
      str([tuple(round(c, 3) for c in p.location) for p in piezas]))
check("sin el grupo heredado", not any("siro_group" in p.keys() for p in piezas))

for o in bpy.context.selected_objects:
    o.select_set(o is piezas[0])
bpy.context.view_layer.objects.active = piezas[0]
bpy.ops.siro.separar()
check("una pieza sola queda igual", len(bpy.data.objects) == 3)

print("RESULTADO:", "TODO OK" if not FALLOS else f"FALLAS: {FALLOS}")
sys.exit(1 if FALLOS else 0)
