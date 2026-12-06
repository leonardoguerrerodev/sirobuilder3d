"""Texto en relieve o grabado: sobre una curva en el plano, o envuelto en la banda.

Igual que el anillo, es una malla VIVA reconstruida desde perillas. La curva de
texto de Blender pone las letras —fuente, espaciado, kerning—; acá sólo se pasa a
malla, se subdivide, se le da espesor y se DOBLA vértice a vértice:

- `PLANO`:  la línea base sigue una trayectoria (recta, círculo, óvalo o una curva
  propia) parametrizada por largo de arco: `P(s) + y·N(s)`.
- `FUERA`:  las letras se enrollan sobre la banda. El radio de la superficie se
  MIDE con un rayo contra la malla del anillo en cada (ángulo, posición en el
  dedo), así que siguen la media caña, el refuerzo y el sello tal cual son.
- `DENTRO`: lo mismo contra la cara interior, en espejo para que se lea desde
  adentro: la grabación de las argollas.
- `PLANO` + trayectoria `BORDE`: rodea un contorno LEÍDO de la pieza —su borde,
  un agujero— o de otra (la gema, su bisel), a `margen` del contorno, y se apoya
  en la superficie con un rayo vertical: sigue un bisel o una cara abombada. Es el
  texto de los anillos de graduación alrededor de la piedra.
- `CANTO`: en la pared de una pieza plana —el canto de una moneda, la pared del
  agujero de un donut—, leído desde afuera.

Todo con la API de datos (curva sin enlazar + bmesh + BVH): sin `bpy.ops`, así
que corre seguro desde un callback `update=`. Probado: la curva de texto sin
enlazar pasa a malla y extruida queda cerrada.
"""

import array
import bisect
import math
import os

import bmesh
import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

from . import ring

# Cuánto se mete el texto DEL OTRO LADO de la superficie, en mm: el relieve se
# hunde esto en el metal y el grabado asoma esto afuera. Sin solape el boolean se
# encuentra con dos caras coplanares y deja astillas o no hace nada.
SOLAPE = 0.3

LUGARES = (
    ('PLANO', "En el plano", "Sobre una cara plana —sello, colgante, placa— siguiendo una trayectoria"),
    ('FUERA', "Banda por fuera", "Envuelto en la banda, con el relieve hacia afuera"),
    ('DENTRO', "Banda por dentro", "En la cara interior, leído desde adentro: la grabación de las argollas"),
    # al final: los .blend guardan el número de la opción
    ('CANTO', "Canto de la pieza", "En la pared de una pieza plana —el canto de una moneda, la pared del "
                                   "agujero de un donut—, leído desde afuera"),
)

TRAYECTORIAS = (
    ('RECTA', "Recta", "Una línea recta"),
    ('CIRCULO', "Círculo", "Sobre un círculo de `Radio`: con poco texto es un arco"),
    ('OVALO', "Óvalo", "Sobre un óvalo de `Largo` × `Ancho`"),
    ('CURVA', "Curva propia", "Sobre una curva que dibujes. El texto se cuelga de ella"),
    ('BORDE', "Borde de la pieza", "Rodea un contorno de la pieza —el borde, un agujero— o de otra, como la "
                                   "gema o su bisel, y se apoya en la superficie: sigue biseles y abombados"),
)

LADOS_BORDE = (
    ('AUTO', "Automático", "Hacia el metal: adentro del borde exterior, afuera de un agujero o de la gema"),
    ('FUERA', "Afuera", "Por fuera del contorno: alrededor de un labio levantado, una isla o la pieza entera"),
    ('DENTRO', "Adentro", "Por dentro del contorno"),
)

CARAS = (
    ('ARRIBA', "Arriba", "En la cara de arriba de la pieza"),
    ('ABAJO', "Abajo (reverso)", "En la cara de abajo, espejado para que se lea desde abajo: el reverso de un colgante"),
)

# «Dónde» en UNA lista para la interfaz: une `lugar` y `trayectoria` con get/set,
# no se guarda. El número de cada opción es el que devuelve `_get_donde`.
DONDE = (
    ('RECTA', "Recta", "Una línea recta sobre la cara", 'IPO_LINEAR', 0),
    ('CIRCULO', "Círculo", "Sobre un círculo de Radio", 'MESH_CIRCLE', 1),
    ('OVALO', "Óvalo", "Sobre un óvalo de Largo × Ancho", 'MESH_CAPSULE', 2),
    ('CURVA', "Curva propia", "Sobre una curva que dibujes. El texto se cuelga de ella", 'CURVE_BEZCURVE', 3),
    ('BORDE', "Borde de la pieza", TRAYECTORIAS[4][2], 'MOD_OUTLINE', 4),
    None,
    ('FUERA', "Banda por fuera", LUGARES[1][2], 'MESH_TORUS', 5),
    ('DENTRO', "Banda por dentro", LUGARES[2][2], 'MESH_TORUS', 6),
    None,
    ('CANTO', "Canto de la pieza", LUGARES[3][2], 'MESH_CYLINDER', 7),
)


def _get_donde(self):
    if self.lugar == 'PLANO':
        return _num(TRAYECTORIAS, self.trayectoria)
    return {'FUERA': 5, 'DENTRO': 6, 'CANTO': 7}[self.lugar]


def _set_donde(self, valor):
    # por clave: el update= de `donde` reconstruye una sola vez
    if valor <= 4:
        self["lugar"] = _num(LUGARES, 'PLANO')
        self["trayectoria"] = valor
    else:
        self["lugar"] = _num(LUGARES, {5: 'FUERA', 6: 'DENTRO', 7: 'CANTO'}[valor])


# Avisos de la última reconstrucción, por nombre de objeto: los lee el panel. En
# un dict y no en el objeto porque escribir datos desde un `draw` o un `update=`
# arma bucles de redibujado (ver `panels.poner`).
_info = {}

# Letras sólidas planas de la última reconstrucción, por objeto: (clave, bmesh, ancho).
# Ver `construir`. ponytail: los textos borrados dejan su entrada; pesa poco.
_planas = {}
# BVH del anillo por malla y estado: ver `_Superficie`.
_arboles = {}

LADOS = (
    ('FUERA', "Por fuera", "Las letras por fuera de la curva, leídas por arriba"),
    ('DENTRO', "Por dentro", "Las letras por dentro de la curva. Con `Posición` en 180° se leen por abajo, como el borde de una moneda"),
)

OPERACIONES = (
    ('RELIEVE', "Relieve", "Las letras sobresalen: se fusionan con la pieza"),
    ('GRABADO', "Grabado", "Las letras se hunden: se restan de la pieza"),
)


# ---------------------------------------------------------------- letras planas

def _curva_a_bmesh(cuerpo, fuente, espaciado):
    """Malla plana (z = 0) del texto a tamaño 1. La curva temporal no se enlaza."""
    cu = bpy.data.curves.new("_siro_texto", 'FONT')
    ob = None
    try:
        cu.body = cuerpo
        if fuente is not None:
            cu.font = fuente
        cu.size = 1.0
        cu.space_character = espaciado
        ob = bpy.data.objects.new("_siro_texto", cu)
        me = ob.to_mesh()
        bm = bmesh.new()
        bm.from_mesh(me)
        ob.to_mesh_clear()
    finally:
        if ob is not None:
            bpy.data.objects.remove(ob)
        bpy.data.curves.remove(cu)
    return bm


def _alto_mayuscula(fuente):
    """Alto de una «H» a tamaño 1: el `Alto` de la perilla es el de la mayúscula,
    que es lo que se mide en la pieza, y no el cuerpo tipográfico."""
    bm = _curva_a_bmesh("H", fuente, 1.0)
    ys = [v.co.y for v in bm.verts]
    bm.free()
    return (max(ys) - min(ys)) if ys else 0.7


def _centrado(p):
    """Letras centradas en su franja (banda, canto, borde) o apoyadas en la línea base."""
    return p.lugar != 'PLANO' or p.trayectoria == 'BORDE'


