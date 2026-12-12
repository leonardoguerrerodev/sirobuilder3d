"""blender -b --factory-startup -P tests/test_gema_punta.py
La punta de abajo se corre sin tocar el volumen (el pabellón solo se inclina) y la
malla sigue cerrada."""
import os
import sys

import bmesh
import bpy

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sirobuilder

sirobuilder.register()
bpy.ops.siro.gema_add()
gema = bpy.context.object
p = gema.siro_gema


def punta():
    z = min(v.co.z for v in gema.data.vertices)
    abajo = [v.co for v in gema.data.vertices if v.co.z < z + 1e-6]  # una punta, o la quilla de la esmeralda
    return sum(v.x for v in abajo) / len(abajo), sum(v.y for v in abajo) / len(abajo), z


def abiertas():
    bm = bmesh.new()
    bm.from_mesh(gema.data)
    n = sum(not e.is_manifold for e in bm.edges)
    bm.free()
    return n


for corte, facetado in (('REDONDO', 'BRILLANTE'), ('OVAL', 'BRILLANTE'), ('ESMERALDA', 'ESCALONADO')):
    p.punta_x = p.punta_y = 0.0
    p.corte = corte
    centrada = (punta(), p.volumen)
    assert abs(centrada[0][0]) < 1e-3 and abs(centrada[0][1]) < 1e-3, centrada
    p.punta_x, p.punta_y = 0.8, -0.5
    x, y, z = punta()
    print(corte, "punta", round(x, 3), round(y, 3), "volumen", round(centrada[1], 4), "->", round(p.volumen, 4))
    assert abs(x - 0.8) < 1e-3 and abs(y + 0.5) < 1e-3 and abs(z - centrada[0][2]) < 1e-6
    assert abs(p.volumen - centrada[1]) < 1e-4 * centrada[1] and abiertas() == 0
p.punta_x = 99.0  # el tope la deja dentro de la piedra
assert abs(punta()[0]) < 0.5 * p.largo
print("OK")
