"""SiroBuilder v0.37.0: punzón bajo tela (rombo) en el anillo vivo.

Uso (desde la raíz del repo, la carpeta que contiene `sirobuilder/`):

    blender -b --factory-startup --python tests/test_punzon.py

Con `SIRO_PUNZON_BASE=1` en el entorno, en vez de probar guarda la línea base del
invariante (los anillos SIN punzón) en `tests/datos/punzon_base.json`: se corre una
vez con el código de antes del punzón y el test la compara después.

Sale con código 0 si todo pasa y 1 si algo falla.
"""

import hashlib
import json
import math
import os
import sys
import traceback

import bmesh
import bpy

RAIZ = os.environ.get("SIRO_REPO", os.getcwd())
sys.path.insert(0, RAIZ)
BASE = os.path.join(RAIZ, "tests", "datos", "punzon_base.json")

FALLOS = []

# Los anillos de la línea base: con el punzón apagado tienen que salir idénticos.
CONFIGS = {
    "banda": dict(top='NINGUNO'),
    "default": dict(),
    "hexagono_relieve": dict(top='HEXAGONO', cabeza='RELIEVE', giro=0.5),
    "corazon_biselado": dict(top='CORAZON', perfil='BISELADO'),
    "ovalo_confort_512": dict(top='OVALO', perfil='CONFORT', segmentos='512'),
}


def check(nombre, ok, detalle=""):
    print(f"  [{'OK ' if ok else 'FALLA'}] {nombre} {detalle}")
    if not ok:
        FALLOS.append(nombre)