def _letras(p, espaciado=None):
    """bmesh plano del texto, a escala: `x` centrado, `y` = 0 en la línea base."""
    bm = _curva_a_bmesh(p.texto, p.fuente, p.espaciado if espaciado is None else espaciado)
    if not bm.verts:
        return bm
    k = p.alto / max(1e-6, _alto_mayuscula(p.fuente))
    xs = [v.co.x for v in bm.verts]
    cx = (min(xs) + max(xs)) / 2.0
    # En la banda, el canto y el borde el texto va centrado en su franja: así
    # `Girar` lo da vuelta sin sacarlo de ella. En el plano se apoya en la línea
    # base, como cualquier texto sobre una curva.
    dy = -p.alto / 2.0 if _centrado(p) else 0.0
    for v in bm.verts:
        v.co = Vector(((v.co.x - cx) * k, v.co.y * k + dy, 0.0))
    return bm


def _subdividir(bm, paso, eje):
    """Corta la malla plana cada `paso` mm sobre `eje` (0 = x, 1 = y).

    Sin esto una letra larga —el palo de una «L» de 3 mm— tiene dos vértices y al
    doblarla queda como una cuerda: se despega del aro por el medio."""
    cos = [v.co[eje] for v in bm.verts]
    lo, hi = min(cos), max(cos)
    no = Vector((1.0, 0.0, 0.0)) if eje == 0 else Vector((0.0, 1.0, 0.0))
    n = int((hi - lo) / paso)
    for i in range(1, n + 1):
        co = Vector((0.0, 0.0, 0.0))
        co[eje] = lo + i * paso
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
                               plane_co=co, plane_no=no)


def _extruir(bm, solape, alto, fundido, pasos=6):
    """Sólido de `-solape` a `alto` con la base FUNDIDA en un cuarto de círculo.

    Sin fundido es un prisma: la letra choca con la pieza a 90°. Con fundido de
    radio `f`, a la altura `h` sobre la superficie el contorno está corrido hacia
    afuera `f - √(f² - (f - h)²)`: vale `f` en la superficie y 0 en `h = f`, y la
    pared baja curvándose hasta quedar tangente a la pieza —un filete—. Bajo la
    superficie (el solape) sigue ensanchado, para que el boolean muerda.

    Se arma el prisma, se corta la pared en anillos a cada altura y cada vértice
    del contorno se corre por su normal en planta. `inset_region` no sirvió: sobre
    un contorno suelto el outset no ensancha nada y los insets se disparaban
    (medido: 10 mm³ de letra pasaban a 2700).
    El grabado usa el MISMO sólido dado vuelta (ver `construir`): ahí el fundido
    redondea el borde del corte, que es el mismo cuarto de círculo en espejo.
    """
    f = max(0.0, min(fundido, alto))
    normales = _normales_borde(bm) if f > 0.0 else {}
    for v in bm.verts:
        v.co.z = -solape
    _subir(bm, bm.faces[:], alto)
    if f <= 0.0:
        return
    for h in [0.0] + [f * k / pasos for k in range(1, pasos)]:
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
                               plane_co=Vector((0.0, 0.0, h)), plane_no=Vector((0.0, 0.0, 1.0)))
    # Los vértices de la pared están en la misma planta que el del contorno que
    # los generó, pero no al bit: buscar por coordenada redondeada dejaba algunos
    # sin correr y la base salía en dientes de sierra. Un KD-tree con tolerancia no.
    arbol = KDTree(len(normales))
    lista = list(normales.items())
    for i, (xy, _) in enumerate(lista):
        arbol.insert((xy[0], xy[1], 0.0), i)
    arbol.balance()
    for v in bm.verts:
        _, i, dist = arbol.find((v.co.x, v.co.y, 0.0))
        if i is None or dist > 1e-4:
            continue
        n = lista[i][1]
        h = min(max(v.co.z, 0.0), f)
        d = f - math.sqrt(max(0.0, f * f - (f - h) * (f - h)))
        v.co.x += n.x * d
        v.co.y += n.y * d


def _normales_borde(bm):
    """Normal hacia afuera, en planta, de cada vértice del contorno de las letras.

    En los agujeros (la «o», la «e») apunta hacia el agujero: el fundido lo achica,
    que es lo que hace el metal. Con inglete —el corrimiento se mide perpendicular
    a los dos lados— pero topado al doble, para que una punta aguda (la «A», la
    «V») no salga disparada."""
    juntas = {}
    for e in bm.edges:
        if not e.is_boundary:
            continue
        a, b = e.verts
        d = (b.co - a.co).xy
        if d.length < 1e-9:
            continue
        n = Vector((d.y, -d.x)).normalized()
        medio = (a.co.xy + b.co.xy) / 2.0
        if n.dot(e.link_faces[0].calc_center_median().xy - medio) > 0.0:
            n = -n
        for v in (a, b):
            juntas.setdefault(v, []).append(n)
    out = {}
    for v, ns in juntas.items():
        suma = Vector((0.0, 0.0))
        for n in ns:
            suma += n
        if suma.length < 1e-9:
            continue
        m = suma.normalized()
        out[(v.co.x, v.co.y)] = m / max(0.5, min(n.dot(m) for n in ns))
    return out


def _subir(bm, region, z):
    """Extruye `region` hasta la altura `z` y devuelve la tapa nueva.

    La región original queda abajo; de lo que devuelve extrude, la tapa son las
    caras con TODOS sus vértices nuevos (las paredes mezclan nuevos y viejos)."""
    r = bmesh.ops.extrude_face_region(bm, geom=region)
    nuevos = {e for e in r['geom'] if isinstance(e, bmesh.types.BMVert)}
    for v in nuevos:
        v.co.z = z
    return [e for e in r['geom'] if isinstance(e, bmesh.types.BMFace) and all(v in nuevos for v in e.verts)]


# ---------------------------------------------------------------- trayectorias

def _polilinea(p):
    """(puntos 2D, cerrada) de la trayectoria del modo PLANO, en el sentido de lectura.

    Los cerrados arrancan en `posicion` (0 = arriba) y giran en sentido horario:
    así la normal izquierda apunta hacia AFUERA y el texto se lee por arriba. `Por
    dentro` los recorre al revés: la normal apunta al centro. Para leer por abajo
    (el borde de abajo de una moneda): `Por dentro` con `Posición` en 180°."""
    t = p.trayectoria
    if t in ('CIRCULO', 'OVALO'):
        a, b = (p.radio, p.radio) if t == 'CIRCULO' else (p.ovalo_largo / 2.0, p.ovalo_ancho / 2.0)
        n = 512
        signo = 1.0 if p.lado == 'FUERA' else -1.0
        f0 = p.posicion
        pts = [Vector((a * math.sin(f0 + signo * 2.0 * math.pi * i / n),
                       b * math.cos(f0 + signo * 2.0 * math.pi * i / n))) for i in range(n)]
        return pts, True
    if t == 'CURVA' and p.curva is not None:
        pts, cerrada = _muestrear_curva(p.curva)
        if p.lado == 'DENTRO':
            pts.reverse()
        return pts, cerrada
    return None, False


# El depsgraph que ya trae el handler `_seguir_curvas`: pedir otro con
# `evaluated_depsgraph_get()` adentro de un handler del depsgraph lo reevalúa
# a mitad de camino.
_dg_handler = None


def _muestrear_curva(obj):
    """Polilínea ordenada (x, y) de una curva, en su espacio local escalado, y si es cerrada."""
    dg = _dg_handler or bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    try:
        vecinos = {v.index: [] for v in me.vertices}
        for e in me.edges:
            a, b = e.vertices
            vecinos[a].append(b)
            vecinos[b].append(a)
        if not vecinos:
            return [], False
        # Arranca en una punta si la hay; si todos tienen dos vecinos, es cerrada.
        inicio = next((i for i, vs in vecinos.items() if len(vs) == 1), None)
        cerrada = inicio is None
        if cerrada:
            inicio = next(iter(vecinos))
        orden, prev, cur = [inicio], None, inicio
        while True:
            sig = next((j for j in vecinos[cur] if j != prev), None)
            if sig is None or sig == inicio:
                break
            orden.append(sig)
            prev, cur = cur, sig
        esc = _escalar(obj)
        return [(esc @ me.vertices[i].co).xy for i in orden], cerrada
    finally:
        ev.to_mesh_clear()


