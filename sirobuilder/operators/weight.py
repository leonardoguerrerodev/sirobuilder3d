"""Peso en vivo: volumen de las mallas seleccionadas por la densidad del metal elegido.

Lo muestra la sección «Peso», fija al final de la toolbar, sin apretar nada. Mide
la malla EVALUADA —lo que se ve, con los modificadores sin aplicar— y con la
escala del objeto. Una malla abierta no tiene volumen que signifique algo: ahí
no se inventa un número, se avisa.

Regla dura, aprendida con el bucle del Toro (3-dic-2026): el `draw` del panel no
calcula ni escribe nada. El volumen se calcula en el handler del depsgraph, que
ya trae el depsgraph evaluado, y se guarda en un caché de Python —no en el
objeto: escribir ahí dispararía otra actualización—. El panel solo lee.
"""

import bpy
import numpy as np
from bpy.app.handlers import persistent

from .gema import ROL
from .ghost_preview import CUTTER_NAME
from .ring import DENSIDAD_PLATA_950
from .shape_cut import CUTTER_NAME as SHAPE_CUTTER_NAME

# Densidades en g/mm³ (= g/cm³ / 1000). La plata 950 es la cuenta de Leo por
# volúmenes aditivos (ver ring.py); el resto son los valores de tabla de las
# aleaciones estándar —cambian unas décimas según la liga, por eso el peso es
# para cotizar, no para pesar la colada. Un metal nuevo es una fila más.
METALES = (
    ('PLATA_950', "Plata 950", DENSIDAD_PLATA_950),
    ('PLATA_925', "Plata 925", 0.010357),
    ('ORO_24K', "Oro 24k", 0.01932),
    ('ORO_18K', "Oro 18k amarillo", 0.01558),
    ('ORO_14K', "Oro 14k amarillo", 0.01307),
    ('ORO_10K', "Oro 10k amarillo", 0.01157),
    ('COBRE', "Cobre", 0.00896),
    ('BRONCE', "Bronce", 0.00880),
    ('LATON', "Latón", 0.00850),
)
METALES_ITEMS = tuple((i, n, f"{d * 1000:.2f} g/cm³") for i, n, d in METALES)


def metal(scene):
    """(nombre, densidad g/mm³) del metal elegido en la escena"""
    elegido = getattr(scene, "siro_metal", 'PLATA_950')
    return next((n, d) for i, n, d in METALES if i == elegido)


def volumen_malla(me):
    """(volumen local en mm³, cerrada). Numpy sobre los triángulos: en una pieza de
    300 000 caras es cosa de milisegundos, `bmesh.calc_volume` no."""
    n_v, n_t = len(me.vertices), len(me.loop_triangles)
    if not n_t:
        return 0.0, False
    co = np.empty(n_v * 3, np.float64)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    tri = np.empty(n_t * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", tri)
    a, b, c = co[tri[0::3]], co[tri[1::3]], co[tri[2::3]]
    vol = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6.0
    # Cerrada = cada arista la comparten exactamente dos caras.
    aristas = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("edge_index", aristas)
    cerrada = bool(len(me.edges)) and bool(np.all(np.bincount(aristas, minlength=len(me.edges)) == 2))
    return abs(vol), cerrada


# nombre del objeto → (volumen local, cerrada). Se vacía cuando cambia geometría:
# mover o rotar no cambia el volumen, y la escala se aplica al leer.
_cache = {}


# Herramientas, no piezas: el plano de corte y el cortador del corte por forma
_NO_PIEZAS = (CUTTER_NAME, SHAPE_CUTTER_NAME)


def _es_pieza(o):
    """Metal. La gema es piedra, su asiento un hueco y la regla una referencia: no
    pesan como metal (el engaste sí). Los quilates de la gema están en su propio panel."""
    if o is None or o.type != 'MESH' or o.name in _NO_PIEZAS or o.get(ROL) in ('ASIENTO', 'REGLA'):
        return False
    g = getattr(o, "siro_gema", None)
    return g is None or not g.activo


def _piezas(context):
    sel = [o for o in context.selected_objects if _es_pieza(o)]
    if not sel and _es_pieza(context.active_object):
        sel = [context.active_object]
    return sel


@persistent
def _medir(scene, depsgraph):
    if any(u.is_updated_geometry for u in depsgraph.updates):
        _cache.clear()
    for o in _piezas(bpy.context):
        if o.name not in _cache:
            _cache[o.name] = volumen_malla(o.evaluated_get(depsgraph).data)


def lectura(context):
    """(piezas, mm³, abiertas, pendientes) de la selección, solo desde el caché"""
    piezas = _piezas(context)
    vol, abiertas, pendientes = 0.0, [], 0
    for o in piezas:
        dato = _cache.get(o.name)
        if dato is None:
            pendientes += 1
            continue
        v, cerrada = dato
        if not cerrada:
            abiertas.append(o.name)
        vol += v * abs(o.matrix_world.determinant())
    return piezas, vol, abiertas, pendientes


def register_handler():
    if _medir not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_medir)


def unregister_handler():
    if _medir in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_medir)
    _cache.clear()
