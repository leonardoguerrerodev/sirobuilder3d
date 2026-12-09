"""SiroBuilder: banco de mallas rotas — ¿quedan cerradas y sanas?

Mide cada caso antes y después de operar: aristas abiertas, triángulos que se
cruzan, volumen firmado de mundo y el volumen SÓLIDO (por vóxeles, no depende de
la orientación de las caras). «Sana» = 0 abiertas, 0 cruces, volumen > 0 y, si
el caso tiene un volumen conocido (los armados), a ±5 % de él. El volumen por
vóxeles NO sirve de referencia en una malla que se cruza consigo misma (medido:
Anillo.003 da 2100 mm³ y son ~1204), por eso las piezas reales se juzgan sin
volumen. «desvío» = cuánto se aleja la superficie reparada de la original
(percentil 95, mm): lo que se pierde de detalle; sana exige ≤ 0,05 mm.

    blender -b --factory-startup --python tests/test_reparar.py

Casos reales de Leo en tests/datos/mallas_leo.blend (local, ignorado por git):
si falta, se saltan. Sale con 1 si algún caso no queda sano o una pieza sana
cambia al repararla.
"""

import math
import os
import sys
import traceback

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Vector
from mathutils.bvhtree import BVHTree

RAIZ = os.environ.get("SIRO_REPO", os.getcwd())
sys.path.insert(0, RAIZ)
DATOS = os.path.join(RAIZ, "tests", "datos", "mallas_leo.blend")
REALES = ("Relieve.001", "Relieve.003", "Relieve.004", "Relieve.011", "Anillo.003")

METODO = os.environ.get("SIRO_METODO", "A")  # B: el banco solo compara, no falla por piezas que no cierran
DESVIO_MAX = 0.05  # mm: más que esto, la reparación se comió detalle (una impresora de joyería resuelve ~0,025)
FALLOS = []
FILAS = []


def check(nombre, ok, detalle=""):
    print(f"  [{'OK ' if ok else 'FALLA'}] {nombre} {detalle}")
    if not ok:
        FALLOS.append(nombre)


# --- medidas -------------------------------------------------------------

def _en_mundo(obj):
    me = obj.data.copy()
    me.transform(obj.matrix_world)
    if obj.matrix_world.determinant() < 0:
        me.flip_normals()
    return me


def abiertas(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    n = sum(1 for e in bm.edges if not e.is_manifold)
    bm.free()
    return n


def cruces(obj):
    from sirobuilder.operators import repair
    me = _en_mundo(obj)
    tmp = bpy.data.objects.new("_medir", me)
    try:
        return repair._cruces(tmp)
    finally:
        bpy.data.objects.remove(tmp)
        bpy.data.meshes.remove(me)


def volumen(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    v = bm.calc_volume(signed=True) * obj.matrix_world.determinant()
    bm.free()
    return v


def solido(obj):
    """Volumen por vóxeles: lo que ocupa la pieza, sin importar cómo miran sus caras"""
    me = _en_mundo(obj)
    tmp = bpy.data.objects.new("_solido", me)
    bpy.context.scene.collection.objects.link(tmp)
    try:
        mod = tmp.modifiers.new("v", 'REMESH')
        mod.mode = 'VOXEL'
        mod.voxel_size = max(tmp.dimensions) / 250.0
        mod.adaptivity = 0.0
        ev = tmp.evaluated_get(bpy.context.evaluated_depsgraph_get())
        bm = bmesh.new()
        bm.from_mesh(ev.to_mesh())
        v = abs(bm.calc_volume(signed=True))
        bm.free()
        ev.to_mesh_clear()
        return v
    finally:
        bpy.data.objects.remove(tmp)
        bpy.data.meshes.remove(me)


def bvh_mundo(obj):
    me = _en_mundo(obj)
    me.calc_loop_triangles()
    co = [v.co.copy() for v in me.vertices]
    tri = [tuple(t.vertices) for t in me.loop_triangles]
    bpy.data.meshes.remove(me)
    return BVHTree.FromPolygons(co, tri, all_triangles=True)


def desvio(obj, arbol):
    """Percentil 95 de la distancia de la superficie de `obj` a la original (mm)"""
    if arbol is None:
        return 0.0
    M = obj.matrix_world
    d = [arbol.find_nearest(M @ v.co)[3] for v in obj.data.vertices]
    return float(np.percentile(d, 95)) if d else 0.0


def medir(obj, ref, arbol=None):
    a, c, v = abiertas(obj), cruces(obj), volumen(obj)
    d = desvio(obj, arbol)
    sana = (a == 0 and c == 0 and v > 0 and (ref is None or abs(v - ref) <= 0.05 * ref)
            and d <= DESVIO_MAX)
    return {"abiertas": a, "cruces": c, "vol": v, "caras": len(obj.data.polygons), "sana": sana, "desvio": d}


def fila(caso, etapa, m, ref):
    FILAS.append((caso, etapa, m["sana"]))
    r = "        —" if ref is None else f"{ref:9.2f}"
    print(f"  {caso:18} {etapa:14} abiertas={m['abiertas']:5} cruces={m['cruces']:5} "
          f"vol={m['vol']:9.2f} ref={r} caras={m['caras']:7} desvío={m['desvio']:.3f}  "
          f"{'SANA' if m['sana'] else 'rota'}")


# --- armado de casos -----------------------------------------------------

def _limpiar():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)


def _activo(*objs):
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[-1] if objs else None


def _objeto(nombre, bm):
    me = bpy.data.meshes.new(nombre)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(nombre, me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _esfera(r=5.0, centro=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=r)
    bmesh.ops.translate(bm, vec=centro, verts=bm.verts)
    return bm


def vol_icosfera():
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=4, radius=5.0)
    v = bm.calc_volume()
    bm.free()
    return v


def caso_agujero():
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=4, radius=5.0)
    arriba = sorted(bm.faces, key=lambda f: -f.calc_center_median().z)[:6]
    bmesh.ops.delete(bm, geom=arriba, context='FACES_ONLY')
    return _objeto("agujero", bm)