def _camino(pts, cerrada):
    """Función `s → (punto, tangente)` por largo de arco, y el `s` del centro del texto."""
    if cerrada:
        pts = pts + [pts[0]]
    acum = [0.0]
    for a, b in zip(pts, pts[1:]):
        acum.append(acum[-1] + (b - a).length)
    largo = acum[-1]
    # Tangente por vértice, interpolada dentro de cada tramo: con una tangente fija
    # por tramo la normal saltaba en cada vértice de la guía, y ese salto por la
    # altura de la letra plegaba las paredes de una «O» (16 cruces).
    m = len(pts)
    tgs = []
    for k in range(m):
        if cerrada:
            atras, adelante = pts[k - 1 if k else m - 2], pts[k + 1 if k < m - 1 else 1]
        else:
            atras, adelante = pts[max(k - 1, 0)], pts[min(k + 1, m - 1)]
        d = adelante - atras
        tgs.append(d.normalized() if d.length > 1e-12 else Vector((1.0, 0.0)))

    def en(s):
        if cerrada:
            s %= largo
        i = min(max(bisect.bisect_right(acum, s) - 1, 0), len(pts) - 2)
        a, b = pts[i], pts[i + 1]
        tramo = acum[i + 1] - acum[i]
        u = (s - acum[i]) / tramo if tramo > 1e-12 else 0.0
        if 0.0 <= u <= 1.0:
            tg = tgs[i].lerp(tgs[i + 1], u)
            tg = tg.normalized() if tg.length > 1e-12 else (b - a).normalized()
            return a.lerp(b, u), tg
        # Pasadas las puntas de una curva abierta se sigue derecho por la tangente.
        tg = (b - a).normalized()
        return a + tg * (s - acum[i]), tg

    # Cerrada: el texto se centra donde arranca (ahí se puso `posicion`).
    # Abierta: en la mitad de la curva.
    return en, (0.0 if cerrada else largo / 2.0)


# ---------------------------------------------------------------- superficie

class _Superficie:
    """Radio de la superficie del anillo en (θ, y), medido con un rayo.

    Sin anillo es un cilindro de `radio`. Con anillo, el rayo de FUERA viene de
    lejos hacia el eje y el de DENTRO sale del eje hacia afuera: el primer choque
    es la cara que se quiere en cada caso."""

    def __init__(self, p):
        self.dentro = p.lugar == 'DENTRO'
        self.radio = p.radio
        self.arbol = None
        self.cache = {}
        if p.anillo is not None and p.anillo.type == 'MESH' and p.anillo.data.polygons:
            # El árbol de un anillo de 52 000 caras se rehacía en cada paso del
            # slider sin que el anillo cambiara. La clave es su malla al byte.
            me = p.anillo.data
            co = array.array('f', bytes(12 * len(me.vertices)))
            me.vertices.foreach_get("co", co)
            idx = array.array('i', bytes(4 * len(me.loops)))
            me.loops.foreach_get("vertex_index", idx)
            clave = (me.as_pointer(), tuple(p.anillo.scale), len(me.polygons),
                     hash(co.tobytes()), hash(idx.tobytes()))
            guardado = _arboles.get(p.anillo.name)
            if guardado is None or guardado[0] != clave:
                bm = bmesh.new()
                bm.from_mesh(me)
                bm.transform(_escalar(p.anillo))  # un anillo ya aplicado puede estar escalado
                lejos = max(v.co.length for v in me.vertices) * max(map(abs, p.anillo.scale)) + 5.0
                guardado = _arboles[p.anillo.name] = (clave, BVHTree.FromBMesh(bm), lejos)
                bm.free()
            self.arbol, self.lejos = guardado[1], guardado[2]

    def __call__(self, th, y):
        clave = (round(th, 7), round(y, 5))
        r = self.cache.get(clave)
        if r is None:
            r = self.radio
            if self.arbol is not None:
                d = Vector((math.sin(th), 0.0, math.cos(th)))
                if self.dentro:
                    hit = self.arbol.ray_cast(Vector((0.0, y, 0.0)), d)
                    if hit[0] is not None:
                        r = hit[3]
                else:
                    hit = self.arbol.ray_cast(Vector((0.0, y, 0.0)) + d * self.lejos, -d)
                    if hit[0] is not None:
                        r = self.lejos - hit[3]
            self.cache[clave] = r
        return r


_N_PERFIL = 2048  # muestras del perfil del aro para el largo de arco (~0,05 mm en talla 14)


