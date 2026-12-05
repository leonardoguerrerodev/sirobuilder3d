"""SiroBuilder v0.32.0: forma propia de la gema desde un SVG o cualquier imagen.

Uso (desde la raíz del repo, la carpeta que contiene `sirobuilder/`):

    blender -b --factory-startup --python tests/test_forma_imagen.py

Sale con código 0 si todo pasa y 1 si algo falla.
"""

import os
import sys
import tempfile
import traceback

import bpy
import numpy as np

RAIZ = os.environ.get("SIRO_REPO", os.getcwd())
sys.path.insert(0, RAIZ)

FALLOS = []
DIR = tempfile.mkdtemp()


def check(nombre, ok, detalle=""):
    print(f"  [{'OK ' if ok else 'FALLA'}] {nombre} {detalle}")
    if not ok:
        FALLOS.append(nombre)


def imagen(nombre, mascara, alpha=True, formato='PNG'):
    """Guarda `mascara` (alto × ancho, bool, fila 0 abajo): con alpha, la forma
    blanca sobre transparente; sin alpha, la forma negra sobre fondo blanco."""
    h, w = mascara.shape
    px = np.ones((h, w, 4), np.float32)
    if alpha:
        px[..., 3] = mascara
    else:
        px[mascara, :3] = 0.0
    img = bpy.data.images.new(nombre, w, h, alpha=alpha)
    img.pixels.foreach_set(px.ravel())
    ext = {'PNG': '.png', 'JPEG': '.jpg'}[formato]
    ruta = os.path.join(DIR, nombre + ext)
    # save() de una imagen generada guarda su búfer en blanco: save_render
    # escribe los píxeles, con el formato de la escena
    ajustes = bpy.context.scene.render.image_settings
    ajustes.file_format = formato
    ajustes.color_mode = 'RGBA' if alpha else 'RGB'
    img.save_render(ruta)
    bpy.data.images.remove(img)
    return ruta


def grilla(n=512):
    y, x = np.mgrid[0:n, 0:n]
    return x + 0.5, y + 0.5


def triangulo():
    x, y = grilla()
    A, B, C = (256, 460), (56, 80), (456, 80)

    def lado(P, Q):
        return (Q[0] - P[0]) * (y - P[1]) - (Q[1] - P[1]) * (x - P[0])
    return (lado(A, B) >= 0) & (lado(B, C) >= 0) & (lado(C, A) >= 0)


def gema_nueva():
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    bpy.context.view_layer.objects.active = None
    bpy.ops.siro.gema_add()
    return bpy.context.active_object


def main():
    import sirobuilder
    sirobuilder.register()
    from sirobuilder.operators import gema

    def puntas(p, tope):
        return [a for _q, a in gema.esquinas(gema._contorno(p)) if a < tope]

    print("(a) Triángulo PNG con transparencia")
    g = gema_nueva()
    p = g.siro_gema
    res = bpy.ops.siro.gema_svg(filepath=imagen("triangulo", triangulo()))
    check("carga", res == {'FINISHED'} and p.forma_propia and p.corte == 'SVG', str(res))
    check("3 puntas (< 100°)", len(puntas(p, 100)) == 3, str(puntas(p, 155)))

    print("(b) Círculo PNG con transparencia")
    x, y = grilla()
    g = gema_nueva()
    p = g.siro_gema
    res = bpy.ops.siro.gema_svg(filepath=imagen("circulo", (x - 256) ** 2 + (y - 256) ** 2 <= 200 ** 2))
    prop = g.get(gema.SVG_PROPORCION, 0)
    check("carga", res == {'FINISHED'}, str(res))
    check("sin esquinas falsas (< 155°)", not puntas(p, 155), str(puntas(p, 155)))
    check("proporción 1:1", 0.98 <= prop <= 1.02, f"{prop:.3f}")

    print("(c) Rectángulo 2:1 negro sobre blanco, JPG sin transparencia")
    rect = (np.abs(x - 256) <= 200) & (np.abs(y - 256) <= 100)
    ruta = imagen("rectangulo", rect, alpha=False, formato='JPEG')
    P, hubo_alpha = gema.contorno_imagen(ruta, bpy.context.scene.siro_dm_tolerancia)
    check("avisa que adivinó el fondo", P is not None and not hubo_alpha)
    g = gema_nueva()
    res = bpy.ops.siro.gema_svg(filepath=ruta)
    prop = g.get(gema.SVG_PROPORCION, 0)
    check("carga", res == {'FINISHED'}, str(res))
    check("proporción 2:1", 1.95 <= prop <= 2.05, f"{prop:.3f}")

    print("(d) Imagen vacía")
    g = gema_nueva()
    try:
        res = bpy.ops.siro.gema_svg(filepath=imagen("vacia", np.zeros((64, 64), bool)))
    except RuntimeError as e:  # el report de ERROR sube como excepción en background
        res = {'CANCELLED'} if "forma" in str(e) else str(e)
    check("se niega", res == {'CANCELLED'}, str(res))
    check("no marca la forma propia", not g.siro_gema.forma_propia)

    print("(e) Marcar y desmarcar la casilla")
    g = gema_nueva()
    p = g.siro_gema
    p.corte_lista = 'PERA'
    check("la lista cambia el corte", p.corte == 'PERA', p.corte)
    p.forma_propia = True
    check("marcada → forma propia", p.corte == 'SVG' and p.forma_propia)
    check("la lista recuerda el corte de antes", p.corte_lista == 'PERA', p.corte_lista)
    p.forma_propia = False
    check("desmarcada → vuelve a la pera", p.corte == 'PERA', p.corte)
    check("la lista no ofrece la forma propia",
          'SVG' not in [i.identifier for i in p.bl_rna.properties["corte_lista"].enum_items])

    print("(f) SVG sigue cargando")
    svg = os.path.join(DIR, "piedra.svg")
    with open(svg, "w") as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" width="40" height="30" viewBox="0 0 40 30">'
                '<path d="M5 28 L20 2 L35 28 Z" fill="black"/></svg>')
    g = gema_nueva()
    res = bpy.ops.siro.gema_svg(filepath=svg)
    check("carga el SVG", res == {'FINISHED'} and g.siro_gema.svg_nombre == "piedra.svg", str(res))
    check("filtro de archivos con imágenes", all(e in bpy.ops.siro.gema_svg.get_rna_type().properties["filter_glob"].default
                                               for e in ("*.svg", "*.png", "*.jpg")))


try:
    main()
except Exception:
    traceback.print_exc()
    FALLOS.append("excepción")

print("\nRESULTADO:", "TODO OK" if not FALLOS else f"{len(FALLOS)} FALLAS: {FALLOS}")
sys.exit(1 if FALLOS else 0)