def caso_grieta():
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=4, radius=5.0)
    r = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
                               plane_co=(0, 0, 0), plane_no=(1, 0, 0))
    costura = [e for e in r["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
    bmesh.ops.split_edges(bm, edges=costura)
    # un lado se corre 0,003 mm: la grieta de un STL mal soldado
    lado = {v for f in bm.faces if f.calc_center_median().x > 0 for v in f.verts}
    for v in lado:
        v.co.x += 0.003
    return _objeto("grieta", bm)


def caso_al_reves():
    bm = _esfera()
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    return _objeto("al_reves", bm)


def caso_mezclada():
    bm = _esfera()
    bmesh.ops.reverse_faces(bm, faces=[f for i, f in enumerate(bm.faces) if i % 3 == 0])
    return _objeto("mezclada", bm)


def caso_encimadas():
    bm = _esfera()
    otra = _esfera(centro=(4.0, 0, 0))
    me = bpy.data.meshes.new("_tmp")
    otra.to_mesh(me)
    otra.free()
    bm.from_mesh(me)
    bpy.data.meshes.remove(me)
    return _objeto("encimadas", bm)


def caso_pellizco():
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=4.0)
    otro = bmesh.ops.create_cube(bm, size=4.0)["verts"]
    bmesh.ops.translate(bm, vec=(4.0, 4.0, 0.0), verts=otro)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)  # comparten una arista
    return _objeto("pellizco", bm)


def relieve_escalado(nombre="relieve_escala"):
    """El flujo de Leo: relieve de imagen, Aplicar relieve, y la altura llevada a
    5 mm con la tabla Medida, que escala el objeto (Relieve.001 quedó × 188)."""
    from sirobuilder.operators import depthmap_relief
    n = 128
    y, x = np.mgrid[0:n, 0:n] / (n - 1.0) * 2 - 1
    alto = np.clip(1 - (x ** 2 + y ** 2), 0, 1) ** 0.5 * (0.6 + 0.4 * np.sin(8 * x) * np.cos(6 * y))
    img = bpy.data.images.new("domo_" + nombre, n, n, alpha=False, float_buffer=True)
    px = np.ones((n, n, 4), np.float32)
    px[..., :3] = np.clip(alto, 0, 1)[..., None]
    img.pixels.foreach_set(px.ravel())
    _activo()
    obj = depthmap_relief.crear_relieve(bpy.context, img, escala=7.0)
    obj.name = nombre
    obj.modifiers[depthmap_relief.DISP_MOD].strength = 0.03
    _activo(obj)
    bpy.ops.siro.apply_relief(base_thickness=0.03)
    obj.dimensions = (obj.dimensions.x, obj.dimensions.y, 5.0)
    bpy.context.view_layer.update()
    return obj


def caso_relieve_plano():
    obj = relieve_escalado("relieve_plano")
    _activo(obj)
    bpy.ops.siro.add_cut_plane()
    plano = bpy.context.active_object
    plano.location = obj.matrix_world.translation + Vector((1.3, 0, 2.6))
    plano.rotation_euler = Euler((0.3, 0.2, 0.0))
    bpy.context.view_layer.update()
    bpy.ops.siro.cut(side='BACK')
    return bpy.data.objects["relieve_plano"]