def _envolver(bm, p):
    """Envuelve el texto plano en la banda: `x` es largo de arco SOBRE la superficie
    y `z` se sube por la NORMAL de la superficie.

    Antes era polar: `θ = x / r` con el radio del centro del texto y `z` radial.
    Eso solo es exacto en un círculo centrado, y el aro no lo es —el refuerzo lo
    engorda arriba, el sello sube el radio en los hombros—: al girar el texto las
    letras se estiraban hasta un 15 % (6 H de 12,4 mm medían 14,2 en el hombro de
    un sello rectangular) y se torcían donde la pared no es perpendicular al radio.
    """
    sup = _Superficie(p)
    signo = -1.0 if p.lugar == 'DENTRO' else 1.0
    y0 = p.desplazamiento

    # Perfil del aro a la altura del texto, una vuelta entera desde `angulo`, y su
    # largo de arco acumulado: x → θ por interpolación.
    ths = [p.angulo + signo * (2.0 * math.pi * i / _N_PERFIL - math.pi) for i in range(_N_PERFIL + 1)]
    pts = [sup(th, y0) * Vector((math.sin(th), math.cos(th))) for th in ths]
    s = [0.0]
    for a, b in zip(pts, pts[1:]):
        s.append(s[-1] + (b - a).length)
    s_centro = s[_N_PERFIL // 2]  # θ = angulo

    def theta(x):
        objetivo = min(max(s_centro + x, 0.0), s[-1])
        i = min(max(bisect.bisect_right(s, objetivo) - 1, 0), _N_PERFIL - 1)
        tramo = s[i + 1] - s[i]
        f = (objetivo - s[i]) / tramo if tramo > 1e-12 else 0.0
        return ths[i] + (ths[i + 1] - ths[i]) * f

    def punto(th, y):
        r = sup(th, y)
        return Vector((r * math.sin(th), y, r * math.cos(th)))

    # Base y normal por columna (x, y): las capas de la extrusión comparten columna.
    columnas = {}
    h = 0.02  # mm del paso de las diferencias finitas
    for v in bm.verts:
        clave = (round(v.co.x, 6), round(v.co.y, 6))
        col = columnas.get(clave)
        if col is None:
            th = theta(v.co.x)
            y = y0 + v.co.y
            base = punto(th, y)
            r = max(1e-6, math.hypot(base.x, base.z))
            d_th = (punto(th + h / r, y) - punto(th - h / r, y))
            d_y = (punto(th, y + h) - punto(th, y - h))
            n = d_th.cross(d_y)
            radial = Vector((math.sin(th), 0.0, math.cos(th)))
            if n.length < 1e-12:
                n = radial
            n.normalize()
            if n.dot(radial) < 0.0:
                n.negate()  # siempre hacia afuera del eje; DENTRO lo da vuelta con `signo`
            col = columnas[clave] = (base, n)
        base, n = col
        v.co = base + n * (signo * v.co.z)


# ---------------------------------------------------------------- contornos

# mm entre el corte y la cara: cortar justo en el plano de una cara toca sus
# vértices y el corte sale vacío o con aristas sueltas.
_EPS_CORTE = 0.02


def _malla_en(obj, pieza):
    """bmesh de `obj` en el espacio del texto colgado de `pieza`: el local de la
    pieza con su escala aplicada (ver `_colgar`)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    m = _escalar(pieza)
    if obj is not pieza:
        m = m @ pieza.matrix_world.inverted() @ obj.matrix_world
    bm.transform(m)
    return bm


def _area(pts):
    """Área con signo (shoelace): positiva si la vuelta va contra el reloj."""
    return 0.5 * sum(a.x * b.y - b.x * a.y for a, b in zip(pts, pts[1:] + pts[:1]))


def _dentro(q, pts):
    c = False
    for a, b in zip(pts, pts[1:] + pts[:1]):
        if (a.y > q.y) != (b.y > q.y) and q.x < a.x + (q.y - a.y) * (b.x - a.x) / (b.y - a.y):
            c = not c
    return c


def _cortar(bm, z):
    """Vueltas cerradas (listas de Vector 2D) del corte de `bm` con el plano z.
    Las cadenas abiertas —malla no cerrada— se descartan."""
    bm = bm.copy()
    try:
        r = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
                                   plane_co=Vector((0.0, 0.0, z)), plane_no=Vector((0.0, 0.0, 1.0)))
        bm.verts.index_update()
        vecinos, co = {}, {}
        for e in r['geom_cut']:
            if isinstance(e, bmesh.types.BMEdge):
                a, b = (v.index for v in e.verts)
                vecinos.setdefault(a, []).append(b)
                vecinos.setdefault(b, []).append(a)
                co[a], co[b] = e.verts[0].co.xy, e.verts[1].co.xy
        vueltas, vistos = [], set()
        for v0 in vecinos:
            if v0 in vistos:
                continue
            orden, prev, cur, cerrada = [], None, v0, True
            while True:
                vistos.add(cur)
                orden.append(Vector(co[cur]))
                vs = vecinos[cur]
                if len(vs) != 2:
                    cerrada = False
                    break
                prev, cur = cur, (vs[1] if vs[0] == prev else vs[0])
                if cur == v0:
                    break
                if cur in vistos:
                    cerrada = False
                    break
            limpia = [q for i, q in enumerate(orden) if (q - orden[i - 1]).length > 1e-7]
            if cerrada and len(limpia) >= 3:
                vueltas.append(limpia)
        return vueltas
    finally:
        bm.free()


def _contornos(bm, z):
    """[(vuelta contra el reloj, es_agujero)] del corte a altura z, de mayor a menor
    área. Agujero = queda dentro de un número impar de las otras vueltas."""
    vueltas = sorted(_cortar(bm, z), key=lambda v: -abs(_area(v)))
    out = []
    for i, v in enumerate(vueltas):
        hondura = sum(1 for j, w in enumerate(vueltas) if j != i and _dentro(v[0], w))
        out.append((v if _area(v) > 0.0 else v[::-1], hondura % 2 == 1))
    return out


def _corte_mayor(bm):
    """(contornos, z) del corte de mayor área: la silueta de una gema es su filetín,
    la de un bisel cualquier altura. Se prueba justo arriba y abajo de cada nivel de
    vértices, que es donde una malla cambia de forma."""
    niveles = sorted({round(v.co.z, 4) for v in bm.verts})
    if len(niveles) > 64:  # ponytail: tope de cortes; una pieza densa no necesita todos
        niveles = niveles[::len(niveles) // 64 + 1]
    mejor, mejor_area, mejor_z = [], -1.0, 0.0
    for nz in niveles:
        for z in (nz - _EPS_CORTE, nz + _EPS_CORTE):
            cs = _contornos(bm, z)
            a = abs(_area(cs[0][0])) if cs else 0.0
            if a > mejor_area:
                mejor, mejor_area, mejor_z = cs, a, z
    return mejor, mejor_z


def _suavizar(pts, veces=2, paso=0.1):
    """Vuelta cerrada lista para guiar letras.

    Gruesa (un aro de 32 lados): Chaikin, que redondea las puntas en 1/4 de lado y
    el texto no pisa. Densa (el corte de un relieve hecho desde una imagen, un
    punto cada 0,02 mm con la escalera de los píxeles): se remuestrea cada `paso`
    y se promedia con sus vecinos. Antes se daba por suave y no se tocaba: al
    correrla 1 mm hacia la franja de letras, su ruido de ±2° movía cada punto más
    que la distancia entre puntos, la guía daba media vuelta en uno de cada diez y
    las letras salían destrozadas (1121 cruces; texto de Leo, 5-dic-2026)."""
    largo = sum((pts[i] - pts[i - 1]).length for i in range(len(pts)))
    if len(pts) > 3 and largo / len(pts) < paso:
        n = max(8, int(largo / paso))
        pts = _remuestrear(pts, largo / n, n)
        for _ in range(6):
            pts = [(a + b * 2.0 + c) * 0.25 for a, b, c in zip(pts[-1:] + pts[:-1], pts, pts[1:] + pts[:1])]
        return pts
    for _ in range(veces):
        nuevo = []
        for a, b in zip(pts, pts[1:] + pts[:1]):
            nuevo += [a * 0.75 + b * 0.25, a * 0.25 + b * 0.75]
        pts = nuevo
    return pts


def _remuestrear(pts, paso, n):
    """`n` puntos a `paso` de distancia sobre la vuelta cerrada `pts`"""
    out, i, resto = [], 0, 0.0
    a, b = pts[0], pts[1 % len(pts)]
    tramo = (b - a).length
    for _ in range(n):
        while resto > tramo and i < 2 * len(pts):
            resto -= tramo
            i += 1
            a, b = pts[i % len(pts)], pts[(i + 1) % len(pts)]
            tramo = (b - a).length
        out.append(a.lerp(b, resto / tramo) if tramo > 1e-12 else a.copy())
        resto += paso
    return out


def _correr(pts, d):
    """La vuelta (contra el reloj) corrida `d` mm hacia afuera (d < 0: hacia adentro).

    Normal por vértice con inglete topado al doble, como `_normales_borde`.
    ponytail: corrimiento por vértice; en una esquina cóncava muy aguda la línea se
    cruza sola y ahí las letras se aprietan. Si molesta: offset de polígonos de verdad."""
    out = []
    n = len(pts)
    for i in range(n):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        n1 = Vector(((b - a).y, -(b - a).x)).normalized()  # derecha = afuera
        n2 = Vector(((c - b).y, -(c - b).x)).normalized()
        m = n1 + n2
        m = m.normalized() if m.length > 1e-9 else n1
        out.append(b + m * (d / max(0.5, m.dot(n1))))
    return out


def _desde(pts, angulo):
    """La vuelta rotada para arrancar en el punto que está a `angulo` de su centro
    (0 = arriba, +Y, como `Posición` en el círculo): ahí se centra el texto."""
    c = sum(pts, Vector((0.0, 0.0))) / len(pts)

    def dif(q):
        a = math.atan2(q.x - c.x, q.y - c.y) - angulo
        return abs(math.atan2(math.sin(a), math.cos(a)))
    i = min(range(len(pts)), key=lambda k: dif(pts[k]))
    return pts[i:] + pts[:i]


def _largo(pts, cerrada):
    tramos = list(zip(pts, pts[1:] + pts[:1] if cerrada else pts[1:]))
    return sum((b - a).length for a, b in tramos)


def _ancho(p, espaciado):
    """Ancho del texto en mm con ese espaciado."""
    bm = _curva_a_bmesh(p.texto, p.fuente, espaciado)
    xs = [v.co.x for v in bm.verts]
    bm.free()
    k = p.alto / max(1e-6, _alto_mayuscula(p.fuente))
    return (max(xs) - min(xs)) * k if xs else 0.0


def _ancho_tinta(p, letra):
    """Ancho de la tinta de una sola letra, en mm (0 un espacio)."""
    bm = _curva_a_bmesh(letra, p.fuente, 1.0)
    xs = [v.co.x for v in bm.verts]
    bm.free()
    return (max(xs) - min(xs)) * p.alto / max(1e-6, _alto_mayuscula(p.fuente)) if xs else 0.0


def _repartir(p, largo, cerrada, avisos):
    """Espaciado con el que el texto ocupa `abarca` del largo de la trayectoria.

    Bisección con medidas reales: el ancho es lineal en el espaciado solo desde 1
    (medido: bajo eso las letras se montan y la recta se quiebra)."""
    objetivo = largo * p.abarca / 100.0
    n = len(p.texto)
    if cerrada and p.abarca > 99.9 and n > 1:
        # La vuelta entera: la junta mide lo mismo que el hueco medio entre letras.
        # Con W el ancho del texto y Σw la tinta de cada letra, el hueco medio es
        # (W − Σw)/(n − 1) y la junta L − W: igualados, W = (L·(n − 1) + Σw)/n.
        tinta = {ch: _ancho_tinta(p, ch) for ch in set(p.texto)}
        objetivo = (largo * (n - 1) + sum(tinta[ch] for ch in p.texto)) / n
    lo, hi = 0.0, 10.0
    if _ancho(p, lo) > objetivo:
        avisos.append("No cabe ni con las letras juntas: baja el alto o el texto")
        return lo
    if _ancho(p, hi) < objetivo:
        return hi
    for _ in range(16):
        medio = (lo + hi) / 2.0
        if _ancho(p, medio) < objetivo:
            lo = medio
        else:
            hi = medio
    return (lo + hi) / 2.0


class _Contorno:
    """El contorno que rodea el texto (BORDE) o la pared sobre la que va (CANTO),
    en el espacio de la pieza, y cómo apoyar cada letra en la superficie real.

    `guia` = (vuelta en el sentido de lectura, True) o None si no hay contorno.
    BORDE: la vuelta es la línea MEDIA de la franja de letras, recorrida en sentido
    horario —su izquierda, el "arriba" de las letras, mira afuera del centro: se
    lee bien arriba, como una moneda—. CANTO: la vuelta es la pared, recorrida con
    el metal a la izquierda, para que se lea parado afuera."""

    def __init__(self, p, avisos):
        self.canto = p.lugar == 'CANTO'
        self.pie = (0.0, False)  # lo pone `construir`
        self.abajo = not self.canto and p.cara == 'ABAJO'
        self.guia = None
        pieza = p.anillo
        bm = _malla_en(pieza, pieza)
        if not bm.faces:
            bm.free()
            avisos.append("La pieza no tiene caras")
            return
        self.arbol = BVHTree.FromBMesh(bm)
        zs = [v.co.z for v in bm.verts]
        self.zlo, self.zhi = min(zs), max(zs)
        fuente = p.borde if not self.canto and p.borde is not None and p.borde is not pieza else None
        if fuente is not None:
            bmf = _malla_en(fuente, pieza)
            contornos, self.z = _corte_mayor(bmf)
            bmf.free()
        else:
            if self.canto:
                self.z = (self.zlo + self.zhi) / 2.0 + p.desplazamiento
            else:
                self.z = self.zlo + _EPS_CORTE if self.abajo else self.zhi - _EPS_CORTE
            contornos = _contornos(bm, self.z)
        bm.free()

        self.n = len(contornos)
        if not contornos:
            avisos.append("No se encontró ningún contorno a esa altura" if self.canto
                          else "No se encontró ningún contorno")
            return
        self.indice = min(p.contorno, self.n)
        vuelta, self.agujero = contornos[self.indice - 1]
        vuelta = _suavizar(vuelta, paso=min(0.2, max(0.03, p.alto / 10.0)))
        if self.abajo:
            # visto desde abajo: se arma en espejo y se desespeja al apoyar
            vuelta = [Vector((-q.x, q.y)) for q in reversed(vuelta)]
        if self.canto:
            if self.agujero:
                vuelta.reverse()  # el metal queda afuera del hueco: a la izquierda igual
            if p.alto > self.zhi - self.zlo:
                avisos.append("Las letras son más altas que el canto")
        else:
            # Hacia el metal: adentro del borde exterior, afuera de un agujero. Una
            # vuelta de OTRA pieza (la gema) se rodea por afuera.
            afuera = self.agujero != (fuente is not None)
            if p.lado_borde != 'AUTO':  # elegido a mano (Leo, 5-dic-2026)
                afuera = p.lado_borde == 'FUERA'
            signo = 1.0 if afuera else -1.0
            # ¿Cabe la franja? Corrida más allá del centro, una vuelta sigue girando
            # igual (el área no cambia de signo) pero sus tramos quedan al revés.
            lejos = _correr(vuelta, (p.margen + p.alto) * signo)
            al_reves = sum(1 for i in range(len(vuelta))
                           if (vuelta[i] - vuelta[i - 1]).dot(lejos[i] - lejos[i - 1]) < 0.0)
            if al_reves > len(vuelta) / 2:
                avisos.append("La distancia al borde y el alto no caben en este contorno")
                return
            media = _correr(vuelta, (p.margen + p.alto / 2.0) * signo)
            vuelta = media[::-1]
        vuelta = _desde(vuelta, p.posicion)
        self.guia = (vuelta, True)

    def describir(self):
        if self.guia is None and not getattr(self, "n", 0):
            return ""
        tipo = "agujero" if self.agujero else ("exterior" if self.indice == 1 else "otra isla")
        return f"Contorno {self.indice} de {self.n}: {tipo}"

    def corto(self):
        """«Exterior 1/2», «Agujero 2/2»: la etiqueta del campo Contorno"""
        if not self.describir():
            return ""
        tipo = "Agujero" if self.agujero else ("Exterior" if self.indice == 1 else "Otra isla")
        return f"{tipo} {self.indice}/{self.n}"

    def colocar(self, bm, girar):
        en, s0 = _camino(*self.guia)
        columnas, cols = {}, []
        for v in bm.verts:
            x, y = v.co.x, v.co.y
            if girar:
                x, y = -x, -y  # media vuelta en su franja: cabeza ↔ pies
            clave = (round(x, 6), round(y, 6))
            col = columnas.get(clave)
            if col is None:
                punto, tg = en(s0 + x)
                if self.canto:
                    col = self._en_pared(punto, tg, y)
                else:
                    col = self._en_cara(punto + Vector((-tg.y, tg.x)) * y)
                columnas[clave] = col
            cols.append((v, clave, col))
        if not self.canto:
            _pie_en_su_plano(cols, self.pie)
        for v, _clave, (base, n) in cols:
            v.co = base + n * v.co.z

    def _en_cara(self, q):
        """Punto y normal de la cara (arriba o abajo) bajo `q`, con un rayo vertical.

        ponytail: el texto se PROYECTA desde arriba; en un bisel de 25° las letras se
        alargan un 10 % a lo ancho de la pendiente. Si molesta: mapear por largo de
        arco sobre la superficie, como `_envolver`."""
        if self.abajo:
            q = Vector((-q.x, q.y))
        d = Vector((0.0, 0.0, 1.0 if self.abajo else -1.0))
        o = Vector((q.x, q.y, self.zlo - 5.0 if self.abajo else self.zhi + 5.0))
        hit = self.arbol.ray_cast(o, d)
        if hit[0] is None:  # fuera de la pieza: sigue a la altura del corte
            return Vector((q.x, q.y, self.z)), -d
        n = hit[1].normalized()
        if n.dot(d) > 0.0:
            n.negate()
        return hit[0].copy(), n

    def _en_pared(self, punto, tg, y):
        """Punto y normal de la pared a la altura `z + y`, con un rayo horizontal
        desde afuera del metal. La normal sigue la vuelta suavizada en planta y
        toma de la cara solo su inclinación: con la normal de cada cara un aro de
        32 lados quebraba el relieve en cada arista."""
        r = Vector((tg.y, -tg.x, 0.0))  # derecha = afuera del metal
        h = self.z + y
        sobre = Vector((punto.x, punto.y, h))
        # ponytail: 1,5 mm de alcance; un hueco más angosto que eso cruzaría la pared de enfrente
        hit = self.arbol.ray_cast(sobre + r * 1.5, -r, 3.0)
        if hit[0] is None:
            return sobre, r
        nz = max(-0.95, min(0.95, hit[1].normalized().z * (1.0 if hit[1].dot(r) >= 0.0 else -1.0)))
        return hit[0].copy(), r * math.sqrt(1.0 - nz * nz) + Vector((0.0, 0.0, nz))


# ---------------------------------------------------------------- armado

def _pie_en_su_plano(cols, pie):
    """El pie del fundido y el solape se apoyan en el plano tangente de la letra.

    `cols` = [(vértice, clave en planta, (base, normal))]; `pie` = (radio, grabado).
    Cada columna busca la superficie con su propio rayo, y el pie de una letra está
    hasta `radio` más afuera que ella: junto a una pared (el borde levantado de un
    relieve, una garra) su rayo caía arriba de la pared y ese trozo de pie subía
    0,8 mm, atravesando la letra (texto de Leo, 5-dic-2026). Ahora el pie sigue el
    plano de la columna de la letra más cercana: en una cara plana o curva es lo
    mismo (0,24 mm de corrido) y junto a una pared el pie entra en ella, que es
    donde el fundido la toca."""
    radio, grabado = pie
    if radio <= 0.0:
        return
    tope = radio - 1e-6
    nucleo = {}
    for v, clave, col in cols:
        if (-v.co.z if grabado else v.co.z) >= tope:
            nucleo[clave] = col
    if not nucleo:
        return
    arbol = KDTree(len(nucleo))
    lista = list(nucleo.values())
    for i, clave in enumerate(nucleo):
        arbol.insert((clave[0], clave[1], 0.0), i)
    arbol.balance()
    hechos = {}
    for k, (v, clave, col) in enumerate(cols):
        if clave in nucleo:
            continue
        nuevo = hechos.get(clave)
        if nuevo is None:
            _, i, _ = arbol.find((clave[0], clave[1], 0.0))
            b0, n0 = lista[i]
            dx, dy = col[0].x - b0.x, col[0].y - b0.y
            dz = -(n0.x * dx + n0.y * dy) / n0.z if abs(n0.z) > 0.2 else col[0].z - b0.z
            nuevo = hechos[clave] = (b0 + Vector((dx, dy, dz)), n0)
        cols[k] = (v, clave, nuevo)


class _Cara:
    """La cara de arriba (o de abajo) de una pieza cualquiera, para apoyar en ella
    un texto recto o en trayectoria: cada columna de letras baja con un rayo hasta
    la superficie, igual que en `Borde`. Antes el texto solo sabía apoyarse en el
    sello de un anillo, y sobre otra pieza quedaba a la altura de un sello que no
    existía (12,6 mm sobre un relieve de Leo, 5-dic-2026)."""

    _en_cara = _Contorno._en_cara

    def __init__(self, p):
        self.abajo = p.cara == 'ABAJO'
        bm = _malla_en(p.anillo, p.anillo)
        self.arbol = BVHTree.FromBMesh(bm) if bm.faces else None
        zs = [v.co.z for v in bm.verts] or [0.0]
        bm.free()
        self.zlo, self.zhi = min(zs), max(zs)
        self.z = self.zlo if self.abajo else self.zhi
        self.pie = (0.0, False)  # lo pone `construir`

    def colocar(self, bm, punto_de):
        """`punto_de(v)` da el punto en planta de cada vértice"""
        columnas, cols = {}, []
        for v in bm.verts:
            q = punto_de(v)
            clave = (round(q.x, 6), round(q.y, 6))
            col = columnas.get(clave)
            if col is None:
                col = columnas[clave] = self._en_cara(q)
            cols.append((v, clave, col))
        _pie_en_su_plano(cols, self.pie)
        for v, _clave, (base, n) in cols:
            v.co = base + n * v.co.z


def construir(p):
    """bmesh cerrado del texto descrito por `p` (un SIRO_PG_texto)."""
    avisos = []
    info = {"avisos": avisos, "contorno": "", "corto": ""}
    if p.id_data is not None:
        _info[p.id_data.name] = info

    # La trayectoria va ANTES que las letras: `Repartir` necesita su largo.
    contorno, guia = None, None
    if p.trayectoria == 'BORDE' and p.lugar == 'PLANO' or p.lugar == 'CANTO':
        if p.anillo is None:
            avisos.append("Elige la pieza")
        else:
            contorno = _Contorno(p, avisos)
            info["contorno"] = contorno.describir()
            info["corto"] = contorno.corto()
            guia = contorno.guia
            if guia is None:
                contorno = None
    elif p.lugar == 'PLANO' and p.trayectoria != 'RECTA':
        pts, cerrada = _polilinea(p)
        if pts and len(pts) >= 2:
            guia = (pts, cerrada)

    # Sobre una pieza que no es un anillo vivo con sello: apoyado en su cara
    anillo = p.anillo
    sello = (anillo is not None and getattr(anillo, "siro_ring", None) is not None
             and anillo.siro_ring.activo and anillo.siro_ring.top != 'NINGUNO')
    cara = _Cara(p) if contorno is None and p.lugar == 'PLANO' and anillo is not None and not sello else None
    if cara is not None and cara.arbol is None:
        avisos.append("La pieza no tiene caras")
        cara = None

    espaciado = p.espaciado
    if guia is not None and p.repartir:
        espaciado = _repartir(p, _largo(*guia), guia[1], avisos)

    # Siempre medido "hacia afuera del metal". El grabado es el relieve dado
    # vuelta: va de -profundidad a +solape, y su fundido redondea el borde del corte.
    # El solape entra en el metal para que Fusionar no deje una costura. En una
    # placa más delgada que él (relieve de 0,24 mm de Leo) asomaba por debajo y
    # Fusionar habría dejado las letras colgando abajo: a lo más media pieza.
    solape = SOLAPE
    apoyo = cara if cara is not None else (contorno if contorno is not None and not contorno.canto else None)
    if apoyo is not None:
        solape = min(SOLAPE, (apoyo.zhi - apoyo.zlo) / 2.0)
    paso = max(0.05, p.detalle)
    en_y = p.lugar != 'PLANO' or contorno is not None or cara is not None

    # Las letras sólidas, todavía planas, no dependen de dónde van: mover Ángulo,
    # Posición o Desplazamiento las reusaba igual (0,3 s de 0,9 por paso del slider
    # con Detalle 0,05). La clave lleva todo lo que las define.
    clave = (p.texto, p.fuente and (p.fuente.as_pointer(), p.fuente.filepath), p.alto, espaciado,
             _centrado(p), paso, en_y, solape, p.profundidad, p.fundido, p.operacion)
    nombre = p.id_data.name if p.id_data is not None else None
    guardado = _planas.get(nombre)
    if guardado is not None and guardado[0] == clave:
        bm, ancho = guardado[1].copy(), guardado[2]
    else:
        bm = _letras(p, espaciado)
        if not bm.faces:
            return bm
        xs = [v.co.x for v in bm.verts]
        ancho = max(xs) - min(xs)
        _subdividir(bm, paso, 0)
        if en_y:
            _subdividir(bm, paso, 1)  # para seguir el lomo de la media caña o un bisel
        _extruir(bm, solape, p.profundidad, p.fundido)
        if p.operacion == 'GRABADO':
            for v in bm.verts:
                v.co.z = -v.co.z
        if nombre is not None:
            if guardado is not None:
                guardado[1].free()
            _planas[nombre] = (clave, bm.copy(), ancho)
    if guia is not None and guia[1] and not p.repartir and ancho > _largo(*guia):
        avisos.append("El texto da más de una vuelta: baja el alto o el espaciado")
    if apoyo is not None:
        apoyo.pie = (max(0.0, min(p.fundido, p.profundidad)), p.operacion == 'GRABADO')

    if contorno is not None:
        contorno.colocar(bm, p.girar)
    elif cara is not None:
        if guia is not None:
            en, s0 = _camino(*guia)

            def punto_de(v):
                punto, tg = en(s0 + v.co.x)
                return punto + Vector((-tg.y, tg.x)) * v.co.y
        else:
            def punto_de(v):
                return Vector((v.co.x, v.co.y))
        cara.colocar(bm, punto_de)
    elif p.lugar in ('PLANO', 'CANTO'):  # CANTO sin pieza: queda recto, con su aviso
        base = 0.0
        if sello:
            pr = anillo.siro_ring
            base = ring.r_banda(pr, 0.0) + pr.top_alto  # la cara del sello
        if guia is not None:
            en, s0 = _camino(*guia)
            for v in bm.verts:
                punto, tg = en(s0 + v.co.x)
                normal = Vector((-tg.y, tg.x))
                q = punto + normal * v.co.y
                v.co = Vector((q.x, q.y, base + v.co.z))
        else:
            for v in bm.verts:
                v.co.z += base
    else:
        _envolver(bm, p)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.calc_volume(signed=True) < 0.0:  # mismo criterio que ring.construir
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    for f in bm.faces:
        f.smooth = False
    return bm


def _sin_escala(padre):
    """Matriz que deshace la escala del padre.

    El texto mide en mm absolutos: si cuelga de una curva que se agrandó con `S`,
    heredar esa escala lo agrandaba igual (letras de 2 mm salían de 40). Con esta
    inversa como `matrix_parent_inverse` el texto sigue la posición y el giro del
    padre, no su escala; la escala se aplica a los PUNTOS de la curva (ver
    `_escalar`), así la trayectoria mide lo que se ve."""
    return Matrix.Diagonal([1.0 / (s if abs(s) > 1e-9 else 1.0) for s in padre.scale] + [1.0])


def _escalar(padre):
    return Matrix.Diagonal(list(padre.scale) + [1.0])


def _colgar(obj, padre):
    """Emparenta sin mover: el texto vive en el espacio del anillo o la curva, sin su escala."""
    if padre is None:
        return
    if obj.parent is not padre:
        obj.parent = padre
        obj.location = (0.0, 0.0, 0.0)
        obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.matrix_parent_inverse = _sin_escala(padre)


def _reconstruir(self, context):
    obj = self.id_data
    if not self.activo or obj is None or obj.type != 'MESH':
        return
    if self.lugar == 'PLANO' and self.trayectoria == 'CURVA':
        _colgar(obj, self.curva)
    else:
        _colgar(obj, self.anillo)
    bm = construir(self)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    ring.fijar_escala(obj)  # el alto de letra es en mm, igual que la talla


@persistent
def _seguir_curvas(scene, depsgraph):
    """Rehace los textos colgados de una curva que se movió, escaló o editó.

    Sin esto el texto seguía a la curva vieja hasta tocar una perilla, y escalar
    la curva lo deformaba. Sólo reacciona a curvas: rehacer el texto genera un
    update de una MALLA, así que no se realimenta.

    También rehace los que RODEAN otra pieza (la gema, su bisel) cuando esa pieza
    se mueve o cambia de forma, o cuando se mueve la pieza de la que cuelga el
    texto. Los textos vivos nunca cuentan como esas piezas (ver `_es_borde`):
    rehacer uno no dispara a otro. La pieza de abajo editada no se sigue —en
    edición su malla no está al día y cada trazo dispararía—: para eso está
    `Releer borde` o cualquier perilla."""
    global _dg_handler
    objs, datos, mallas, movidas = set(), set(), set(), set()
    for u in depsgraph.updates:
        i = u.id.original
        if isinstance(i, bpy.types.Object) and i.type == 'CURVE':
            objs.add(i.name)
        elif isinstance(i, bpy.types.Curve):
            datos.add(i.name)
        elif isinstance(i, bpy.types.Object) and i.type == 'MESH' and i.mode != 'EDIT' and not _es_texto(i):
            if u.is_updated_transform:
                movidas.add(i.name)
            if u.is_updated_transform or u.is_updated_geometry:
                mallas.add(i.name)
    if not objs and not datos and not mallas:
        return
    _dg_handler = depsgraph
    try:
        for o in scene.objects:
            t = getattr(o, "siro_texto", None)
            if t is None or not t.activo or t.lugar != 'PLANO':
                continue
            if t.trayectoria == 'CURVA' and t.curva is not None:
                if t.curva.name in objs or t.curva.data.name in datos:
                    _reconstruir(t, bpy.context)
            elif t.trayectoria == 'BORDE' and t.borde is not None and t.borde is not t.anillo:
                if t.borde.name in mallas or (t.anillo is not None and t.anillo.name in movidas):
                    _reconstruir(t, bpy.context)
    finally:
        _dg_handler = None


def register_handler():
    if _seguir_curvas not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_seguir_curvas)


def unregister_handler():
    if _seguir_curvas in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_seguir_curvas)


def reconstruir_de(anillo):
    """Rehace los textos vivos colgados de `anillo`: si no, el aro cambia y las
    letras quedan flotando o enterradas sobre la superficie vieja."""
    for o in bpy.data.objects:
        t = getattr(o, "siro_texto", None)
        if t is not None and t.activo and t.anillo is anillo:
            _reconstruir(t, bpy.context)


def _es_pieza(self, obj):
    """Cualquier malla que no sea el propio texto: un anillo vivo, uno ya aplicado o
    cualquier pieza con forma de aro —el rayo mide la superficie que haya"""
    return obj.type == 'MESH' and obj is not self.id_data


def _es_texto(obj):
    t = getattr(obj, "siro_texto", None)
    return t is not None and t.activo


def _es_borde(self, obj):
    """Cualquier malla menos un texto vivo: la gema, su engaste, otra pieza"""
    return obj.type == 'MESH' and obj is not self.id_data and not _es_texto(obj)


def _es_curva(self, obj):
    return obj.type == 'CURVE'


class SIRO_PG_texto(bpy.types.PropertyGroup):
    activo: bpy.props.BoolProperty(name="Texto vivo", default=False)
    texto: bpy.props.StringProperty(name="Texto", default="Obsedium", update=_reconstruir)
    fuente: bpy.props.PointerProperty(
        name="Fuente", type=bpy.types.VectorFont, update=_reconstruir,
        description="Vacía: la fuente de Blender. Abrí cualquier .ttf u .otf",
    )
    alto: bpy.props.FloatProperty(
        name="Alto de letra", description="Alto de la mayúscula, en mm",
        default=2.0, min=0.2, unit='LENGTH', update=_reconstruir,
    )
    espaciado: bpy.props.FloatProperty(
        name="Espaciado", description="Separación entre letras (1 = la de la fuente)",
        default=1.0, min=0.0, max=10.0, update=_reconstruir,
    )
    lugar: bpy.props.EnumProperty(name="Dónde", items=LUGARES, default='PLANO', update=_reconstruir)
    donde: bpy.props.EnumProperty(name="Dónde", items=DONDE, get=_get_donde, set=_set_donde,
                                  update=_reconstruir)
    operacion: bpy.props.EnumProperty(name="Tipo", items=OPERACIONES, default='RELIEVE',
                                      update=_reconstruir)
    profundidad: bpy.props.FloatProperty(
        name="Profundidad", description="Cuánto sobresale el relieve o se hunde el grabado",
        default=0.4, min=0.02, unit='LENGTH', update=_reconstruir,
    )
    fundido: bpy.props.FloatProperty(
        name="Fundido",
        description="Radio con que la base de las letras se funde con la pieza en vez de chocar a 90°. "
                    "En el grabado redondea el borde del corte. Más que la mitad del trazo empasta la letra",
        default=0.0, min=0.0, unit='LENGTH', update=_reconstruir,
    )
    trayectoria: bpy.props.EnumProperty(name="Trayectoria", items=TRAYECTORIAS, default='RECTA',
                                        update=_reconstruir)
    radio: bpy.props.FloatProperty(
        name="Radio", description="Radio del círculo (en la banda sin anillo: radio del cilindro)",
        default=8.0, min=0.5, unit='LENGTH', update=_reconstruir,
    )
    ovalo_largo: bpy.props.FloatProperty(name="Largo", default=20.0, min=1.0, unit='LENGTH',
                                         update=_reconstruir)
    ovalo_ancho: bpy.props.FloatProperty(name="Ancho", default=12.0, min=1.0, unit='LENGTH',
                                         update=_reconstruir)
    curva: bpy.props.PointerProperty(name="Curva", type=bpy.types.Object, poll=_es_curva,
                                     update=_reconstruir)
    lado: bpy.props.EnumProperty(name="Lado", items=LADOS, default='FUERA', update=_reconstruir)
    posicion: bpy.props.FloatProperty(
        name="Posición", description="Dónde queda el centro del texto sobre el círculo, el óvalo o el "
                                     "contorno (0 = arriba)",
        default=0.0, subtype='ANGLE', update=_reconstruir,
    )
    anillo: bpy.props.PointerProperty(
        name="Pieza", type=bpy.types.Object, poll=_es_pieza, update=_reconstruir,
        description="La pieza sobre la que va el texto: en la banda y el borde se mide su superficie, "
                    "en el plano se apoya en la cara del sello",
    )
    borde: bpy.props.PointerProperty(
        name="Rodear", type=bpy.types.Object, poll=_es_borde, update=_reconstruir,
        description="Qué contorno rodea el texto. Vacío: un borde o agujero de la Pieza. Otra pieza "
                    "—la gema, su engaste—: se rodea su silueta por afuera y se apoya en la Pieza",
    )
    contorno: bpy.props.IntProperty(
        name="Contorno", default=1, min=1, max=99, update=_reconstruir,
        description="Cuál de los contornos: 1 es el más grande (el borde exterior); los siguientes, "
                    "los agujeros e islas de mayor a menor",
    )
    margen: bpy.props.FloatProperty(
        name="Distancia al borde", description="Cuánto se separan las letras del contorno, por dentro o por fuera",
        default=0.5, min=0.0, unit='LENGTH', update=_reconstruir,
    )
    girar: bpy.props.BoolProperty(
        name="Girar letras", default=False, update=_reconstruir,
        description="Media vuelta a las letras sin sacarlas de su franja. Sin girar se leen bien arriba "
                    "(cabeza hacia afuera); giradas, bien abajo: con Posición en 180°, como una moneda",
    )
    cara: bpy.props.EnumProperty(name="Cara", items=CARAS, default='ARRIBA', update=_reconstruir)
    lado_borde: bpy.props.EnumProperty(name="Lado", items=LADOS_BORDE, default='AUTO', update=_reconstruir,
                                       description="De qué lado del contorno van las letras")
    repartir: bpy.props.BoolProperty(
        name="Repartir", default=False, update=_reconstruir,
        description="El espaciado se ajusta solo para que el texto cubra el trecho que digas del contorno",
    )
    abarca: bpy.props.FloatProperty(
        name="Abarca", description="Cuánto del contorno cubre el texto repartido",
        default=100.0, min=5.0, max=100.0, subtype='PERCENTAGE', update=_reconstruir,
    )
    angulo: bpy.props.FloatProperty(
        name="Ángulo", description="Dónde queda el centro del texto en la vuelta (0 = arriba)",
        default=0.0, subtype='ANGLE', update=_reconstruir,
    )
    desplazamiento: bpy.props.FloatProperty(
        name="Desplazamiento", description="Corre el texto a lo largo del dedo (en el canto: lo sube o baja)",
        default=0.0, unit='LENGTH', update=_reconstruir,
    )
    detalle: bpy.props.FloatProperty(
        name="Detalle", description="Cada cuántos mm se subdivide para curvarse. Más chico = más suave",
        default=0.25, min=0.05, max=2.0, unit='LENGTH', update=_reconstruir,
    )


# ---------------------------------------------------------------- fuentes del sistema

_EXT_FUENTES = ('.ttf', '.otf', '.ttc')
# Los items de un enum dinámico tienen que seguir vivos mientras Blender los usa:
# si la lista se arma dentro del callback, Python la libera y el menú muestra basura.
_fuentes = []


def _carpetas_fuentes():
    casa = os.path.expanduser("~")
    return (os.path.join(casa, ".local", "share", "fonts"), os.path.join(casa, ".fonts"),
            "/usr/share/fonts", "/usr/local/share/fonts",                      # Linux
            "/Library/Fonts", "/System/Library/Fonts", os.path.join(casa, "Library", "Fonts"),  # macOS
            os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))   # Windows


def buscar_fuentes():
    """Llena `_fuentes` con las tipografías instaladas: (ruta, nombre, ruta).
    ponytail: el nombre sale del archivo, no de la tabla de la fuente; para
    buscar alcanza («DejaVuSans Bold»)."""
    vistas = {}
    for carpeta in _carpetas_fuentes():
        for raiz, _dirs, archivos in os.walk(carpeta):
            for a in archivos:
                base, ext = os.path.splitext(a)
                if ext.lower() in _EXT_FUENTES:
                    vistas.setdefault(base.replace("-", " ").replace("_", " "), os.path.join(raiz, a))
    _fuentes[:] = [(ruta, nombre, ruta) for nombre, ruta in sorted(vistas.items(), key=lambda x: x[0].lower())]
    return _fuentes


class SIRO_OT_texto_fuente(bpy.types.Operator):
    """Elige una tipografía instalada en el sistema. Escribe para buscarla"""
    bl_idname = "siro.texto_fuente"
    bl_label = "Fuentes del sistema"
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = "fuente"

    fuente: bpy.props.EnumProperty(name="Fuente", items=lambda self, context: _fuentes)
    # Botón 📁: una fuente suelta (bajada, sin instalar), con el explorador de archivos
    archivo: bpy.props.BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})
    filepath: bpy.props.StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_glob: bpy.props.StringProperty(default="*.ttf;*.otf;*.ttc;*.pfb", options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return _es_texto(context.active_object)

    def invoke(self, context, event):
        if self.archivo:
            context.window_manager.fileselect_add(self)
            return {'RUNNING_MODAL'}
        if not buscar_fuentes():
            self.report({'WARNING'}, "No encontré fuentes instaladas")
            return {'CANCELLED'}
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            ruta = self.filepath if self.archivo else self.fuente
            fuente = bpy.data.fonts.load(ruta, check_existing=True)
        except RuntimeError:
            self.report({'ERROR'}, f"Blender no pudo abrir {os.path.basename(ruta)}")
            return {'CANCELLED'}
        context.active_object.siro_texto.fuente = fuente
        return {'FINISHED'}


def _num(items, ident):
    """Número de una opción de enum, para escribirla por clave"""
    return next(i for i, it in enumerate(items) if it[0] == ident)


class SIRO_OT_texto_add(bpy.types.Operator):
    """Crea un texto vivo. Con una gema seleccionada la rodea, apoyado en la otra pieza seleccionada; con un anillo, se envuelve en su banda; con otra pieza, rodea su borde"""
    bl_idname = "siro.texto_add"
    bl_label = "Nuevo texto"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from . import gema
        activo = context.active_object
        g = gema.gema_seleccionada(context)
        obj = bpy.data.objects.new("Texto", bpy.data.meshes.new("Texto"))
        context.collection.objects.link(obj)
        p = obj.siro_texto
        # todo por clave: sin disparar reconstrucciones a medio armar
        if g is not None:
            # El texto de graduación: alrededor del engaste (o de la gema), sobre la pieza.
            piezas = gema.piezas_seleccionadas(context)
            pieza = activo if activo in piezas else (piezas[0] if piezas else None)
            if pieza is not None:
                p["anillo"] = pieza
            else:
                obj.location = context.scene.cursor.location
            # Un bisel es un aro: se rodea él. Las garras son puntas sueltas sobre un
            # aro bajo: se rodea la piedra, cuyo filetín es lo más ancho.
            bisel = gema.hijo(g, 'ENGASTE') if g.siro_gema.engaste == 'BISEL' else None
            p["borde"] = bisel or g
            p["trayectoria"] = _num(TRAYECTORIAS, 'BORDE')
        elif activo is not None and getattr(activo, "siro_ring", None) and activo.siro_ring.activo:
            p["anillo"] = activo
            p["lugar"] = _num(LUGARES, 'FUERA')
        elif activo is not None and activo.type == 'MESH' and activo.select_get() and not _es_texto(activo):
            p["anillo"] = activo
            p["trayectoria"] = _num(TRAYECTORIAS, 'BORDE')
        else:
            obj.location = context.scene.cursor.location
        p.activo = True
        _reconstruir(p, context)
        for otro in context.selected_objects:
            otro.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return {'FINISHED'}


class SIRO_OT_texto_aplicar(bpy.types.Operator):
    """Fusiona el relieve con la pieza o lo graba en ella. La pieza es el anillo del texto o,
sin anillo, la otra pieza seleccionada"""
    bl_idname = "siro.texto_aplicar"
    bl_label = "Aplicar texto"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and getattr(obj, "siro_texto", None) is not None and obj.siro_texto.activo

    def execute(self, context):
        txt = context.active_object
        p = txt.siro_texto
        pieza = p.anillo
        if pieza is None:
            pieza = next((o for o in context.selected_objects if o is not txt and o.type == 'MESH'), None)
        if pieza is None:
            self.report({'ERROR'}, "Elige la pieza en el panel o selecciónala junto con el texto")
            return {'CANCELLED'}
        operacion = 'UNION' if p.operacion == 'RELIEVE' else 'DIFFERENCE'
        p.activo = False
        # Sin padre antes del boolean: si la pieza es el padre, al borrar el texto
        # no queda nada colgando; y la matriz de mundo no cambia.
        mw = txt.matrix_world.copy()
        txt.parent = None
        txt.matrix_world = mw
        for o in context.selected_objects:
            o.select_set(False)
        txt.select_set(True)
        pieza.select_set(True)
        context.view_layer.objects.active = pieza
        res = bpy.ops.siro.boolean(operation=operacion, solver='EXACT', delete_operands=True)
        if 'FINISHED' not in res:
            # el boolean no hizo nada: el texto sigue siendo texto vivo (y bloqueado)
            p.activo = True
        return res


class SIRO_OT_texto_malla(bpy.types.Operator):
    """Deja el texto como malla suelta, sin fusionarlo: ya no se rehace con las perillas. Después se fusiona o se graba con los botones de siempre"""
    bl_idname = "siro.texto_malla"
    bl_label = "Convertir en malla"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _es_texto(context.active_object)

    def execute(self, context):
        from . import vivo
        txt = context.active_object
        vivo.congelar(txt)
        # sin padre, como al fusionar: es una pieza más y la matriz de mundo no cambia
        mw = txt.matrix_world.copy()
        txt.parent = None
        txt.matrix_world = mw
        return {'FINISHED'}


class SIRO_OT_texto_releer(bpy.types.Operator):
    """Vuelve a leer el contorno de la pieza: después de cortarle un agujero o editarla, el texto la sigue"""
    bl_idname = "siro.texto_releer"
    bl_label = "Releer borde"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and _es_texto(obj)

    def execute(self, context):
        _reconstruir(context.active_object.siro_texto, context)
        return {'FINISHED'}