def abiertas(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    n = sum(1 for e in bm.edges if not e.is_manifold)
    bm.free()
    return n


def volumen(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    v = bm.calc_volume(signed=True)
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


def huella(obj):
    h = hashlib.sha256()
    for v in obj.data.vertices:
        h.update(("%.6f,%.6f,%.6f;" % tuple(v.co)).encode())
    return h.hexdigest()


def radio(v):
    return math.hypot(v.co.x, v.co.z)


def main():
    import sirobuilder
    sirobuilder.register()

    if os.environ.get("SIRO_PUNZON_BASE"):
        datos = {k: huella(anillo(**kw)) for k, kw in CONFIGS.items()}
        with open(BASE, "w") as f:
            json.dump(datos, f, indent=1)
        print(f"línea base guardada: {len(datos)} anillos → {BASE}")
        return

    from sirobuilder.operators import ring

    # (j) Funciones puras
    rombo = ring.contorno_top('ROMBO', 8.0, 6.0, 0.0, 0.0)
    check("distancia al centro del rombo = −inradio",
          abs(ring._dist_contorno(rombo, 0.0, 0.0) + 2.4) < 1e-9, f"{ring._dist_contorno(rombo, 0.0, 0.0)}")
    check("distancia afuera de la punta", abs(ring._dist_contorno(rombo, 5.0, 0.0) - 1.0) < 1e-9)
    for c in (-1.0, 0.0, 1.0):
        for sv, F in ((0.0, 0.0), (0.3, 0.0), (0.0, 0.5), (0.3, 0.5)):
            f, u_fin = ring._perfil_tela(2.0, sv, F, c)
            saltos = [abs(f(u + 1e-7) - f(u - 1e-7)) for u in (0.0, sv / 2.0, 1.0 - F / 2.0, u_fin)]
            check(f"perfil continuo c={c} s={sv} F={F}", max(saltos) < 1e-5 and abs(f(u_fin) - 1.0) < 1e-9
                  and f(-0.5) == 0.0, f"{max(saltos):.2e}")
    f, u_fin = ring._perfil_tela(2.0, 0.0, 0.0, -1.0)
    check("cintura −1 aterriza tangente", (f(1.0) - f(1.0 - 1e-4)) / 1e-4 < 1e-3)
    f, _ = ring._perfil_tela(2.0, 0.0, 0.0, 1.0)
    check("abombada +1 sale horizontal", f(1e-4) / 1e-4 < 1e-3)
    check("pared a plomo sin fundido: sin tela afuera", ring._tela_r(0.01, 10.0, 11.0, 0.0, 0.5, 0.0, None) is None)
    pie = ring._tela_r(0.5 - 1e-7, 10.0, 11.0, 0.0, 0.0, 0.5, None)
    check("media caña del pie continua", pie is not None and abs(pie - 10.0) < 1e-3
          and abs(ring._tela_r(1e-4, 10.0, 11.0, 0.0, 0.0, 0.5, None) - 10.5) < 0.02)

    # (a) Invariante: con el punzón apagado, nada cambia
    if not os.path.exists(BASE):
        check("línea base presente", False, BASE)
    else:
        with open(BASE) as f:
            base = json.load(f)
        for k, kw in CONFIGS.items():
            check(f"sin punzón idéntico: {k}", huella(anillo(**kw)) == base[k])

    r_int = ring.DIAMETRO['14'] / 2.0

    # (b) El rombo sobre la banda: 8 × 6 sobre una banda de 4, empuje 1, nítido
    sin = anillo(top='NINGUNO', ancho=4.0)
    v_sin = volumen(sin)
    b = anillo(top='NINGUNO', ancho=4.0, punzon=True)
    r_top = ring.r_banda(b.siro_ring, 0.0) + 1.0
    cara = [v.co for v in b.data.vertices if abs(v.co.z - r_top) < 1e-4]
    xs, ys = [c.x for c in cara], [c.y for c in cara]
    check("rombo cerrado", abiertas(b) == 0, f"abiertas={abiertas(b)}")
    check("rombo suma metal", volumen(b) > v_sin + 1.0, f"{v_sin:.1f} → {volumen(b):.1f}")
    check("cara 8 de largo", cara and abs(max(xs) - 4.0) < 0.05 and abs(min(xs) + 4.0) < 0.05,
          f"x {min(xs):.3f}..{max(xs):.3f}" if cara else "sin cara")
    check("cara 6 de ancho (la forma manda)", cara and abs(max(ys) - 3.0) < 0.05 and abs(min(ys) + 3.0) < 0.05,
          f"y {min(ys):.3f}..{max(ys):.3f}" if cara else "")
    check("nada pasa de la cara", max(v.co.z for v in b.data.vertices) < r_top + 1e-4)
    v_b = volumen(b)
    largo_b = max(xs) - min(xs)

    # (h) Redondo: el ∅ interior no cambia
    check("redondo: ∅ interior intacto", min(radio(v) for v in b.data.vertices) > r_int - 1e-4)
    d = anillo(top='NINGUNO', ancho=4.0, punzon=True, pz_desplazamiento=1.0)
    cara = [v.co for v in d.data.vertices if abs(v.co.z - r_top) < 1e-4]
    check("desplazado: cara corrida 1 mm", cara and abs((max(c.y for c in cara) + min(c.y for c in cara)) / 2 - 1.0) < 0.05)
    check("desplazado: cerrado", abiertas(d) == 0)
    check("desplazado: ∅ interior intacto", min(radio(v) for v in d.data.vertices) > r_int - 1e-4)

    # (c) Moverlo alrededor del aro
    c = anillo(top='NINGUNO', ancho=4.0, punzon=True, pz_angulo=math.pi / 2.0)
    r90 = ring.r_banda(c.siro_ring, math.pi / 2.0) + 1.0
    cara = [v.co for v in c.data.vertices if abs(v.co.x - r90) < 1e-4]
    check("a 90°: la cara mira a +X", len(cara) > 4 and max(v.co.x for v in c.data.vertices) < r90 + 1e-4,
          f"{len(cara)} vértices")
    check("a 90°: cerrado", abiertas(c) == 0)

    # (d) Suavizado
    s = anillo(top='NINGUNO', ancho=4.0, punzon=True, tela_suavizado=0.5)
    cara = [v.co for v in s.data.vertices if abs(v.co.z - r_top) < 1e-4]
    check("suavizado: cerrado", abiertas(s) == 0)
    check("suavizado: no sube la cara", max(v.co.z for v in s.data.vertices) < r_top + 1e-3)
    check("suavizado: redondea la arista", cara and max(c.x for c in cara) - min(c.x for c in cara) < largo_b - 0.1)

    # (e) Caída
    e = anillo(top='NINGUNO', ancho=4.0, punzon=True, tela_caida=2.0)
    check("caída: cerrado", abiertas(e) == 0)
    check("caída: la tela suma metal", volumen(e) > v_b + 1.0, f"{v_b:.1f} → {volumen(e):.1f}")
    e2 = anillo(top='NINGUNO', ancho=4.0, punzon=True, tela_caida=2.0, tela_suavizado=0.8)
    check("caída + suavizado: cerrado", abiertas(e2) == 0)

    # (f) Tensión
    t0 = anillo(top='NINGUNO', ancho=4.0, punzon=True, tela_modo='TENSION', tela_tension=0.0)
    check("tensión 0 = nítido", abs(volumen(t0) - v_b) < 1e-6)
    t1 = anillo(top='NINGUNO', ancho=4.0, punzon=True, tela_modo='TENSION', tela_tension=1.0)
    check("tensión 1: cerrado y distinto", abiertas(t1) == 0 and abs(volumen(t1) - v_b) > 1.0,
          f"{v_b:.1f} → {volumen(t1):.1f}")

    # (g) Hueco
    h = anillo(top='NINGUNO', ancho=4.0, punzon=True, tela_interior='HUECO')
    check("hueco: cerrado", abiertas(h) == 0, f"abiertas={abiertas(h)}")
    check("hueco: aliviana", volumen(h) < v_b - 1.0, f"{v_b:.1f} → {volumen(h):.1f}")
    abajo = [radio(v) for v in h.data.vertices if v.co.z < 0.0 and abs(v.co.y) < 1.9]
    check("hueco: el fondo sigue redondo", abajo and min(abajo) > r_int - 1e-4)
    h2 = anillo(top='NINGUNO', ancho=4.0, punzon=True, tela_interior='HUECO', tela_caida=2.0, tela_suavizado=0.5)
    check("hueco con caída: cerrado", abiertas(h2) == 0)

    # (k) Estirón: el rombo abre los cantos aunque su huella en esa sección no llegue
    def semiancho(obj, x_cara, r_top):
        th = math.atan(x_cara / r_top)
        ys = [abs(v.co.y) for v in obj.data.vertices if abs(math.atan2(v.co.x, v.co.z) - th) < 0.013]
        return max(ys) if ys else 0.0
    k3 = anillo(top='NINGUNO', ancho=4.0, punzon=True, pz_largo=10.0, pz_ancho=12.0, tela_caida=3.0)
    rt = ring.r_banda(k3.siro_ring, 0.0) + 1.0
    check("estirón: el canto se abre", semiancho(k3, 4.5, rt) > 2.2, f"{semiancho(k3, 4.5, rt):.3f}")
    check("estirón: cerrado", abiertas(k3) == 0)
    k0 = anillo(top='NINGUNO', ancho=4.0, punzon=True, pz_largo=10.0, pz_ancho=12.0, tela_fundido=0.0)
    check("nítido: el canto no se abre", abs(semiancho(k0, 4.5, rt) - 2.0) < 0.05, f"{semiancho(k0, 4.5, rt):.3f}")

    # (l) Sin pliegue en el pie
    def pliegues(obj, r_top):
        rb = ring.r_banda(obj.siro_ring, 0.0)
        V = obj.data.vertices
        n = 0
        for e in obj.data.edges:
            a_, b_ = V[e.vertices[0]].co, V[e.vertices[1]].co
            if e.use_edge_sharp and all(abs(q.y) < 3.7 and rb + 0.05 < math.hypot(q.x, q.z) < r_top - 0.3
                                        for q in (a_, b_)):
                n += 1
        return n
    lisa = anillo(top='NINGUNO', ancho=8.0, punzon=True, tela_caida=2.0, tela_curva=-1.0, tela_fundido=0.5)
    rt8 = ring.r_banda(lisa.siro_ring, 0.0) + 1.0
    dura = anillo(top='NINGUNO', ancho=8.0, punzon=True, tela_caida=2.0, tela_curva=0.0, tela_fundido=0.0)
    check("sin pliegue con cintura y fundido", pliegues(lisa, rt8) == 0, f"{pliegues(lisa, rt8)} aristas vivas")
    check("la carpa recta sí marca el pie", pliegues(dura, rt8) > 0, f"{pliegues(dura, rt8)}")

    # (m) Curva: más abombada, más metal
    vols = [volumen(anillo(top='NINGUNO', ancho=4.0, punzon=True, tela_caida=3.0, tela_fundido=0.0, tela_curva=c))
            for c in (-1.0, 0.0, 1.0)]
    check("curva: cintura < recta < abombada", vols[0] < vols[1] < vols[2], " < ".join(f"{v:.1f}" for v in vols))

    # (n) Media caña al pie de la pared a plomo
    n0 = anillo(top='NINGUNO', ancho=4.0, punzon=True, tela_fundido=0.0)
    n8 = anillo(top='NINGUNO', ancho=4.0, punzon=True, tela_fundido=0.8)
    check("fundido a plomo: cerrado y suma", abiertas(n8) == 0 and volumen(n8) > volumen(n0) + 0.5,
          f"{volumen(n0):.1f} → {volumen(n8):.1f}")

    # (i) Suma con un sello
    sello = anillo()
    v_sello = volumen(sello)
    i = anillo(punzon=True, pz_angulo=math.pi / 2.0)
    check("con sello: cerrado", abiertas(i) == 0)
    check("con sello: suma", volumen(i) > v_sello + 1.0, f"{v_sello:.1f} → {volumen(i):.1f}")

    # Girado y en detalle bajo, que es donde los cortes se cruzan
    for kw in (dict(pz_giro=0.6), dict(pz_giro=1.2, tela_caida=1.0), dict(segmentos='128', tela_suavizado=0.4),
               dict(perfil='BISELADO', tela_caida=1.5), dict(pz_largo=3.0, pz_ancho=2.0),
               dict(pz_largo=14.0, pz_ancho=14.0, ancho=8.0, tela_modo='TENSION', tela_tension=0.23, segmentos='512'),
               dict(tela_caida=2.0, tela_curva=1.0, tela_suavizado=0.5, tela_fundido=1.0)):
        g = anillo(**{**dict(top='NINGUNO', ancho=4.0, punzon=True), **kw})
        check(f"cerrado y positivo {kw}", abiertas(g) == 0 and volumen(g) > 0.0, f"abiertas={abiertas(g)}")


try:
    main()
except Exception:
    traceback.print_exc()
    FALLOS.append("excepción")

print("\nRESULTADO:", "TODO OK" if not FALLOS else f"{len(FALLOS)} FALLAS: {FALLOS}")
sys.exit(1 if FALLOS else 0)
