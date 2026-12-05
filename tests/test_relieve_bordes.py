"""SiroBuilder: el relieve de una silueta nítida arma su pared siguiendo la curva.

    blender -b --factory-startup --python tests/test_relieve_bordes.py

Un círculo negro sobre blanco: la pared del relieve tiene que mirar hacia afuera
del círculo (no solo hacia ±X/±Y como la escalera de la grilla), con cantos vivos,
y Aplicar relieve tiene que dar una pieza cerrada y sin cruces.
"""

import math
import os
import sys
import tempfile
import traceback

import bpy
import numpy as np

sys.path.insert(0, os.environ.get("SIRO_REPO", os.getcwd()))
FALLOS = []


def check(nombre, ok, detalle=""):
    print(f"  [{'OK ' if ok else 'FALLA'}] {nombre} {detalle}")
    if not ok:
        FALLOS.append(nombre)


def desvio_pared(obj):
    """Percentil 90 del ángulo (°) entre la normal de cada triángulo de pared y la dirección radial"""
    e = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    m = e.to_mesh()
    m.calc_loop_triangles()
    co = np.empty(len(m.vertices) * 3, np.float32)
    m.vertices.foreach_get('co', co)
    co = co.reshape(-1, 3)
    tv = np.empty(len(m.loop_triangles) * 3, np.int32)
    m.loop_triangles.foreach_get('vertices', tv)
    e.to_mesh_clear()
    P = co[tv.reshape(-1, 3)]
    # solo la pared del círculo (radio 0,6 en local): el marco de la placa, que
    # con fondo blanco también cae en su última celda, corre según X e Y
    pared = ((P[:, :, 2].max(1) - P[:, :, 2].min(1)) > 0.3) & (np.linalg.norm(P.mean(1)[:, :2], axis=1) < 0.8)
    P = P[pared]
    nrm = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])[:, :2]
    rad = P.mean(1)[:, :2]
    cos = np.abs((nrm * rad).sum(1)) / (np.linalg.norm(nrm, axis=1) * np.linalg.norm(rad, axis=1) + 1e-30)
    ang = np.degrees(np.arccos(np.clip(cos, 0, 1)))
    # serrucho: diferencia de orientación entre triángulos de pared vecinos (ordenados por ángulo polar)
    h = nrm / (np.linalg.norm(nrm, axis=1)[:, None] + 1e-30)
    orden = np.argsort(np.arctan2(rad[:, 1], rad[:, 0]))
    salto = np.degrees(np.arccos(np.clip(np.abs((h[orden] * np.roll(h[orden], -1, 0)).sum(1)), 0, 1)))
    print(f"    p90 radial {np.percentile(ang, 90):.1f}°, serrucho p90 {np.percentile(salto, 90):.1f}°")
    return float(np.percentile(ang, 90)), int(pared.sum())


def main():
    import sirobuilder
    sirobuilder.register()
    from sirobuilder.operators import depthmap_relief as dr, repair

    n = 1024
    y, x = np.mgrid[0:n, 0:n] + 0.5
    px = np.ones((n, n, 4), np.float32)
    px[(x - n / 2) ** 2 + (y - n / 2) ** 2 <= (0.3 * n) ** 2, :3] = 0.0
    img = bpy.data.images.new("circulo", n, n)
    img.pixels.foreach_set(px.ravel())
    ruta = os.path.join(tempfile.mkdtemp(), "circulo.png")
    bpy.context.scene.render.image_settings.file_format = 'PNG'
    img.save_render(ruta)
    bpy.data.images.remove(img)
    img = bpy.data.images.load(ruta)

    o = dr.crear_relieve(bpy.context, img)
    o.modifiers[dr.DISP_MOD].texture.filter_size = 2.0
    dr.ajustar_bordes(bpy.context, o)  # Suavizado bajo, como lo usa Leo: el peor caso
    desvio, caras = desvio_pared(o)
    check("la pared mira hacia afuera del círculo (p90 < 15°; sin ajuste da 37°)", desvio < 15, f"{desvio:.1f}° en {caras} triángulos")
    vivas = sum(1 for v in o.data.attributes["sharp_edge"].data if v.value)
    check("cantos vivos marcados", vivas > 0, str(vivas))
    check("sombreado suave", all(p.use_smooth for p in o.data.polygons[:100]))

    # sin ajuste, la misma pared es una escalera: el test tiene que poder fallar
    guardada = dr.ajustar_bordes
    dr.ajustar_bordes = lambda *a, **k: None
    o2 = dr.crear_relieve(bpy.context, img)
    o2.modifiers[dr.DISP_MOD].texture.filter_size = 2.0
    dr.ajustar_bordes = guardada
    desvio2, _ = desvio_pared(o2)
    check("sin el ajuste se ve la escalera (control)", desvio2 > 30, f"{desvio2:.1f}°")
    bpy.data.objects.remove(o2)

    for ob in list(bpy.context.selected_objects):
        ob.select_set(False)
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.siro.apply_relief()
    check("aplicado: cerrado y sin cruces", repair._nonmanifold_edges(o) == 0 and repair._cruces(o) == 0)
    check("aplicado: volumen positivo", repair._estado(o)[2] > 0, f"{repair._estado(o)[2]:.2f}")
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(o.data)
    canto = [e for e in bm.edges if e.is_manifold and e.calc_face_angle(0.0) > math.radians(30)]
    sin_marca = sum(1 for e in canto if e.smooth)
    bm.free()
    check("aplicado: todos los cantos vivos (si no, dientes en el contorno)", canto and sin_marca == 0,
          f"{sin_marca} de {len(canto)} sin marcar")


try:
    main()
except Exception:
    traceback.print_exc()
    FALLOS.append("excepción")

print("\nRESULTADO:", "TODO OK" if not FALLOS else f"{len(FALLOS)} FALLAS: {FALLOS}")
sys.exit(1 if FALLOS else 0)
