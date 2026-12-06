"""El caché del texto (letras planas y BVH del anillo) nunca cambia el resultado.

Cada perilla, con el caché caliente, tiene que dar la misma malla que sin caché,
y editar el anillo tiene que invalidar su árbol.

Se compara la forma con un KD-tree y no al byte: con fundido, construir ya da
diferencias de ~1e-5 mm y otro orden de vértices entre dos corridas sin caché.
Un árbol viejo del anillo movería las letras décimas de mm.

    blender -b --factory-startup --python tests/test_texto_cache.py
"""

import os
import sys

import bpy
from mathutils.kdtree import KDTree

sys.path.insert(0, os.environ.get("SIRO_REPO", os.getcwd()))
import sirobuilder  # noqa: E402
from sirobuilder.operators import texto as T  # noqa: E402

sirobuilder.register()
fallos = []


def forma(p, frio=False):
    if frio:
        T._planas.clear()
        T._arboles.clear()
    bm = T.construir(p)
    r = len(bm.faces), [v.co.copy() for v in bm.verts]
    bm.free()
    return r


def distinta(a, b):
    """mm del vértice de `a` más lejos de `b`; inf si cambia el conteo"""
    if a[0] != b[0] or len(a[1]) != len(b[1]):
        return float("inf")
    kd = KDTree(len(b[1]))
    for i, v in enumerate(b[1]):
        kd.insert(v, i)
    kd.balance()
    return max(kd.find(v)[2] for v in a[1])


# un anillo ya aplicado a malla, como los de Leo
bpy.ops.siro.ring_add()
r = bpy.context.active_object
r.siro_ring.top = 'NINGUNO'
bpy.ops.siro.ring_apply()
r.select_set(True)
bpy.context.view_layer.objects.active = r
bpy.ops.siro.texto_add()
t = bpy.context.active_object
p = t.siro_texto
p.lugar = 'FUERA'  # en la banda, como los textos de Leo (sobre un anillo aplicado nace en el plano)
if p.anillo is not r:
    fallos.append(f"preparación: anillo {p.anillo}")

cambios = [("angulo", 0.7), ("angulo", 2.1), ("desplazamiento", 0.5), ("texto", "LEO 2026"),
           ("alto", 2.6), ("espaciado", 1.4), ("profundidad", 0.6), ("fundido", 0.2),
           ("detalle", 0.1), ("operacion", 'GRABADO'), ("angulo", 4.0), ("lugar", 'DENTRO'),
           ("angulo", 1.0), ("lugar", 'PLANO'), ("posicion", 0.4)]
for prop, valor in cambios:
    setattr(p, prop, valor)  # reconstruye y deja el caché caliente
    d = distinta(forma(p), forma(p, frio=True))
    if d > 1e-4:
        fallos.append(f"{prop}={valor}: con caché sale distinto ({d:.6f} mm)")

# editar el anillo: su árbol viejo no puede seguir sirviendo
p.lugar = 'FUERA'
p.angulo = 1.5
for v in r.data.vertices:
    v.co *= 1.05
r.data.update()
d = distinta(forma(p), forma(p, frio=True))
if d > 1e-4:
    fallos.append(f"anillo editado: se usó el árbol viejo ({d:.4f} mm)")

if fallos:
    print("FALLA:", *fallos, sep="\n  ")
    sys.exit(1)
print("OK test_texto_cache")
