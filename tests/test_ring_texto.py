"""SiroBuilder v0.27.0: medidas absolutas del anillo y texto en relieve.

Uso (desde la raíz del repo, la carpeta que contiene `sirobuilder/`):

    blender -b --factory-startup --python tests/test_ring_texto.py

Sale con código 0 si todo pasa y 1 si algo falla.
"""

import math
import os
import sys
import traceback

import bmesh
import bpy
from mathutils import Vector

RAIZ = os.environ.get("SIRO_REPO", os.getcwd())
sys.path.insert(0, RAIZ)

FALLOS = []


def check(nombre, ok, detalle=""):
    print(f"  [{'OK ' if ok else 'FALLA'}] {nombre} {detalle}")
    if not ok:
        FALLOS.append(nombre)


def verts(obj):
    return [obj.matrix_world @ v.co for v in obj.data.vertices]


def abiertas(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    n = sum(1 for e in bm.edges if not e.is_manifold)
    bm.free()
    return n


def volumen(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    v = abs(bm.calc_volume())
    bm.free()
    return v


def anillo(**kw):
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    bpy.context.view_layer.objects.active = None
    bpy.ops.siro.ring_add()
    obj = bpy.context.active_object
    for k, v in kw.items():
        setattr(obj.siro_ring, k, v)
    return obj


def diam_int(obj):
    return 2.0 * min(math.hypot(v.x, v.z) for v in obj.data.vertices for v in [v.co])


def main():
    import sirobuilder
    sirobuilder.register()
    bpy.context.scene.unit_settings.system = 'METRIC'

    print("Anillo")
    a = anillo(top='NINGUNO', ancho=20.0)
    ys = [v.y for v in verts(a)]
    check("ancho 20 sin tope", abs(max(ys) - min(ys) - 20.0) < 1e-3, f"{max(ys) - min(ys):.3f}")

    a.siro_ring.talla = 'MEDIDA'
    a.siro_ring.diametro = 18.5
    check("∅ a medida 18,5", abs(diam_int(a) - 18.5) < 1e-3, f"{diam_int(a):.3f}")

    a.scale = (1.2, 1.2, 1.2)
    a.siro_ring.grosor = 2.0  # cualquier perilla reconstruye
    check("escala vuelve a 1", tuple(a.scale) == (1.0, 1.0, 1.0), str(tuple(a.scale)))
    check("escala bloqueada", all(a.lock_scale))
    check("∅ intacto tras escalar", abs(diam_int(a) - 18.5) < 1e-3, f"{diam_int(a):.3f}")

    # Abombado y confort recortan HACIA LOS CANTOS: el punto más alto del lomo y el
    # ∅ mínimo no se mueven, lo que cambia es cuánto metal hay.
    c = anillo(top='NINGUNO', perfil='CONFORT', confort=0.0)
    d0, v0 = diam_int(c), volumen(c)
    c.siro_ring.confort = 0.6
    check("confort quita metal del interior", volumen(c) < v0 - 5.0, f"{v0:.1f} → {volumen(c):.1f}")
    check("confort no toca el ∅", abs(diam_int(c) - d0) < 1e-3)

    m = anillo(top='NINGUNO', perfil='MEDIA_CANA', abombado=0.3, ancho=6.0)
    v0 = volumen(m)
    m.siro_ring.abombado = 1.2
    check("abombado mueve el lomo", volumen(m) < v0 - 20.0, f"{v0:.1f} → {volumen(m):.1f}")

    b = anillo(top='NINGUNO', perfil='BISELADO', bisel=0.0, ancho=6.0)
    v0 = volumen(b)
    b.siro_ring.bisel = 0.8
    check("bisel quita material (era igual al Plano hasta la v0.26.0)", volumen(b) < v0 - 10.0,
          f"{v0:.1f} → {volumen(b):.1f}")
    check("bisel cerrado", abiertas(b) == 0)
    check("anillo apply libera escala", bpy.ops.siro.ring_apply() == {'FINISHED'} and not any(b.lock_scale))

    print("Texto en la banda, por fuera")
    r = anillo(top='NINGUNO', ancho=6.0)
    vol_r = volumen(r)
    bpy.context.view_layer.objects.active = r
    r.select_set(True)
    bpy.ops.siro.texto_add()
    t = bpy.context.active_object
    p = t.siro_texto
    check("texto colgado del anillo", p.anillo is r and p.lugar == 'FUERA' and t.parent is r)
    p.texto = "LEO 2026"
    p.alto = 2.5
    check("texto cerrado", len(t.data.polygons) > 0 and abiertas(t) == 0, f"abiertas={abiertas(t)}")
    # La base del texto (z = -SOLAPE) tiene que quedar DENTRO del metal: radio menor
    # que la superficie en ese punto. Medido contra la superficie del aro sin texto.
    from sirobuilder.operators import texto as tx
    sup = tx._Superficie(p)
    flotan = 0
    for v in t.data.vertices:
        th = math.atan2(v.co.x, v.co.z)
        rv = math.hypot(v.co.x, v.co.z)
        if rv < sup(th, v.co.y) - 1e-4:
            continue  # está hundido: bien
        # El relieve sube por la NORMAL (v0.28.0), no por el radio: en el lomo de la
        # media caña se inclina. Lo que manda es la distancia a la superficie.
        if sup.arbol.find_nearest(v.co)[3] < p.profundidad + 1e-3:
            continue  # está entre la superficie y la cara de arriba
        flotan += 1
    check("nada sobre la cara de arriba", flotan == 0, f"{flotan}")
    hundidos = sum(1 for v in t.data.vertices
                   if math.hypot(v.co.x, v.co.z) < sup(math.atan2(v.co.x, v.co.z), v.co.y) - 0.1)
    check("la base muerde el metal", hundidos > 0, f"{hundidos} vértices bajo la superficie")
    r.siro_ring.grosor = 2.4  # el aro cambia: el texto se rehace solo
    sup2 = tx._Superficie(p)
    check("texto sigue al aro", any(abs(math.hypot(v.co.x, v.co.z) - (sup2(math.atan2(v.co.x, v.co.z), v.co.y) - tx.SOLAPE)) < 1e-3
                                    for v in t.data.vertices))
    v_recto = volumen(t)
    p.fundido = 0.25
    check("fundido: cerrado y con más metal al pie", abiertas(t) == 0 and volumen(t) > v_recto + 0.5,
          f"{v_recto:.2f} → {volumen(t):.2f} mm³")
    vol_r = volumen(r)
    res = bpy.ops.siro.texto_aplicar()
    check("fusionar", res == {'FINISHED'})
    check("relieve suma volumen y queda cerrado", volumen(r) > vol_r + 1.0 and abiertas(r) == 0,
          f"{vol_r:.1f} → {volumen(r):.1f}, abiertas={abiertas(r)}")
    check("el anillo quedó congelado", not r.siro_ring.activo)

    print("Texto grabado por dentro")
    g = anillo(top='NINGUNO', ancho=5.0)
    g.select_set(True)
    bpy.context.view_layer.objects.active = g
    bpy.ops.siro.texto_add()
    t = bpy.context.active_object
    t.siro_texto.lugar = 'DENTRO'
    t.siro_texto.operacion = 'GRABADO'
    t.siro_texto.texto = "Siempre"
    t.siro_texto.alto = 2.0
    t.siro_texto.fundido = 0.2
    check("grabado interior cerrado (con fundido)", abiertas(t) == 0)
    r_int = 17.2 / 2.0
    check("el grabado va contra el interior",
          all(math.hypot(v.co.x, v.co.z) < r_int + t.siro_texto.profundidad + 0.01 for v in t.data.vertices))
    vol_g = volumen(g)
    check("grabar", bpy.ops.siro.texto_aplicar() == {'FINISHED'})
    check("grabado resta volumen y queda cerrado", volumen(g) < vol_g - 0.5 and abiertas(g) == 0,
          f"{vol_g:.1f} → {volumen(g):.1f}")

    print("Texto en el plano, sobre un círculo")
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    bpy.context.view_layer.objects.active = None
    bpy.ops.siro.texto_add()
    t = bpy.context.active_object
    q = t.siro_texto
    q.alto = 1.5
    q.profundidad = 0.5
    q.trayectoria = 'CIRCULO'
    q.radio = 8.0
    base = [v.co for v in t.data.vertices]
    rs = [math.hypot(v.x, v.y) for v in base]
    check("letras por fuera del círculo", min(rs) > 8.0 - 0.05 and max(rs) < 8.0 + 1.5 + 0.3,
          f"r ∈ [{min(rs):.2f}, {max(rs):.2f}]")
    check("arriba del círculo (posición 0)", sum(v.y for v in base) > 0)
    check("plano cerrado", abiertas(t) == 0)
    q.lado = 'DENTRO'
    rs = [math.hypot(v.co.x, v.co.y) for v in t.data.vertices]
    check("letras por dentro", max(rs) < 8.0 + 0.05 and min(rs) > 8.0 - 1.5 - 0.3,
          f"r ∈ [{min(rs):.2f}, {max(rs):.2f}]")
    q.trayectoria = 'OVALO'
    check("óvalo cerrado", abiertas(t) == 0 and len(t.data.polygons) > 0)
    bpy.ops.curve.primitive_bezier_curve_add()
    curva = bpy.context.active_object
    q.curva = curva
    q.trayectoria = 'CURVA'
    check("curva propia", t.parent is curva and abiertas(t) == 0 and len(t.data.polygons) > 0)
    # Escalar la curva con `S` (lo que hizo Leo: la Bézier nace de 2 mm en una
    # escena en mm) no puede agrandar las letras: miden en mm absolutos.
    grueso = t.dimensions.z
    curva.scale = (15.0, 15.0, 15.0)
    bpy.context.view_layer.update()  # dispara el handler que sigue a la curva
    mw = t.matrix_world.to_scale()
    check("escalar la curva no escala el texto", max(abs(x - 1.0) for x in mw) < 1e-4
          and abs(t.dimensions.z - grueso) < 1e-3, f"escala {tuple(round(x, 3) for x in mw)}")
    antes = sum(v.co.y for v in t.data.vertices)
    bp = curva.data.splines[0].bezier_points[1]  # editar la curva: levantar una punta
    for k in ("co", "handle_left", "handle_right"):
        getattr(bp, k).y += 0.5
    curva.data.update_tag()  # lo que hace la interfaz al editar
    bpy.context.view_layer.update()
    despues = sum(v.co.y for v in t.data.vertices)
    check("editar la curva rehace el texto solo", abs(despues - antes) > 1.0, f"Σy {antes:.0f} → {despues:.0f}")
    q.texto = ""
    check("texto vacío no rompe", len(t.data.polygons) == 0)

    texto_al_girar()
    peso_y_pie()
    plano_con_nombre_ocupado()
    gemas()
    gema_svg()
    gema_ajustes()
    reparar_y_detalle()
    ahusado()
    fundido()
    formas_redondas()
    gema_hundida()


def texto_al_girar():
    """Girar el texto por un anillo con sello no lo deforma: el relieve conserva su
    alto en todo el ancho. Con el envoltorio polar viejo, sobre el sello solo
    5,6 de 12,4 mm quedaban a la profundidad pedida."""
    from mathutils.bvhtree import BVHTree
    print("Texto que gira por el sello")
    r = anillo(top='RECTANGULO')
    r.select_set(True)
    bpy.context.view_layer.objects.active = r
    bpy.ops.siro.texto_add()
    t = bpy.context.active_object
    p = t.siro_texto
    p.texto, p.alto, p.profundidad = "HHHHHH", 2.0, 0.4
    bm = bmesh.new()
    bm.from_mesh(r.data)
    arbol = BVHTree.FromBMesh(bm)
    bm.free()
    for grados in (0, 45, 90):
        p.angulo = math.radians(grados)
        a0 = p.angulo
        th = [(a0 + math.remainder(math.atan2(v.co.x, v.co.z) - a0, 2 * math.pi), arbol.find_nearest(v.co)[3])
              for v in t.data.vertices]
        todo = max(a for a, _d in th) - min(a for a, _d in th)
        arriba = [a for a, d in th if d > p.profundidad - 0.01]
        cubre = (max(arriba) - min(arriba)) / todo if arriba else 0.0
        check(f"relieve parejo a {grados}°", cubre > 0.9, f"cara de arriba cubre {cubre:.0%} del ancho")


def peso_y_pie():
    from sirobuilder.operators import weight
    from sirobuilder.ui import pie

    print("Peso en vivo")
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    bpy.ops.mesh.primitive_cube_add(size=10.0)
    cubo = bpy.context.active_object
    bpy.context.view_layer.update()  # el handler mide
    piezas, vol, abiertas_, pend = weight.lectura(bpy.context)
    check("cubo de 10 mm = 1000 mm³", piezas == [cubo] and abs(vol - 1000.0) < 1e-3 and not abiertas_ and not pend,
          f"{vol:.3f}")
    cubo.scale = (2.0, 1.0, 1.0)
    bpy.context.view_layer.update()
    check("la escala cuenta", abs(weight.lectura(bpy.context)[1] - 2000.0) < 1e-3)
    cubo.scale = (1.0, 1.0, 1.0)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='DESELECT')
    bpy.ops.object.mode_set(mode='OBJECT')
    cubo.data.polygons[0].select = True
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.delete(type='FACE')
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.update()
    check("malla abierta no da peso", weight.lectura(bpy.context)[2] == [cubo.name])
    check("plata 950 = 10,4012 g/cm³", abs(weight.metal(bpy.context.scene)[1] * 1000 - 10.4012) < 1e-4)

    print("Menú circular")
    faltan = [op for _i, _t, _ic, op, _p in pie.ACCIONES
              if not hasattr(getattr(bpy.ops, op.split(".")[0]), op.split(".")[1])]
    check("todas las acciones existen", not faltan, str(faltan))
    check("8 lugares con acción por defecto", len(pie.slots()) == 8 and all(s in pie._POR_ID for s in pie.slots()))


def plano_con_nombre_ocupado():
    """Un plano viejo fuera de la escena se quedaba con el nombre y Cortar no se
    habilitaba nunca (3-dic-2026)"""
    from sirobuilder.operators import cut, weight

    print("Plano de corte")
    huerfano = bpy.data.objects.new(cut.CUTTER_NAME, bpy.data.meshes.new("x"))
    huerfano.use_fake_user = True  # vivo fuera de la escena, como el que colgaba del fantasma
    bpy.ops.mesh.primitive_cube_add(size=10.0)
    bpy.ops.siro.add_cut_plane()
    check("el plano nace con su nombre exacto", bpy.context.active_object.name == cut.CUTTER_NAME,
          bpy.context.active_object.name)
    check("Cortar se habilita", bpy.ops.siro.cut.poll())
    check("el plano no se pesa", weight.lectura(bpy.context)[0] == [])
    bpy.ops.siro.cancel_cut()


def gemas():
    from sirobuilder.operators import gema, weight

    print("Gemas")
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    bpy.context.view_layer.objects.active = None
    bpy.ops.siro.gema_add()
    g = bpy.context.active_object
    p = g.siro_gema
    check("redondo de 6,5 mm en diamante ≈ 1 ct", 0.9 < gema.quilates(p) < 1.1, f"{gema.quilates(p):.3f} ct")
    p.proporcion_fija = False  # acá se fijan largo y ancho por separado
    for corte, *_ in gema.CORTES:
        p.corte = corte
        p.largo = 8.0
        p.ancho = 8.0 if corte == 'REDONDO' else 5.0
        xs = [v.co.x for v in g.data.vertices]
        ys = [v.co.y for v in g.data.vertices]
        ok = (abiertas(g) == 0 and volumen(g) > 0
              and abs(max(xs) - min(xs) - 8.0) < 0.02 and abs(max(ys) - min(ys) - p.ancho) < 0.05)
        ok = ok and abs(max(xs) - min(xs) - 8.0) < 1e-3 and abs(max(ys) - min(ys) - p.ancho) < 1e-3  # exacto
        check(f"{corte}: cerrada y mide lo pedido", ok,
              f"{max(xs) - min(xs):.3f} × {max(ys) - min(ys):.3f} · abiertas {abiertas(g)}")
        for engaste in ('GARRAS', 'BISEL'):
            p.engaste = engaste
            metal = gema.hijo(g, 'ENGASTE')
            check(f"{corte}: {engaste.lower()} cerrado", metal is not None and abiertas(metal) == 0)
        hueco = gema.hijo(g, 'ASIENTO')
        check(f"{corte}: asiento cerrado", hueco is not None and abiertas(hueco) == 0 and volumen(hueco) > volumen(g))

    p.engaste = 'GARRAS'
    p.corte = 'OVAL'
    ex, ey = p.exterior
    metal = gema.hijo(g, 'ENGASTE')
    mx = max(v.co.x for v in metal.data.vertices) - min(v.co.x for v in metal.data.vertices)
    my = max(v.co.y for v in metal.data.vertices) - min(v.co.y for v in metal.data.vertices)
    check("medida por fuera = la caja real de las garras, más grande que la piedra",
          abs(ex - mx) < 1e-4 and abs(ey - my) < 1e-4 and ex > p.largo and ey > p.ancho, f"{ex:.3f} × {ey:.3f}")
    p.engaste = 'NINGUNO'
    p.asiento = False
    check("sin engaste no quedan hijos", not g.children and p.exterior[0] == 0.0)

    print("Engastar")
    p.corte = 'REDONDO'
    p.largo = 6.0
    p.engaste = 'BISEL'
    p.asiento = True
    bpy.ops.mesh.primitive_cube_add(size=10.0, location=(0.0, 0.0, -5.0))
    cubo = bpy.context.active_object
    p.pieza = cubo
    bpy.context.view_layer.update()
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    g.select_set(True)
    bpy.context.view_layer.objects.active = g
    check("peso: la gema no es metal", weight.lectura(bpy.context)[0] == [])
    antes = volumen(cubo)
    res = bpy.ops.siro.gema_engastar()
    check("engastar termina", res == {'FINISHED'}, str(res))
    check("la pieza queda cerrada", abiertas(cubo) == 0)
    check("el asiento se restó y el bisel se sumó", abs(volumen(cubo) - antes) > 1.0, f"{antes:.1f} → {volumen(cubo):.1f}")
    check("no quedan engaste ni asiento", not g.children and not p.asiento and p.engaste == 'NINGUNO')
    # Lo más alto del cubo es la punta del bisel; sobre el filetín, dentro del
    # contorno, no hay metal (la mesa de la gema queda libre)
    adentro = [v for v in verts(cubo) if math.hypot(v.x, v.y) < 2.5 and v.z > 0.2]
    check("el bisel sube sobre el filetín", max(v.z for v in verts(cubo)) > 0.5)
    check("la mesa de la gema queda libre", not adentro, f"{len(adentro)} vértices encima")


_SVG_PRUEBA = """<svg xmlns="http://www.w3.org/2000/svg" width="40" height="30" viewBox="0 0 40 30">
  <g transform="translate(5,2)">
    <path d="M 0 26 L 15 0 L 30 26 Q 15 21 0 26 Z"/>
    <circle cx="15" cy="17" r="3"/>
  </g>
</svg>"""


def gema_svg():
    import tempfile
    from sirobuilder.operators import gema

    print("Gema con forma de SVG")
    ruta = os.path.join(tempfile.mkdtemp(), "piedra.svg")
    with open(ruta, "w") as f:
        f.write(_SVG_PRUEBA)
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    bpy.context.view_layer.objects.active = None
    bpy.ops.siro.gema_add()
    g = bpy.context.active_object
    p = g.siro_gema
    curvas, colecciones = len(bpy.data.curves), len(bpy.data.collections)
    res = bpy.ops.siro.gema_svg(filepath=ruta)
    check("carga el SVG", res == {'FINISHED'} and p.corte == 'SVG' and p.svg_nombre == "piedra.svg", str(res))
    check("no deja curvas ni colecciones del importador",
          len(bpy.data.curves) == curvas and len(bpy.data.collections) == colecciones)
    # el ancho sale de la proporción del dibujo al cargarlo (largo por defecto 6,5)
    check("toma el trazado grande con su proporción (30 × 26)", abs(p.ancho - 6.5 * 26 / 30) < 5e-3, f"{p.ancho:.3f}")
    p.largo = 8.0
    b = p.ancho / 2.0
    xs = [v.co.x for v in g.data.vertices]
    ys = [v.co.y for v in g.data.vertices]
    check("mide lo pedido", abs(max(xs) - min(xs) - 8.0) < 0.02 and abs(max(ys) - min(ys) - p.ancho) < 0.02,
          f"{max(xs) - min(xs):.3f} × {max(ys) - min(ys):.3f}")
    punta = [v for v in g.data.vertices if abs(v.co.x) < 1e-3 and abs(abs(v.co.y) - b) < 1e-3]
    check("la punta queda viva (vértice exacto)", bool(punta))
    check("cerrada", abiertas(g) == 0)
    check("3 puntas → 3 garras más", sum(1 for _q, ang in gema.esquinas(gema._contorno(p)) if ang < 100) == 3)
    p.engaste = 'GARRAS'
    check("garras cerradas", abiertas(gema.hijo(g, 'ENGASTE')) == 0)
    p.facetado = 'ESCALONADO'
    check("escalonada cerrada", abiertas(g) == 0 and volumen(g) > 0)
    bpy.data.objects.remove(g, do_unlink=True)


def gema_ajustes():
    from sirobuilder.operators import gema

    print("Gema: proporción, garras y material")
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    bpy.context.view_layer.objects.active = None
    bpy.ops.siro.gema_add()
    g = bpy.context.active_object
    p = g.siro_gema
    p.corte = 'OVAL'  # 1,4 : 1
    p.largo = 14.0
    check("proporción fija: el ancho sigue al largo", abs(p.ancho - 10.0) < 1e-3, f"{p.ancho:.3f}")
    p.ancho = 5.0
    check("y el largo sigue al ancho", abs(p.largo - 7.0) < 1e-3, f"{p.largo:.3f}")
    p.proporcion_fija = False
    p.largo = 9.0
    check("sin candado cada uno por su lado", abs(p.ancho - 5.0) < 1e-3)

    p.engaste = 'GARRAS'
    p.n_garras = 7
    check("7 garras: 7 perillas de giro", len(p.garras_giro) == 7)
    p.corte = 'PERA'
    check("pera con 7 garras: 7 + la de la punta", len(p.garras_giro) == 8)
    metal = gema.hijo(g, 'ENGASTE')
    antes = sorted(round(v.co.x, 4) for v in metal.data.vertices)
    p.garras_giro[0].giro = math.radians(20)
    despues = sorted(round(v.co.x, 4) for v in metal.data.vertices)
    check("el giro de una garra la mueve", antes != despues)
    check("garras cerradas", abiertas(metal) == 0)
    # palito con punta redonda: nada de la garra entra en la piedra
    a, b = gema._semiejes(p)
    P = [(x * 0.99, y * 0.99) for x, y in gema._contorno(p)]  # tangente = tocar, no entrar
    from mathutils.geometry import intersect_point_tri_2d
    adentro = 0
    for v in metal.data.vertices:
        if v.co.z > 0 and any(intersect_point_tri_2d(v.co.xy, Vector((0, 0)), Vector(P[i - 1]), Vector(P[i]))
                              for i in range(len(P))):
            adentro += 1
    check("las garras no muerden la piedra", adentro == 0, f"{adentro} vértices adentro")

    p.piedra = 'ESMERALDA'
    mat = g.data.materials[0]
    bsdf = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    check("material de gema: transmisión e índice de la piedra",
          bsdf.inputs["Transmission Weight"].default_value == 1.0
          and abs(bsdf.inputs["IOR"].default_value - 1.58) < 1e-6 and mat.diffuse_color[3] < 1.0)
    bpy.data.objects.remove(g, do_unlink=True)


def reparar_y_detalle():
    from sirobuilder.operators import repair

    print("Reparar")

    def malla(construir):
        bm = bmesh.new()
        construir(bm)
        me = bpy.data.meshes.new("rota")
        bm.to_mesh(me)
        bm.free()
        o = bpy.data.objects.new("rota", me)
        bpy.context.collection.objects.link(o)
        for x in list(bpy.context.selected_objects):
            x.select_set(False)
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        return o

    def encimados(bm):
        bmesh.ops.create_cube(bm, size=2)
        r = bmesh.ops.create_cube(bm, size=2)
        bmesh.ops.translate(bm, vec=(1, 0.5, 0.3), verts=r['verts'])
        bm.faces.ensure_lookup_table()
        bm.faces.remove(bm.faces[0])  # y un agujero
    o = malla(encimados)
    check("detecta los cruces", repair._cruces(o) > 0)
    bpy.ops.siro.repair()
    check("tapa y une lo encimado", abiertas(o) == 0 and repair._cruces(o) == 0)
    check("volumen = la unión de los dos cubos", abs(volumen(o) - 13.45) < 1e-3, f"{volumen(o):.3f}")
    o2 = malla(lambda bm: bmesh.ops.create_cube(bm, size=2))
    o2.data.polygons[0].select = True
    bm = bmesh.new()
    bm.from_mesh(o2.data)
    bm.faces.ensure_lookup_table()
    bm.faces.remove(bm.faces[0])
    bm.to_mesh(o2.data)
    bm.free()
    repair._por_voxeles(bpy.context, o2, 0.1)
    check("rehacer por vóxeles cierra", abiertas(o2) == 0 and len(o2.data.polygons) > 6)

    print("Detalle")
    bpy.ops.mesh.primitive_cube_add(size=10.0)
    e = bpy.context.active_object
    e.modifiers.new("sub", 'SUBSURF').levels = 3
    bpy.ops.object.modifier_apply(modifier="sub")  # 384 quads
    caras = len(e.data.polygons)
    e.siro_detalle = 4.0
    ev = e.evaluated_get(bpy.context.evaluated_depsgraph_get())
    check("×4 cuadruplica en vivo, sin tocar la malla", len(ev.data.polygons) == 4 * caras and len(e.data.polygons) == caras)
    e.siro_detalle = 0.5
    bpy.ops.siro.detalle_aplicar()
    tris = sum(len(q.vertices) - 2 for q in e.data.polygons)
    check("×0,5 aplicado ≈ la mitad de los triángulos", abs(tris - caras) < caras * 0.1, f"{tris} de {2 * caras}")
    check("después de aplicar no quedan modificadores", not e.modifiers and e.siro_detalle == 1.0,
          f"{[m.name for m in e.modifiers]} · {e.siro_detalle}")
    e.siro_detalle = 2.0
    bpy.ops.siro.detalle_cancelar()
    check("cancelar deja la malla como estaba", not e.modifiers and len(e.data.polygons) == len(e.data.polygons))


def ajustar(modo, lado, aplicar=True, **perillas):
    bpy.ops.siro.forma(modo=modo)
    o = bpy.context.active_object
    o.siro_forma_lado = lado
    for k, v in perillas.items():
        setattr(o, k, v)
    if aplicar:
        bpy.ops.siro.forma_aplicar()
    return o


def fundido():
    print("Fundir")
    bpy.ops.mesh.primitive_cube_add(size=10.0, location=(90.0, 0.0, 0.0))
    c = bpy.context.active_object
    ajustar('FUNDIR', 'NEG_Z', siro_forma_radio=2.0, aplicar=False)
    medio = lambda z: max(abs(v.co.x) for v in c.data.vertices if abs(v.co.z - z) < 1e-4)
    check("el pie se ensancha el radio, con la esquina en inglete",
          abs(medio(-5.0) - 7.0) < 1e-4 and abs(max(abs(v.co.y) for v in c.data.vertices) - 7.0) < 1e-4,
          f"{medio(-5.0):.4f}")
    check("a la altura del radio y arriba no cambia", abs(medio(-3.0) - 5.0) < 1e-4 and abs(medio(5.0) - 5.0) < 1e-4)
    check("sigue cerrada y suma volumen", abiertas(c) == 0 and volumen(c) > 1000.0, f"{volumen(c):.2f}")
    c.siro_forma_radio = 1.0
    check("cada cambio parte de la original", abs(medio(-5.0) - 6.0) < 1e-4, f"{medio(-5.0):.4f}")
    c.siro_forma_lado = 'POS_X'
    alto = max(v.co.z for v in c.data.vertices if v.co.x > 5.0 - 1e-4)
    check("en +X se ensancha la cara de ese lado", abs(alto - 6.0) < 1e-4, f"{alto:.4f}")
    bpy.ops.siro.forma_cancelar()
    check("cancelar devuelve el cubo", len(c.data.vertices) == 8 and abs(volumen(c) - 1000.0) < 1e-3
          and c.siro_forma_modo == 'NO' and c.siro_forma_orig is None)
    ajustar('FUNDIR', 'NEG_Z', siro_forma_radio=1.0, aplicar=False)
    c.data.vertices[0].co.x += 3.0  # otra herramienta toca la malla a mitad del ajuste
    tocada = [tuple(v.co) for v in c.data.vertices]
    c.siro_forma_radio = 2.0
    check("si otra cosa tocó la malla, no se pisa", tocada == [tuple(v.co) for v in c.data.vertices]
          and c.siro_forma_modo == 'NO')


def ahusado():
    print("Ahusar")
    bpy.ops.mesh.primitive_cube_add(size=10.0, location=(30.0, 0.0, 0.0))
    c = bpy.context.active_object
    ajustar('AHUSAR', 'POS_Z', siro_forma_punta=0.5)
    arriba = [v.co for v in c.data.vertices if v.co.z > 4.9]
    abajo = [v.co for v in c.data.vertices if v.co.z < -4.9]
    check("arriba queda igual", all(abs(abs(v.x) - 5.0) < 1e-5 and abs(abs(v.y) - 5.0) < 1e-5 for v in arriba))
    check("abajo a la mitad", all(abs(abs(v.x) - 2.5) < 1e-5 and abs(abs(v.y) - 2.5) < 1e-5 for v in abajo))
    check("tronco de pirámide: volumen exacto", abs(volumen(c) - 10 * (100 + 25 + 50) / 3) < 1e-3,
          f"{volumen(c):.3f}")
    # pieza con alturas intermedias: cada altura se achica en proporción
    bpy.ops.mesh.primitive_cylinder_add(radius=5.0, depth=10.0, location=(50.0, 0.0, 0.0))
    cil = bpy.context.active_object
    cil.modifiers.new("cortes", 'SUBSURF').subdivision_type = 'SIMPLE'
    ajustar('AHUSAR', 'POS_Z', siro_forma_punta=0.5)
    medio = [v.co for v in cil.data.vertices if abs(v.co.z) < 1e-4]
    check("a media altura queda en 3/4", medio and all(abs(math.hypot(v.x, v.y) - 3.75) < 0.05 for v in medio),
          f"{len(medio)} vértices a media altura")
    check("sigue cerrada", abiertas(cil) == 0 and not cil.modifiers)

    # girada 90° en X: su Z propio apunta a −Y de la escena (el bug de Leo, 8-dic)
    def girado(lado, local):
        bpy.ops.mesh.primitive_cube_add(size=10.0, location=(70.0, 0.0, 0.0), rotation=(math.radians(90), 0, 0))
        g = bpy.context.active_object
        bpy.context.scene.transform_orientation_slots[0].type = 'LOCAL' if local else 'GLOBAL'
        ajustar('AHUSAR', lado, siro_forma_punta=0.5)
        bpy.context.scene.transform_orientation_slots[0].type = 'GLOBAL'
        return [g.matrix_world @ v.co for v in g.data.vertices]

    w = girado('POS_Z', False)
    arriba = [v for v in w if v.z > 4.9]
    abajo = [v for v in w if v.z < -4.9]
    check("girada, escena +Z: arriba en pantalla queda igual",
          all(abs(abs(v.x - 70) - 5) < 1e-4 and abs(abs(v.y) - 5) < 1e-4 for v in arriba))
    check("girada, escena +Z: abajo a la mitad",
          all(abs(abs(v.x - 70) - 2.5) < 1e-4 and abs(abs(v.y) - 2.5) < 1e-4 for v in abajo))
    w = girado('NEG_Z', False)
    check("−Z: abajo queda igual y arriba a la mitad",
          all(abs(abs(v.x - 70) - 5) < 1e-4 for v in w if v.z < -4.9)
          and all(abs(abs(v.x - 70) - 2.5) < 1e-4 for v in w if v.z > 4.9))
    w = girado('POS_Z', True)
    # ejes de la pieza: su +Z es −Y de la escena; ese lado queda, +Y se achica
    check("ejes de la pieza: su +Z (−Y en escena) queda igual",
          all(abs(abs(v.x - 70) - 5) < 1e-4 and abs(abs(v.z) - 5) < 1e-4 for v in w if v.y < -4.9)
          and all(abs(abs(v.x - 70) - 2.5) < 1e-4 and abs(abs(v.z) - 2.5) < 1e-4 for v in w if v.y > 4.9))


def formas_redondas():
    from sirobuilder.ui import panels

    print("Formas con resolución")
    for _i, nombre, *_ in panels.PRIMITIVAS:
        bpy.ops.siro.primitiva(cual=nombre)
        o = bpy.context.active_object
        check(f"{nombre}: nace", o is not None and len(o.data.polygons) > 0)
    bpy.context.scene.siro_lados = 96
    bpy.ops.siro.primitiva(cual="Cilindro")
    c = bpy.context.active_object
    tapa = max(len(q.vertices) for q in c.data.polygons)
    check("cilindro con los lados del panel", tapa == 96, f"{tapa}")
    check("cilindro de 30 × 30 mm", all(abs(d - 30.0) < 1e-3 for d in c.dimensions))
    lisos = [q.use_smooth for q in c.data.polygons]
    check("sombreado suave en el costado", sum(lisos) >= 96)
    bpy.ops.siro.primitiva(cual="Cilindro", lados=200)
    tapa = max(len(q.vertices) for q in bpy.context.active_object.data.polygons)
    check("F9: lados a mano", tapa == 200, f"{tapa}")


def gema_hundida():
    from sirobuilder.operators import gema

    print("Engastar con la gema hundida")
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0.0, 80.0, 0.0))
    placa = bpy.context.active_object
    placa.scale = (20, 20, 6)
    bpy.ops.object.transform_apply(scale=True)  # tope en z = 3
    bpy.ops.siro.gema_add()
    g = bpy.context.active_object
    p = g.siro_gema
    p.largo = 8.0
    p.pieza = placa
    p.asiento = True
    g.location = (0.0, 80.0, 0.5)  # movida DESPUÉS de armar el asiento: la mesa queda 1 mm bajo la superficie
    bpy.ops.siro.gema_engastar()
    g.hide_set(True)
    dg = bpy.context.evaluated_depsgraph_get()
    r = bpy.context.scene.ray_cast(dg, Vector((0.0, 80.0, 50.0)), Vector((0, 0, -1)))
    check("la piedra queda a la vista, sin metal encima", not r[0] or r[1].z < 1.0,
          f"metal en z={r[1].z:.2f}" if r[0] else "")
    g.hide_set(False)

    print("Engastar como Restar")
    # el caso de Leo: la pieza anotada es otra (la activa al crear la gema)
    bpy.ops.mesh.primitive_cube_add(size=4, location=(0.0, 140.0, 0.0))
    otra = bpy.context.active_object
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0.0, 110.0, 0.0))
    placa = bpy.context.active_object
    placa.scale = (20, 20, 6)
    bpy.ops.object.transform_apply(scale=True)
    vol_otra, vol_placa = volumen(otra), volumen(placa)

    def nueva_gema(z):
        for o in list(bpy.context.selected_objects):
            o.select_set(False)
        bpy.context.view_layer.objects.active = None
        bpy.ops.siro.gema_add()
        g = bpy.context.active_object
        g.siro_gema.largo = 6.0
        g.siro_gema.pieza = otra
        g.siro_gema.asiento = False  # aunque no se vea, Engastar resta el hueco
        g.location = (0.0, 110.0, z)
        return g

    g = nueva_gema(2.5)
    bpy.ops.siro.gema_engastar()
    check("sin pieza seleccionada: corta la que toca, no la anotada",
          volumen(placa) < vol_placa - 1.0 and abs(volumen(otra) - vol_otra) < 1e-4)
    check("y queda anotada", g.siro_gema.pieza == placa)
    bpy.data.objects.remove(g, do_unlink=True)

    g = nueva_gema(30.0)  # flotando
    antes = volumen(placa)
    try:
        bpy.ops.siro.gema_engastar()
        avisa = False
    except RuntimeError as e:  # el reporte de error, en headless, llega como excepción
        avisa = "no toca" in str(e)
    check("flotando: avisa y no toca nada", avisa and abs(volumen(placa) - antes) < 1e-4
          and not g.siro_gema.asiento)
    g.location = (0.0, 110.0, 2.5)
    g.location.x = 5.0
    placa.select_set(True)  # gema activa + pieza seleccionada, como en Restar
    bpy.ops.siro.gema_engastar()
    check("con la pieza seleccionada: corta esa", volumen(placa) < antes - 1.0)

    # pieza con volumen 0 (un cubo y otro dado vuelta, en una sola malla): no se toca
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=10)
    r = bmesh.ops.create_cube(bm, size=10)
    bmesh.ops.translate(bm, vec=(3, 0, 0), verts=r['verts'])
    bmesh.ops.reverse_faces(bm, faces=[f for f in bm.faces if f.verts[0] in r['verts']])
    me = bpy.data.meshes.new("plana")
    bm.to_mesh(me)
    bm.free()
    plana = bpy.data.objects.new("plana", me)
    bpy.context.collection.objects.link(plana)
    plana.location = (0.0, 170.0, 0.0)
    caras = len(me.polygons)
    g = nueva_gema(5.0 - 1.0)
    g.location.y = 170.0
    plana.select_set(True)
    try:
        bpy.ops.siro.gema_engastar()
        avisa = False
    except RuntimeError as e:
        avisa = "Reparar" in str(e)
    check("pieza con volumen 0: avisa Reparar y no la destruye",
          avisa and len(plana.data.polygons) == caras and gema.hijo(g, "ASIENTO") is None,
          f"avisa={avisa} caras={len(plana.data.polygons)}/{caras} asiento={gema.hijo(g, 'ASIENTO')}")


try:
    main()
except Exception:
    traceback.print_exc()
    FALLOS.append("excepción")

print("\nRESULTADO:", "TODO OK" if not FALLOS else f"{len(FALLOS)} FALLAS: {FALLOS}")
sys.exit(1 if FALLOS else 0)