def caso_relieve_forma():
    from sirobuilder.operators import shape_cut
    obj = relieve_escalado("relieve_forma")
    c = obj.matrix_world.translation
    rayos = [(c + Vector((4.5 * math.cos(t), 3.0 * math.sin(t), 50.0)), Vector((0, 0, -1)))
             for t in (2 * math.pi * k / 40 for k in range(40))]
    shape_cut.apply_shape_cut(bpy.context, obj, rayos, action='TRIM', keep='IN')
    return obj


def caso_fusion_relieve():
    obj = relieve_escalado("fusion_relieve")
    bpy.ops.mesh.primitive_cube_add(size=6.0, location=obj.matrix_world.translation + Vector((3, 0, 0)))
    cubo = bpy.context.active_object
    _activo(cubo, obj)
    bpy.ops.siro.boolean(operation='UNION')
    return obj


def caso_sano_esfera():
    return _objeto("sano_esfera", _esfera())


def caso_sano_anillo():
    from sirobuilder.operators import vivo
    _activo()
    bpy.ops.siro.ring_add()
    obj = bpy.context.active_object
    vivo.congelar(obj)
    obj.name = "sano_anillo"
    return obj


# --- el banco ---------------------------------------------------------------

def reparar(obj):
    _activo(obj)
    try:
        bpy.ops.siro.repair(metodo=METODO)
    except RuntimeError as e:
        print("   Reparar:", e)
    return bpy.data.objects.get(obj.name) or obj


def correr(nombre, armar, ref="solido", medir_antes_de_reparar=False):
    """ref: un volumen conocido, "solido" (vóxeles, solo en casos que no se cruzan)
    o None (sin volumen de referencia: las piezas reales)"""
    _limpiar()
    try:
        obj = armar()
        bpy.context.view_layer.update()
    except Exception:
        traceback.print_exc()
        FALLOS.append(f"{nombre}: no se pudo armar")
        return
    if ref == "solido":
        ref = solido(obj)
    arbol = bvh_mundo(obj)
    antes = medir(obj, ref)
    fila(nombre, "tras operar" if medir_antes_de_reparar else "antes", antes, ref)
    caras0, vol0 = antes["caras"], antes["vol"]
    obj = reparar(obj)
    bpy.context.view_layer.update()
    despues = medir(obj, ref, arbol)
    fila(nombre, "reparada", despues, ref)
    if nombre.startswith("sano_"):
        check(f"{nombre}: Reparar no la toca", despues["caras"] == caras0 and abs(despues["vol"] - vol0) <= 1e-3 * vol0,
              f"caras {caras0} → {despues['caras']}, vol {vol0:.2f} → {despues['vol']:.2f}")
    if not despues["sana"] and METODO == "A":
        FALLOS.append(f"{nombre} no queda sana")


def escala_horneada():
    from sirobuilder.operators import boolean_ops
    if not hasattr(boolean_ops, "_hornear_escala"):
        print("  (saltado: todavía no existe _hornear_escala)")
        return
    _limpiar()
    obj = _objeto("escalado", _esfera())
    obj.scale = (-2.0, 3.0, 0.5)
    obj.rotation_euler = Euler((0, 0, math.radians(30)))
    bpy.context.view_layer.update()
    antes = [obj.matrix_world @ v.co for v in obj.data.vertices]
    dims, vol = obj.dimensions.copy(), volumen(obj)
    boolean_ops._hornear_escala(obj)
    bpy.context.view_layer.update()
    despues = [obj.matrix_world @ v.co for v in obj.data.vertices]
    check("hornear: cada vértice queda donde estaba", max((a - b).length for a, b in zip(antes, despues)) < 1e-5)
    check("hornear: misma medida", (obj.dimensions - dims).length < 1e-5)
    # con escala negativa el volumen firmado de antes es negativo: la pieza se ve
    # bien, pero sus caras miran hacia adentro en la malla. Después, positivo.
    check("hornear: mismo volumen, positivo", abs(volumen(obj) - abs(vol)) < 1e-6 * abs(vol) + 1e-6,
          f"{vol:.3f} → {volumen(obj):.3f}")
    check("hornear: escala 1", tuple(obj.scale) == (1.0, 1.0, 1.0))
    _activo()
    bpy.ops.siro.gema_add()
    g = bpy.context.active_object
    g.scale = (1.0, 1.0, 1.0)
    boolean_ops._hornear_escala(g)
    check("hornear: una gema viva no se toca", g.siro_gema.activo)


