"""SiroBuilder v0.35.0: lectura en vivo de Mover / Rotar / Escalar.

    blender -b --factory-startup --python tests/test_transformar.py
"""

import math
import os
import sys

from mathutils import Euler, Matrix, Vector

sys.path.insert(0, os.environ.get("SIRO_REPO", os.getcwd()))
from sirobuilder.ui import transformar as t  # noqa: E402


def m(loc=(0, 0, 0), rot=(0, 0, 0), esc=(1, 1, 1)):
    return Matrix.LocRotScale(Vector(loc), Euler([math.radians(a) for a in rot]), Vector(esc))


def redondo(partes):
    return [(e, round(v, 3), u) for e, v, u in partes]


fallos = []


def ver(nombre, obtenido, esperado):
    if redondo(obtenido) != esperado:
        fallos.append(f"{nombre}: {redondo(obtenido)} != {esperado}")


ver("mover en X", t.medir('MOVER', m(), m(loc=(123.21, 0, 0))), [("X", 123.21, " mm")])
ver("mover libre", t.medir('MOVER', m(), m(loc=(1, -2, 0))), [("X", 1.0, " mm"), ("Y", -2.0, " mm")])
ver("sin mover", t.medir('MOVER', m(), m(loc=(0.001, 0, 0))), [])
# pieza girada 90° en Z: su X local es la Y del mundo
ver("mover local", t.medir('MOVER', m(rot=(0, 0, 90)), m(loc=(0, 5, 0), rot=(0, 0, 90)), local=True),
    [("X", 5.0, " mm")])
ver("rotar Z", t.medir('ROTAR', m(), m(rot=(0, 0, 30))), [("Z", 30.0, "°")])
ver("rotar −X", t.medir('ROTAR', m(), m(rot=(-45, 0, 0))), [("X", -45.0, "°")])
ver("rotar lado corto", t.medir('ROTAR', m(), m(rot=(0, 0, 270))), [("Z", -90.0, "°")])
# ya girada 90° en X: rotar en Z del mundo sigue siendo Z
ver("rotar sobre girada", t.medir('ROTAR', m(rot=(90, 0, 0)), Matrix.Rotation(math.radians(20), 4, 'Z') @ m(rot=(90, 0, 0))),
    [("Z", 20.0, "°")])
libre = t.medir('ROTAR', m(), m(rot=(30, 30, 0)))
if len(libre) != 1 or libre[0][0] is not None:
    fallos.append(f"giro libre: {libre}")
ver("escalar X", t.medir('ESCALAR', m(esc=(2, 2, 2)), m(esc=(3, 2, 2))), [("X", 1.5, "×")])
ver("escalar parejo", t.medir('ESCALAR', m(), m(esc=(0.5, 0.5, 0.5))),
    [("X", 0.5, "×"), ("Y", 0.5, "×"), ("Z", 0.5, "×")])
if t._texto(123.214, " mm", True) != "= 123.21 mm" or t._texto(1.5, "×", False) != "×1.500":
    fallos.append(f"texto: {t._texto(123.214, ' mm', True)!r} {t._texto(1.5, '×', False)!r}")
if t.en_curso(None) is not None:
    fallos.append("en_curso sin ventana")
print("RESULTADO:", "TODO OK" if not fallos else f"FALLAS: {fallos}")
sys.exit(1 if fallos else 0)
