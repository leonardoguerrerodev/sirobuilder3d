"""SiroBuilder v0.33.0: regla a tamaño real.

    blender -b --factory-startup --python tests/test_regla.py
"""

import os
import sys

import bpy

sys.path.insert(0, os.environ.get("SIRO_REPO", os.getcwd()))
import sirobuilder  # noqa: E402
from sirobuilder.operators import regla, weight  # noqa: E402

sirobuilder.register()
bpy.ops.siro.regla_add(largo=50.0, ancho=10.0, grosor=0.6)
r = bpy.context.active_object
xs = [v.co.x for v in r.data.vertices]
ys = [v.co.y for v in r.data.vertices]
cuerpo = [p for p in r.data.polygons if p.material_index == 0]
con_cara = {k for p in r.data.polygons for k in p.edge_keys}
marcas = [e for e in r.data.edges if e.key not in con_cara]  # aristas sueltas: 1 píxel
fallos = []
# largo con marcas exacto y el margen antes del 0 y después del 50
if abs(min(xs) + regla.MARGEN) > 1e-4 or abs(max(xs) - 50.0 - regla.MARGEN) > 1e-4:
    fallos.append(f"largo {min(xs):.3f}..{max(xs):.3f}")
if abs(max(ys) - 10.0) > 1e-4:
    fallos.append(f"ancho {max(ys):.3f}")
if len(cuerpo) != 6:
    fallos.append(f"cuerpo {len(cuerpo)} caras")
if len(marcas) != 51 or any(abs(r.data.vertices[e.vertices[0]].co.x - round(r.data.vertices[e.vertices[0]].co.x)) > 1e-5
                            for e in marcas):  # 0..50, cada una justo en su mm
    fallos.append(f"marcas {len(marcas)}")
if weight._es_pieza(r):
    fallos.append("la regla pesa")
print("RESULTADO:", "TODO OK" if not fallos else f"FALLAS: {fallos}")
sys.exit(1 if fallos else 0)