def _cubo(bm, lado, centro, giro=0.0):
    v = bmesh.ops.create_cube(bm, size=lado)["verts"]
    bmesh.ops.rotate(bm, verts=v, cent=(0, 0, 0), matrix=Euler((0, 0, giro)).to_matrix())
    bmesh.ops.translate(bm, vec=centro, verts=v)


def metodo_b():
    """Reparar B: dos cubos encimados (Ctrl+J) quedan cerrados, sin cruces, con el
    volumen exacto de la unión y las 8 esquinas de afuera intactas: nada se
    redondea. Y una parte abierta no hace desaparecer las otras (medido: Manifold
    devuelve la base sola sin error)."""
    from sirobuilder.operators import repair
    _limpiar()
    bm = bmesh.new()
    _cubo(bm, 4.0, (0, 0, 0))
    _cubo(bm, 4.0, (2.0, 0.5, 1.0))
    esquinas = [tuple(round(c, 6) for c in v.co) for v in bm.verts if v.co.x < 0 or v.co.x > 4.0 - 1e-6]
    obj = _objeto("cubos_b", bm)
    _activo(obj)
    bpy.ops.siro.repair(metodo='B')
    ab, _nc, vol, _ng = repair._estado(obj)
    check("B: cubos encimados quedan cerrados y sin cruces", ab == 0 and repair._cruces(obj) == 0, f"abiertas {ab}")
    check("B: volumen exacto de la unión", abs(vol - (64 + 64 - 2 * 3.5 * 3)) < 1e-4, f"{vol:.5f}")
    hay = {tuple(round(c, 6) for c in v.co) for v in obj.data.vertices}
    check("B: las esquinas de afuera quedan donde estaban", all(e in hay for e in esquinas),
          f"{sum(e in hay for e in esquinas)} de {len(esquinas)}")

    _limpiar()
    bm = bmesh.new()
    _cubo(bm, 4.0, (0, 0, 0))
    _cubo(bm, 4.0, (2.0, 0.5, 1.0))
    bm.faces.ensure_lookup_table()
    bm.faces.remove(bm.faces[-1])  # la segunda parte queda abierta
    obj = _objeto("abierta_b", bm)
    n = len(obj.data.vertices)
    repair._unir_cascarones(bpy.context, obj)
    check("B: con una parte abierta no se pierde nada", len(obj.data.vertices) == n, f"vértices {n} → {len(obj.data.vertices)}")
    check("B: no deja objetos ni colecciones de paso",
          len(bpy.data.objects) == 1 and not bpy.data.collections.get("SiroCascarones"))


def main():
    import sirobuilder
    sirobuilder.register()
    print("\n== Escala horneada")
    escala_horneada()

    print("\n== Reparar B")
    metodo_b()

    print(f"\n== Casos armados (Reparar {METODO})")
    correr("agujero", caso_agujero, ref=vol_icosfera())
    correr("grieta", caso_grieta)
    correr("al_reves", caso_al_reves)
    correr("mezclada", caso_mezclada)
    correr("encimadas", caso_encimadas)
    correr("pellizco", caso_pellizco, ref=128.0)
    correr("relieve_plano", caso_relieve_plano, medir_antes_de_reparar=True)
    correr("relieve_forma", caso_relieve_forma, medir_antes_de_reparar=True)
    correr("fusion_relieve", caso_fusion_relieve, medir_antes_de_reparar=True)
    correr("sano_esfera", caso_sano_esfera)
    correr("sano_anillo", caso_sano_anillo)

    print("\n== Piezas reales de Leo")
    if not os.path.exists(DATOS):
        print("  (saltado: falta tests/datos/mallas_leo.blend)")
        return
    for nombre in REALES:
        def armar(nombre=nombre):
            with bpy.data.libraries.load(DATOS) as (src, dst):
                dst.objects = [nombre]
            obj = dst.objects[0]
            bpy.context.scene.collection.objects.link(obj)
            return obj
        correr(nombre, armar, ref=None)


try:
    main()
except Exception:
    traceback.print_exc()
    FALLOS.append("excepción")

reparadas = [f for f in FILAS if f[1] == "reparada"]
print(f"\nSANAS TRAS REPARAR: {sum(f[2] for f in reparadas)} de {len(reparadas)}")
print("RESULTADO:", "TODO OK" if not FALLOS else f"{len(FALLOS)} FALLAS: {FALLOS}")
sys.exit(1 if FALLOS else 0)
