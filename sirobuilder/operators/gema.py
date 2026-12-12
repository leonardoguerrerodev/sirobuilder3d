"""Gemas de los cortes comunes, con su engaste, vivas como el anillo.

La gema es un objeto con sus medidas en `siro_gema`: mientras esté viva, cambiar
corte, medida o engaste la reconstruye. El origen está en el centro del filetín
(el borde de la gema) y la mesa mira a +Z: con el Modo Acople se pega a una
superficie con la mesa hacia afuera y el filetín al ras.

El engaste son hasta dos objetos HIJOS de la gema, que la siguen al moverla:
- «Engaste» (metal): garras o bisel. Se FUSIONA con la pieza.
- «Asiento» (hueco): el lugar de la gema en la pieza, con agujero hacia abajo.
  Se RESTA de la pieza. Solo, sirve para embutir o para grano.
Engastar en la pieza hace las dos cosas en el orden correcto (ver el operador).

Medidas: todo en mm, con el ancho de la gema como base de las proporciones
(en el redondo, el diámetro). Las proporciones son las de un corte bien hecho
—mesa 57 %, corona 15 %, pabellón 43 %, profundidad 61 %—: un redondo de
6,5 mm en diamante da 1 quilate, como en la tabla de cualquier joyero.
"""

import math

import bmesh
import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import intersect_line_line_2d

# (id, nombre, descripción, largo/ancho por defecto)
CORTES = (
    ('REDONDO', "Redondo brillante", "57 facetas. Un solo diámetro: el Ancho no se usa", 1.0),
    ('OVAL', "Oval", "Brillante ovalado", 1.4),
    ('PERA', "Pera (gota)", "Brillante con una punta, a lo largo (+X)", 1.6),
    ('MARQUESA', "Marquesa", "Brillante con dos puntas, a lo largo", 2.0),
    ('CORAZON', "Corazón", "Brillante, punta hacia -Y", 1.0),
    ('PRINCESA', "Princesa", "Brillante cuadrado o rectangular, esquinas vivas", 1.0),
    ('COJIN', "Cojín", "Brillante cuadrado de esquinas redondeadas", 1.0),
    ('ESMERALDA', "Esmeralda", "Escalonado: facetas en escalera, esquinas cortadas", 1.4),
    ('SVG', "Forma propia (imagen)", "El contorno exacto de tu piedra, desde un SVG o una imagen", 1.0),
)

FACETADOS = (
    ('BRILLANTE', "Brillante", "Mesa, estrellas y cometas, como el redondo"),
    ('ESCALONADO', "Escalonado", "Facetas en escalera, como la esmeralda"),
)
SVG_KEY = "siro_svg"            # en la gema: contorno normalizado a [-1, 1], x y alternados
SVG_PROPORCION = "siro_svg_prop"  # largo / ancho del dibujo
_PROPORCION = {c[0]: c[3] for c in CORTES}

# (id, nombre, densidad g/cm³, color, índice de refracción). El índice es lo que
# hace brillar: el diamante (2,42) devuelve la luz por la corona, el cuarzo (1,54)
# deja ver a través. Valores de tabla gemológica.
PIEDRAS = (
    ('DIAMANTE', "Diamante", 3.52, (0.92, 0.96, 1.0, 1.0), 2.42),
    ('MOISSANITA', "Moissanita", 3.21, (0.95, 0.97, 0.93, 1.0), 2.65),
    ('CIRCONIA', "Circonia", 5.80, (0.97, 0.97, 1.0, 1.0), 2.15),
    ('ZAFIRO', "Zafiro", 4.00, (0.10, 0.25, 0.90, 1.0), 1.77),
    ('RUBI', "Rubí", 4.00, (0.85, 0.04, 0.15, 1.0), 1.77),
    ('ESMERALDA', "Esmeralda", 2.72, (0.05, 0.70, 0.32, 1.0), 1.58),
    ('TOPACIO', "Topacio", 3.53, (0.50, 0.80, 0.97, 1.0), 1.62),
    ('AMATISTA', "Amatista / cuarzo", 2.65, (0.60, 0.28, 0.80, 1.0), 1.54),
)
_PIEDRA = {p[0]: p for p in PIEDRAS}

ENGASTES = (
    ('NINGUNO', "Sin metal", "Solo la gema (y el asiento, si está marcado)"),
    ('GARRAS', "Garras", "Garras que abrazan el filetín, unidas por un aro abajo"),
    ('BISEL', "Bisel", "Aro de metal que rodea la gema, con su asiento"),
)

ROL = "siro_rol"  # en los hijos: 'ENGASTE' o 'ASIENTO'

# proporciones (fracción del ancho)
_FILETIN, _CORONA, _PABELLON, _MESA = 0.03, 0.15, 0.43, 0.57
_N = 64  # puntos del filetín: 8 sectores × 8, las facetas caen en múltiplos de 4


# --- contorno -----------------------------------------------------------------

def _poligono(corte, a, b):
    """Contorno del filetín en mm (x a lo largo, y a lo ancho), antihorario.
    `a` y `b` son los semiejes. Un polígono, no una función: después se le
    tiran rayos desde el centro (ver `_rayo`)."""
    n = 128
    if corte == 'PRINCESA':
        P = [(a, -b), (a, b), (-a, b), (-a, -b)]
    elif corte == 'ESMERALDA':
        c = 0.3 * min(a, b)
        P = [(a, -b + c), (a, b - c), (a - c, b), (-a + c, b),
             (-a, b - c), (-a, -b + c), (-a + c, -b), (a - c, -b)]
    elif corte == 'COJIN':
        P = []
        for i in range(n):
            t = 2.0 * math.pi * i / n
            c, s = math.cos(t), math.sin(t)
            P.append((a * math.copysign(abs(c) ** 0.5, c), b * math.copysign(abs(s) ** 0.5, s)))
    elif corte == 'MARQUESA':
        b = min(b, 0.999 * a)  # dos arcos con punta: más ancha que larga no existe
        k = (a * a - b * b) / (2.0 * b)
        R = b + k
        arriba = [(a - 2.0 * a * i / n, math.sqrt(max(0.0, R * R - (a - 2.0 * a * i / n) ** 2)) - k)
                  for i in range(n + 1)]
        P = arriba + [(x, -y) for x, y in arriba[-2:0:-1]]
    elif corte == 'PERA':
        b = min(b, a)
        cx = -a + b  # centro de la mitad redonda
        m = n // 2
        punta = []
        for i in range(m + 1):  # de la punta (+a) al hombro (cx), por arriba
            t = 1.0 - i / m
            punta.append((cx + t * (a - cx), b * (1.0 - t * t) * (1.0 + 0.35 * t * t)))
        redondo = [(cx + b * math.cos(math.pi / 2 + math.pi * i / m), b * math.sin(math.pi / 2 + math.pi * i / m))
                   for i in range(1, m)]
        P = punta + redondo + [(x, -y) for x, y in reversed(punta[1:])]
    elif corte == 'CORAZON':
        from .ring import contorno_top
        P = contorno_top('CORAZON', 2.0 * a, 2.0 * b, 0.0, 0.0, n)
    else:  # REDONDO, OVAL
        P = [(a * math.cos(2.0 * math.pi * i / n), b * math.sin(2.0 * math.pi * i / n)) for i in range(n)]
    area = sum(P[i - 1][0] * P[i][1] - P[i][0] * P[i - 1][1] for i in range(len(P)))
    return P if area > 0 else P[::-1]


def _rayo(P, dx, dy):
    """Punto más lejano del contorno en la dirección (dx, dy) desde el centro"""
    mejor = 0.0
    for i in range(len(P)):
        x1, y1 = P[i]
        x2, y2 = P[i - 1]
        ex, ey = x2 - x1, y2 - y1
        den = dx * ey - dy * ex
        if abs(den) < 1e-12:
            continue
        t = (x1 * ey - y1 * ex) / den
        u = (x1 * dy - y1 * dx) / den
        if -1e-9 <= u <= 1.0 + 1e-9 and t > mejor:
            mejor = t
    return (dx * mejor, dy * mejor)


def _svg(p):
    """Contorno guardado en la gema, normalizado; None si no hay SVG cargado"""
    plano = p.id_data.get(SVG_KEY) if p.id_data is not None else None
    if not plano:
        return None
    return [(plano[i], plano[i + 1]) for i in range(0, len(plano), 2)]


def _contorno(p):
    a, b = _semiejes(p)
    if p.corte == 'SVG':
        Q = _svg(p)
        # sin SVG cargado todavía: un óvalo, y el panel pide el archivo
        return [(x * a, y * b) for x, y in Q] if Q else _poligono('OVAL', a, b)
    return _poligono(p.corte, a, b)


def esquinas(P, tope=155.0):
    """Vértices donde el contorno quiebra más que `tope` grados de ángulo interior:
    las esquinas vivas y las puntas de un dibujo libre"""
    out = []
    for i in range(len(P)):
        e1 = Vector((P[i][0] - P[i - 1][0], P[i][1] - P[i - 1][1]))
        e2 = Vector((P[(i + 1) % len(P)][0] - P[i][0], P[(i + 1) % len(P)][1] - P[i][1]))
        if e1.length < 1e-9 or e2.length < 1e-9:
            continue
        interior = 180.0 - math.degrees(e1.angle(e2))
        if interior < tope:
            out.append((P[i], interior))
    return out


def escalonado(p):
    return p.corte == 'ESMERALDA' or (p.corte == 'SVG' and p.facetado == 'ESCALONADO')


def _semiejes(p):
    a = max(0.25, p.largo / 2.0)
    b = a if p.corte == 'REDONDO' else max(0.25, p.ancho / 2.0)
    return a, b


def filetin(p):
    """Los _N puntos del filetín, en el orden de las facetas. El punto j está en la
    dirección (a·cos θ, b·sin θ), θ = 2πj/_N: así las puntas de la pera y la
    marquesa (θ = 0), las esquinas de la princesa (45°) y la punta y la muesca del
    corazón (270° y 90°) son vértices y no quedan redondeadas."""
    a, b = _semiejes(p)
    P = _contorno(p)
    if p.corte == 'ESMERALDA':
        # sus esquinas cortadas no caen en direcciones fijas: se subdivide el
        # polígono mismo, así ningún vértice queda adentro de la gema
        k = _N // len(P)
        return [(P[i][0] + (P[(i + 1) % len(P)][0] - P[i][0]) * s / k,
                 P[i][1] + (P[(i + 1) % len(P)][1] - P[i][1]) * s / k)
                for i in range(len(P)) for s in range(k)]
    G = [_rayo(P, a * math.cos(2.0 * math.pi * j / _N), b * math.sin(2.0 * math.pi * j / _N))
         for j in range(_N)]
    if p.corte == 'SVG':
        # Un dibujo libre tiene sus esquinas donde quiera: el rayo más cercano se
        # corre a la esquina exacta, si no la gema sale con las puntas romas.
        tomados = set()
        for (x, y), _ang in esquinas(P):
            j = min((k for k in range(_N) if k not in tomados),
                    key=lambda k: (G[k][0] - x) ** 2 + (G[k][1] - y) ** 2)
            tomados.add(j)
            G[j] = (x, y)
    # Los rayos caen en direcciones fijas y casi nunca justo en el punto más
    # ancho de una curva: la gema medía 9,993 con Largo 10 (y la pera 4,991 de
    # 5). Se estira a la caja del contorno exacto, que es lo que se pidió.
    xs, ys = [q[0] for q in G], [q[1] for q in G]
    px, py = [q[0] for q in P], [q[1] for q in P]
    cx, cy = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
    ox, oy = (min(px) + max(px)) / 2.0, (min(py) + max(py)) / 2.0
    fx = (max(px) - min(px)) / max(1e-9, max(xs) - min(xs))
    fy = (max(py) - min(py)) / max(1e-9, max(ys) - min(ys))
    return [(ox + (x - cx) * fx, oy + (y - cy) * fy) for x, y in G]


def medidas(p):
    """(ancho base, filetín, corona, pabellón) en mm"""
    a, b = _semiejes(p)
    W = 2.0 * min(a, b)
    return W, _FILETIN * W, _CORONA * W, _PABELLON * W


# Esmeralda: escalones (cuánto entra el contorno en fracción del semiancho, alto en
# fracción de la corona o el pabellón). El último del pabellón no llega a 1: queda
# una quilla corta, como en la piedra de verdad, y la malla no se pellizca.
_ESC_CORONA = ((0.0, 0.0), (0.12, 0.45), (0.24, 0.8), (0.36, 1.0))
_ESC_PABELLON = ((0.0, 0.0), (0.38, 0.3), (0.68, 0.6), (0.92, 1.0))


def _entrada(f, escalones):
    """Interpola cuánto entra el contorno en la fracción de alto f"""
    for (d0, f0), (d1, f1) in zip(escalones, escalones[1:]):
        if f <= f1:
            return d0 + (d1 - d0) * (f - f0) / max(1e-9, f1 - f0)
    return escalones[-1][0]


def _punta(p):
    """Cuánto está corrida la punta de abajo (culet) del centro, en mm. Tope: casi
    hasta el borde de la piedra, que ya sería una punta saliendo por el costado."""
    a, b = _semiejes(p)
    return (max(-0.45 * a, min(0.45 * a, p.punta_x)), max(-0.45 * b, min(0.45 * b, p.punta_y)))


def seccion(p, G, f):
    """Contorno del pabellón a la fracción f de su alto (0 = filetín, 1 = culet).
    Es lo que copia el asiento: el hueco tiene la forma real de la gema."""
    ox, oy = _punta(p)  # el pabellón se inclina parejo: a la fracción f lleva f del corrimiento
    if escalonado(p):
        a, b = _semiejes(p)
        d = _entrada(f, _ESC_PABELLON) * min(a, b)
        return [(x * (a - d) / a + f * ox, y * (b - d) / b + f * oy) for x, y in G]
    return [(x * (1.0 - f) + f * ox, y * (1.0 - f) + f * oy) for x, y in G]


# --- mallas -------------------------------------------------------------------

def _anillo(bm, pts, z):
    return [bm.verts.new((x, y, z)) for x, y in pts]


def _loft(bm, anillos, cerrado=False, tapas=False):
    pares = list(zip(anillos, anillos[1:]))
    if cerrado:
        pares.append((anillos[-1], anillos[0]))
    for r0, r1 in pares:
        n = len(r0)
        for i in range(n):
            bm.faces.new((r0[i], r0[(i + 1) % n], r1[(i + 1) % n], r1[i]))
    if tapas:
        bm.faces.new(anillos[0])
        bm.faces.new(anillos[-1])


def _cerrar(bm):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return abs(bm.calc_volume())


def _gema(p):
    """La piedra. Brillante: mesa, 8 estrellas, 8 cometas, 16 medias lunas arriba;
    16 medias lunas y 8 principales abajo (57 facetas). Esmeralda: escalones."""
    G = filetin(p)
    W, g, hc, hp = medidas(p)
    bm = bmesh.new()
    arriba = _anillo(bm, G, g / 2.0)
    abajo = _anillo(bm, G, -g / 2.0)
    _loft(bm, [abajo, arriba], cerrado=False)

    ox, oy = _punta(p)
    if escalonado(p):
        a, b = _semiejes(p)
        m = min(a, b)

        def esc(d, z, f=0.0):
            return _anillo(bm, [(x * (a - d * m) / a + f * ox, y * (b - d * m) / b + f * oy) for x, y in G], z)
        corona = [arriba] + [esc(d, g / 2.0 + f * hc) for d, f in _ESC_CORONA[1:]]
        pabellon = [abajo] + [esc(d, -g / 2.0 - f * hp, f) for d, f in _ESC_PABELLON[1:]]
        _loft(bm, corona)
        _loft(bm, pabellon)
        bm.faces.new(corona[-1])
        bm.faces.new(pabellon[-1])
        return bm, _cerrar(bm)

    st = _MESA
    sm = st + 0.5 * (1.0 - st)    # punta de las estrellas: a mitad de camino al filetín
    sl = 0.23                     # medias lunas de abajo: llegan al 77 % del pabellón
    zt = g / 2.0 + hc
    zm = g / 2.0 + hc * (1.0 - sm) / (1.0 - st)
    T = [bm.verts.new((st * G[8 * k][0], st * G[8 * k][1], zt)) for k in range(8)]
    M = [bm.verts.new((sm * G[8 * k + 4][0], sm * G[8 * k + 4][1], zm)) for k in range(8)]
    L = [bm.verts.new((sl * G[8 * k + 4][0] + (1.0 - sl) * ox, sl * G[8 * k + 4][1] + (1.0 - sl) * oy,
                       -g / 2.0 - hp * (1.0 - sl)))
         for k in range(8)]
    C = bm.verts.new((ox, oy, -g / 2.0 - hp))
    bm.faces.new(T)  # mesa
    for k in range(8):
        k1 = (k + 1) % 8
        j = 8 * k
        tramo1 = [arriba[(j + i) % _N] for i in range(5)]
        tramo2 = [arriba[(j + 4 + i) % _N] for i in range(5)]
        bm.faces.new((T[k], T[k1], M[k]))                       # estrella
        bm.faces.new((T[k], M[k - 1], arriba[j], M[k]))         # cometa
        bm.faces.new(tramo1 + [M[k]])                           # medias lunas
        bm.faces.new(tramo2 + [M[k]])
        bajo1 = [abajo[(j + i) % _N] for i in range(5)]
        bajo2 = [abajo[(j + 4 + i) % _N] for i in range(5)]
        bm.faces.new(bajo1 + [L[k]])
        bm.faces.new(bajo2 + [L[k]])
        bm.faces.new((abajo[j], L[k], C, L[k - 1]))             # principal
    return bm, _cerrar(bm)


def _desplazar(P, d):
    """Contorno corrido `d` mm hacia afuera (d < 0: hacia adentro), por la
    bisectriz de cada vértice. En una punta el corrimiento crece (como la punta en
    V de un bisel de verdad), con tope ×2 para que no salga una espina."""
    n, out = len(P), []
    for i in range(n):
        x0, y0 = P[i - 1]
        x1, y1 = P[i]
        x2, y2 = P[(i + 1) % n]
        e1 = Vector((x1 - x0, y1 - y0))
        e2 = Vector((x2 - x1, y2 - y1))
        if e1.length < 1e-12 or e2.length < 1e-12:
            out.append((x1, y1))
            continue
        e1.normalize()
        e2.normalize()
        n1 = Vector((e1.y, -e1.x))
        n2 = Vector((e2.y, -e2.x))
        m = n1 + n2
        if m.length < 1e-9:
            m = n1
        m.normalize()
        f = min(1.0 / max(m.dot(n1), 1e-3), 2.0)
        out.append((x1 + m.x * d * f, y1 + m.y * d * f))
    return out


def _normales(P):
    """Normal hacia afuera de cada vértice del contorno"""
    n, out = len(P), []
    for i in range(n):
        t = Vector((P[(i + 1) % n][0] - P[i - 1][0], P[(i + 1) % n][1] - P[i - 1][1]))
        out.append(Vector((t.y, -t.x)).normalized())
    return out


def _bisel(p):
    G = filetin(p)
    W, g, hc, hp = medidas(p)
    z_top, z_bot = g / 2.0 + p.sobre, -g / 2.0 - p.bajo
    f = min(p.bajo / hp, 0.85)  # hasta dónde copia el pabellón por dentro
    afuera = _desplazar(G, p.pared)
    bm = bmesh.new()
    _loft(bm, [
        _anillo(bm, afuera, z_bot),
        _anillo(bm, afuera, z_top),
        _anillo(bm, G, z_top),            # pared interior al ras del filetín
        _anillo(bm, G, -g / 2.0),
        _anillo(bm, seccion(p, G, f), z_bot),  # asiento: la forma del pabellón
    ], cerrado=True)
    return bm, _cerrar(bm)


_PUNTAS = {'PERA': (0.0,), 'MARQUESA': (0.0, math.pi), 'CORAZON': (1.5 * math.pi,)}


def angulos_garras(p):
    """Dónde va cada garra (ángulo en la dirección (a·cos θ, b·sin θ)), sin el
    giro propio de cada una. Las de las puntas van al final de la lista."""
    a, b = _semiejes(p)
    P = _contorno(p)
    n = max(1, p.n_garras)
    giro = math.pi / n + p.giro_garras  # entre los ejes: 4 garras a 45°, 6 a 30°
    if p.corte != 'SVG':
        # cada punta lleva su garra (la V de la pera, la marquesa y el corazón):
        # una punta sin proteger es la que se despicha
        return [giro + 2.0 * math.pi * i / n for i in range(n)] + list(_PUNTAS.get(p.corte, ()))

    def en(th):
        return Vector(_rayo(P, a * math.cos(th), b * math.sin(th)))
    # Dibujo libre: una garra en cada punta (esquina de menos de 100°) y el resto
    # hasta completar las pedidas, cada una donde quede más lejos de las ya
    # puestas. Un triángulo con 6: puntas y mitad de cada lado.
    angulos = [math.atan2(y / b, x / a) for (x, y), ang in esquinas(P) if ang < 100.0]
    candidatos = [giro + 2.0 * math.pi * k / _N for k in range(_N)]
    while len(angulos) < n:
        puestas = [en(t) for t in angulos]
        angulos.append(max(candidatos, key=lambda t: min(((en(t) - q).length for q in puestas),
                                                          default=0.0)))
    return angulos


def _garras(p):
    """Palitos: cilindro con la punta redonda, parado junto al filetín, tocándolo
    sin morderlo. El asiento de la piedra en la garra y el doblado los hace el
    joyero en el metal (pedido de Leo, 4-dic). Un aro abajo las une. Partes
    encimadas en una sola malla: el solver MANIFOLD de Fusionar las une bien."""
    G = filetin(p)
    W, g, hc, hp = medidas(p)
    a, b = _semiejes(p)
    P = _contorno(p)
    r = p.grosor / 2.0
    z_top, z_bot = g / 2.0 + p.sobre, -g / 2.0 - p.bajo
    bm = bmesh.new()
    propios = [it.giro for it in p.garras_giro]
    for i, th in enumerate(angulos_garras(p)):
        th += propios[i] if i < len(propios) else 0.0
        q = Vector(_rayo(P, a * math.cos(th), b * math.sin(th)))
        q2 = Vector(_rayo(P, a * math.cos(th + 1e-3), b * math.sin(th + 1e-3)))
        q0 = Vector(_rayo(P, a * math.cos(th - 1e-3), b * math.sin(th - 1e-3)))
        t = q2 - q0
        nrm = Vector((t.y, -t.x)).normalized()
        c = q + nrm * r  # tangente al filetín
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=16, radius1=r, radius2=r,
                              depth=z_top - z_bot,
                              matrix=Matrix.Translation((c.x, c.y, (z_top + z_bot) / 2.0)))
        bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=8, radius=r,
                                  matrix=Matrix.Translation((c.x, c.y, z_top)))
    # aro: sigue el contorno por el centro de las garras, cerca de su pie
    rg = 0.75 * r
    eje = _desplazar(G, r)[::2]
    nrms = _normales(eje)
    z_aro = z_bot + rg
    anillos = []
    for (x, y), nv in zip(eje, nrms):
        anillos.append([bm.verts.new((x + nv.x * rg * math.cos(ph), y + nv.y * rg * math.cos(ph),
                                      z_aro + rg * math.sin(ph)))
                        for ph in (2.0 * math.pi * s / 8 for s in range(8))])
    _loft(bm, anillos, cerrado=True)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm, 0.0


def _asiento(p):
    """El hueco: columna sobre el filetín (lo que estorba a la gema), el pabellón
    exacto con holgura y el agujero hacia abajo, que deja pasar luz y limpiar."""
    G = filetin(p)
    W, g, hc, hp = medidas(p)
    f = 1.0 - p.agujero  # donde el pabellón ya mide lo que el agujero
    h = p.holgura
    # La columna sube hasta salir de la pieza: con la gema hundida bajo la
    # superficie (a ras o más), 1,5 mm sobre el filetín no alcanzaban y quedaba
    # un hueco cerrado con la piedra tapada por metal.
    arriba = g / 2.0 + p.sobre_asiento
    gema, pieza = p.id_data, p.pieza
    if pieza is not None and gema is not None:
        a_local = gema.matrix_world.inverted() @ pieza.matrix_world
        arriba = max(arriba, max((a_local @ Vector(c)).z for c in pieza.bound_box) + 0.5)
    bm = bmesh.new()
    _loft(bm, [
        _anillo(bm, _desplazar(G, h), arriba),
        _anillo(bm, _desplazar(G, h), -g / 2.0),
        _anillo(bm, _desplazar(seccion(p, G, f), h), -g / 2.0 - f * hp),
        _anillo(bm, _desplazar(seccion(p, G, f), h), -g / 2.0 - hp - p.profundidad),
    ], tapas=True)
    return bm, _cerrar(bm)


# --- objeto vivo -------------------------------------------------------------

def hijo(gema, rol):
    return next((c for c in gema.children if c.get(ROL) == rol), None)


def gema_de(obj):
    """La gema viva de `obj`: él mismo, o su padre si es el engaste o el asiento"""
    if obj is None:
        return None
    g = getattr(obj, "siro_gema", None)
    if g is not None and g.activo:
        return obj
    if obj.get(ROL) and obj.parent is not None and obj.parent.siro_gema.activo:
        return obj.parent
    return None


_MATERIAL_V = 2  # subir si cambia la receta: los materiales viejos se rehacen solos


def _material(p):
    """Material de gema de verdad: transmisión total, sin rugosidad, el índice de
    refracción de la piedra y el color como tinte. En Vista realista (Material
    Preview, EEVEE con trazado de rayos) refracta y destella en las facetas; en
    la vista Sólida va translúcido y con reflejo duro, para que las facetas
    brillen igual."""
    _id, nombre, _d, color, ior = _PIEDRA[p.piedra]
    clave = f"SiroGema·{nombre}"
    mat = bpy.data.materials.get(clave)
    if mat is not None and mat.get("siro_v") == _MATERIAL_V:
        return mat
    if mat is None:
        mat = bpy.data.materials.new(clave)
    mat["siro_v"] = _MATERIAL_V
    # vista Sólida
    mat.diffuse_color = (*color[:3], 0.55)
    mat.roughness = 0.0
    mat.metallic = 0.0
    # EEVEE: refracción trazada y espesor de sólido, no de lámina
    mat.use_raytrace_refraction = True
    mat.thickness_mode = 'SPHERE'
    mat.use_backface_culling = False
    mat.use_nodes = True
    nodos = mat.node_tree.nodes
    bsdf = next((n for n in nodos if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is None:
        bsdf = nodos.new("ShaderNodeBsdfPrincipled")
        salida = next(n for n in nodos if n.type == 'OUTPUT_MATERIAL')
        mat.node_tree.links.new(bsdf.outputs[0], salida.inputs[0])
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Transmission Weight"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = 0.0
    bsdf.inputs["IOR"].default_value = ior
    bsdf.inputs["Specular IOR Level"].default_value = 0.5
    return mat


def _poner_hijo(gema, rol, bm):
    """Crea, rehace o borra (bm None) el hijo con ese rol"""
    obj = hijo(gema, rol)
    if bm is None:
        if obj is not None:
            me = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if not me.users:
                bpy.data.meshes.remove(me)
        return
    if obj is None:
        nombre = "Engaste" if rol == 'ENGASTE' else "Asiento"
        obj = bpy.data.objects.new(nombre, bpy.data.meshes.new(nombre))
        for col in gema.users_collection:
            col.objects.link(obj)
        obj.parent = gema
        obj[ROL] = rol
        if rol == 'ASIENTO':
            obj.display_type = 'WIRE'  # es un hueco: se ve, no tapa
            obj.hide_render = True
    bm.to_mesh(obj.data)
    obj.data.update()


def _reconstruir(self, context):
    gema = self.id_data
    if not self.activo or gema is None or gema.type != 'MESH':
        return
    from . import vivo
    bm, vol = _gema(self)
    bm.to_mesh(gema.data)
    bm.free()
    if gema.data.materials:
        gema.data.materials[0] = _material(self)
    else:
        gema.data.materials.append(_material(self))
    gema.data.update()
    self["volumen"] = vol  # por clave: no dispara este mismo update
    vivo.bloquear_escala(gema)
    # ponytail: si el engaste ya se fusionó a mano (Fusionar borra la pieza), el
    # próximo cambio lo vuelve a crear; Engastar en la pieza lo apaga para que no
    if self.engaste == 'GARRAS':
        cuantas = len(angulos_garras(self))
        while len(self.garras_giro) < cuantas:
            self.garras_giro.add()
        while len(self.garras_giro) > cuantas:
            self.garras_giro.remove(len(self.garras_giro) - 1)
    metal = {'GARRAS': _garras, 'BISEL': _bisel}.get(self.engaste)
    self["exterior"] = (0.0, 0.0)
    for rol, hacer in (('ENGASTE', metal), ('ASIENTO', _asiento if self.asiento else None)):
        bm = hacer(self)[0] if hacer else None
        _poner_hijo(gema, rol, bm)
        if bm is not None:
            if rol == 'ENGASTE':
                # la medida por fuera del metal, para el panel (que no calcula)
                xs = [v.co.x for v in bm.verts]
                ys = [v.co.y for v in bm.verts]
                self["exterior"] = (max(xs) - min(xs), max(ys) - min(ys))
            bm.free()


def _al_cambiar_largo(self, context):
    if self.proporcion_fija and self.get("razon"):
        self["ancho"] = self.largo / self["razon"]
    _reconstruir(self, context)


def _al_cambiar_ancho(self, context):
    if self.proporcion_fija and self.get("razon"):
        self["largo"] = self.ancho * self["razon"]
    _reconstruir(self, context)


def _al_fijar(self, context):
    self["razon"] = self.largo / max(1e-6, self.ancho)


def _al_girar_una(self, context):
    _reconstruir(self.id_data.siro_gema, context)


class SIRO_PG_garra(bpy.types.PropertyGroup):
    giro: bpy.props.FloatProperty(name="Giro", description="Corre esta garra por el borde de la piedra",
                                  default=0.0, subtype='ANGLE', update=_al_girar_una)


def _al_cambiar_corte(self, context):
    # cada corte nace con su proporción típica (oval 1,4 : 1, marquesa 2 : 1...);
    # la forma propia, con la de su dibujo
    proporcion = _PROPORCION[self.corte]
    if self.corte == 'SVG':
        proporcion = self.id_data.get(SVG_PROPORCION, 1.0)
    self["ancho"] = self.largo / proporcion
    self["razon"] = proporcion
    _reconstruir(self, context)


# «Forma propia» como casilla aparte y la lista de cortes sin ella: dos perillas
# virtuales (get/set, no se guardan) sobre `corte`. Así los .blend viejos y todo
# el código que pregunta `p.corte == 'SVG'` siguen igual.
_N_SVG = [c[0] for c in CORTES].index('SVG')
_N_OVAL = [c[0] for c in CORTES].index('OVAL')
PREVIO = "siro_corte_previo"  # en la gema: el corte que había antes de marcar la casilla


def _get_lista(self):
    n = self.get("corte", 0)
    return self.id_data.get(PREVIO, _N_OVAL) if n == _N_SVG else n


def _set_lista(self, valor):
    self["corte"] = valor


def _get_propia(self):
    return self.get("corte", 0) == _N_SVG


def _set_propia(self, valor):
    n = self.get("corte", 0)
    if valor and n != _N_SVG:
        self.id_data[PREVIO] = n
        self["corte"] = _N_SVG
    elif not valor and n == _N_SVG:
        self["corte"] = self.id_data.get(PREVIO, _N_OVAL)


def quilates(p):
    return p.volumen * _PIEDRA[p.piedra][2] / 1000.0 / 0.2


def _mm(name, desc, default, minimo=0.0):
    return bpy.props.FloatProperty(name=name, description=desc, default=default, min=minimo,
                                   unit='LENGTH', update=_reconstruir)


def _pieza_valida(self, obj):
    return obj.type == 'MESH' and not obj.get(ROL) and not obj.siro_gema.activo


class SIRO_PG_gema(bpy.types.PropertyGroup):
    activo: bpy.props.BoolProperty(name="Gema viva", default=False)
    corte: bpy.props.EnumProperty(name="Corte", items=[c[:3] for c in CORTES], default='REDONDO',
                                  update=_al_cambiar_corte)
    corte_lista: bpy.props.EnumProperty(
        name="Corte", items=[(i, n, d, '', k) for k, (i, n, d, _r) in enumerate(CORTES) if i != 'SVG'],
        get=_get_lista, set=_set_lista, update=_al_cambiar_corte)
    forma_propia: bpy.props.BoolProperty(
        name="Forma propia",
        description="El contorno de tu piedra desde un SVG o una imagen, en vez de un corte de la lista",
        get=_get_propia, set=_set_propia, update=_al_cambiar_corte)
    largo: bpy.props.FloatProperty(name="Largo (X)", description="Medida de la PIEDRA de izquierda a derecha (eje X; en una forma propia, el ancho del dibujo). En el redondo, el diámetro. Sin las garras ni el bisel",
                                   default=6.5, min=0.5, unit='LENGTH', update=_al_cambiar_largo)
    ancho: bpy.props.FloatProperty(name="Ancho (Y)", description="Medida de la PIEDRA de adelante hacia atrás (eje Y; en una forma propia, el alto del dibujo). Sin las garras ni el bisel",
                                   default=6.5, min=0.5, unit='LENGTH', update=_al_cambiar_ancho)
    proporcion_fija: bpy.props.BoolProperty(name="Proporción fija",
                                            description="Cambiar el largo cambia el ancho en la misma proporción, y al revés",
                                            default=True, update=_al_fijar)
    facetado: bpy.props.EnumProperty(name="Facetado", items=FACETADOS, default='BRILLANTE',
                                     update=_reconstruir)
    svg_nombre: bpy.props.StringProperty(name="SVG", default="")
    piedra: bpy.props.EnumProperty(name="Piedra", items=[(i, n, f"{d:.2f} g/cm³ · índice {ior}") for i, n, d, _c, ior in PIEDRAS],
                                   default='DIAMANTE', update=_reconstruir)
    engaste: bpy.props.EnumProperty(name="Engaste", items=ENGASTES, default='GARRAS', update=_reconstruir)
    n_garras: bpy.props.IntProperty(name="Garras", description="Cuántas garras, además de las de las puntas",
                                    default=4, min=1, soft_max=12, update=_reconstruir)
    garras_giro: bpy.props.CollectionProperty(type=SIRO_PG_garra)
    grosor: _mm("Grosor", "Diámetro de cada garra", 0.9, 0.3)
    giro_garras: bpy.props.FloatProperty(name="Giro de todas", description="Gira todas las garras juntas alrededor de la gema",
                                         default=0.0, subtype='ANGLE', update=_reconstruir)
    pared: _mm("Pared", "Espesor del bisel", 0.6, 0.2)
    sobre: _mm("Sobre el filetín", "Cuánto sube el metal por encima del borde de la gema", 0.6)
    bajo: _mm("Bajo el filetín", "Cuánto baja el engaste por debajo del borde de la gema", 1.5, 0.2)
    asiento: bpy.props.BoolProperty(name="Ver asiento",
                                    description="Muestra el hueco que se va a restar. Al engastar se resta siempre",
                                    default=True, update=_reconstruir)
    sobre_asiento: _mm("Despeje arriba", "Columna libre sobre la gema: el metal que estorba al meterla", 1.5)
    agujero: bpy.props.FloatProperty(name="Agujero", description="Tamaño del agujero de abajo, como fracción de la gema",
                                     default=0.5, min=0.1, max=0.9, subtype='FACTOR', update=_reconstruir)
    punta_x: bpy.props.FloatProperty(
        name="Punta X", description="Corre la punta de abajo de la piedra a lo largo (X). 0 = al centro",
        default=0.0, unit='LENGTH', step=5, update=_reconstruir)
    punta_y: bpy.props.FloatProperty(
        name="Punta Y", description="Corre la punta de abajo de la piedra a lo ancho (Y). 0 = al centro",
        default=0.0, unit='LENGTH', step=5, update=_reconstruir)
    profundidad: _mm("Agujero hacia abajo", "Cuánto sigue el agujero bajo la punta de la gema", 3.0)
    holgura: _mm("Holgura", "Juego entre la gema y su hueco", 0.05)
    pieza: bpy.props.PointerProperty(name="Pieza", type=bpy.types.Object, poll=_pieza_valida,
                                     description="Dónde se engasta: recibe el metal y el hueco")
    volumen: bpy.props.FloatProperty(default=0.0, options={'HIDDEN'})
    exterior: bpy.props.FloatVectorProperty(size=2, default=(0.0, 0.0), options={'HIDDEN'})


class SIRO_OT_gema_add(bpy.types.Operator):
    """Nueva gema con garras y asiento. Si hay una pieza seleccionada, la gema nace
    arriba de ella y queda apuntada como la pieza donde se engasta"""
    bl_idname = "siro.gema_add"
    bl_label = "Nueva gema"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        pieza = context.active_object
        if pieza is not None and not _pieza_valida(None, pieza):
            pieza = None
        gema = bpy.data.objects.new("Gema", bpy.data.meshes.new("Gema"))
        context.collection.objects.link(gema)
        if pieza is not None:
            # al ras de lo más alto de la pieza, al centro: el filetín sobre el sello
            esquinas = [pieza.matrix_world @ Vector(c) for c in pieza.bound_box]
            gema.location = (sum(v.x for v in esquinas) / 8.0, sum(v.y for v in esquinas) / 8.0,
                             max(v.z for v in esquinas))
        else:
            gema.location = context.scene.cursor.location
        p = gema.siro_gema
        p.activo = True
        p["razon"] = p.largo / p.ancho
        if pieza is not None:
            p.pieza = pieza
        _reconstruir(p, context)
        for o in context.selected_objects:
            o.select_set(False)
        gema.select_set(True)
        context.view_layer.objects.active = gema
        return {'FINISHED'}


def contorno_svg(ruta):
    """El contorno cerrado más grande del SVG, en sus unidades, antihorario.

    Lo lee el importador de Blender (`import_curve.svg`) —curvas Bézier, rectas,
    transformaciones del SVG— y se borra todo lo que creó apenas se toma el
    contorno: la gema guarda solo los números, no depende del archivo."""
    from mathutils.geometry import interpolate_bezier

    antes_obj, antes_col = set(bpy.data.objects), set(bpy.data.collections)
    antes_curv, antes_mat = set(bpy.data.curves), set(bpy.data.materials)
    bpy.ops.import_curve.svg(filepath=ruta)
    nuevos = [o for o in bpy.data.objects if o not in antes_obj]
    lazos = []
    try:
        for o in nuevos:
            if o.type != 'CURVE':
                continue
            mw = o.matrix_world
            for sp in o.data.splines:
                pts = []
                if sp.type == 'BEZIER':
                    bz = sp.bezier_points
                    tramos = len(bz) if sp.use_cyclic_u else len(bz) - 1
                    for i in range(tramos):
                        p0, p1 = bz[i], bz[(i + 1) % len(bz)]
                        pts += interpolate_bezier(p0.co, p0.handle_right, p1.handle_left, p1.co, 24)[:-1]
                else:
                    pts = [pt.co.to_3d() for pt in sp.points]
                pts = [(mw @ Vector(v[:3])).to_2d() for v in pts]
                if len(pts) >= 3:
                    lazos.append(pts)
    finally:
        for o in nuevos:
            bpy.data.objects.remove(o, do_unlink=True)
        for c in [c for c in bpy.data.curves if c not in antes_curv and not c.users]:
            bpy.data.curves.remove(c)
        for m in [m for m in bpy.data.materials if m not in antes_mat and not m.users]:
            bpy.data.materials.remove(m)
        for c in [c for c in bpy.data.collections if c not in antes_col]:
            bpy.data.collections.remove(c)

    def area(P):
        return sum(P[i - 1].x * P[i].y - P[i].x * P[i - 1].y for i in range(len(P))) / 2.0
    if not lazos:
        return None
    P = max(lazos, key=lambda L: abs(area(L)))
    # sin puntos repetidos (el cierre del trazado, nodos encimados)
    limpio = [P[0]]
    for v in P[1:]:
        if (v - limpio[-1]).length > 1e-7:
            limpio.append(v)
    if (limpio[0] - limpio[-1]).length <= 1e-7:
        limpio.pop()
    if area(limpio) < 0:
        limpio.reverse()
    return [(v.x, v.y) for v in limpio]


def _lazos_iso(campo, nivel=0.5):
    """Marching squares: los lazos cerrados donde `campo` cruza `nivel`, en píxeles
    (x = columna, y = fila). El campo se rodea de ceros, así todo lazo cierra."""
    import numpy as np
    c = np.pad(campo.astype(np.float64), 1)
    h, w = c.shape
    arriba = c >= nivel
    # índice de la celda: bit 1 = (i, j), 2 = (i, j+1), 4 = (i+1, j+1), 8 = (i+1, j)
    caso = (arriba[:-1, :-1] * 1 + arriba[:-1, 1:] * 2 + arriba[1:, 1:] * 4 + arriba[1:, :-1] * 8)

    def punto(a):
        # a = ((fila, col), (fila, col)): la arista de la grilla, se interpola en ella
        (i0, j0), (i1, j1) = a
        v0, v1 = c[i0, j0], c[i1, j1]
        t = 0.5 if v1 == v0 else (nivel - v0) / (v1 - v0)
        return (j0 + (j1 - j0) * t - 1.0, i0 + (i1 - i0) * t - 1.0)

    # aristas de la celda (i, j): S = arriba, E = derecha, N = abajo, O = izquierda
    def ar(i, j, lado):
        return {'S': ((i, j), (i, j + 1)), 'E': ((i, j + 1), (i + 1, j + 1)),
                'N': ((i + 1, j), (i + 1, j + 1)), 'O': ((i, j), (i + 1, j))}[lado]
    # segmentos por caso, orientados con el adentro a la izquierda
    TABLA = {1: [('O', 'S')], 2: [('S', 'E')], 3: [('O', 'E')], 4: [('E', 'N')],
             5: [('O', 'N'), ('E', 'S')], 6: [('S', 'N')], 7: [('O', 'N')], 8: [('N', 'O')],
             9: [('N', 'S')], 10: [('N', 'E'), ('S', 'O')], 11: [('N', 'E')], 12: [('E', 'O')],
             13: [('E', 'S')], 14: [('S', 'O')]}
    siguiente = {}
    for i, j in zip(*np.nonzero((caso > 0) & (caso < 15))):
        for a, b in TABLA[int(caso[i, j])]:
            siguiente[ar(i, j, a)] = ar(i, j, b)
    lazos = []
    while siguiente:
        inicio, nxt = siguiente.popitem()
        lazo = [punto(inicio)]
        while nxt != inicio and nxt in siguiente:
            lazo.append(punto(nxt))
            nxt = siguiente.pop(nxt)
        if len(lazo) >= 3:
            lazos.append(lazo)
    return lazos


def _esquinas_rehechas(P, corto=3.0):
    """Una punta de imagen sale redondeada por los píxeles: dos o tres vértices a
    menos de `corto` px que reparten el quiebre (un triángulo daba seis «esquinas»
    de 120° en vez de tres de 60°). Cada tramo corto entre dos que doblan hacia el
    mismo lado se reemplaza por el cruce de las rectas vecinas: la punta exacta."""
    P = [Vector(q) for q in P]

    def giro(a, b, c):
        return (b - a).cross(c - b)
    cambio = True
    while cambio and len(P) > 3:
        cambio = False
        n = len(P)
        for i in range(n):
            a, b, c, d = P[i - 1], P[i], P[(i + 1) % n], P[(i + 2) % n]
            if (c - b).length >= corto or giro(a, b, c) * giro(b, c, d) <= 0:
                continue
            x = intersect_line_line_2d(a, a + (b - a) * 1e3, d, d + (c - d) * 1e3)
            if x is None or (x - (b + c) / 2).length > 4 * corto:
                continue
            P[i] = Vector(x)
            del P[(i + 1) % n]
            cambio = True
            break
    return [(q.x, q.y) for q in P]


def contorno_imagen(ruta, tolerancia):
    """(contorno, hubo_alpha) desde una imagen raster: la silueta (el alpha, o el
    fondo adivinado por el color de las esquinas, como el relieve), sin la escalera
    de píxeles y simplificada. contorno = None si la forma es demasiado chica."""
    import numpy as np
    from . import depthmap_relief
    from .shape_cut import _rdp

    img = bpy.data.images.load(ruta, check_existing=False)
    try:
        px = depthmap_relief.leer_pixeles(img)
    finally:
        bpy.data.images.remove(img)
    paso = max(1, math.ceil(max(px.shape[:2]) / 1024))
    px = px[::paso, ::paso]
    mask, hubo_alpha = depthmap_relief.silueta(px, tolerancia)
    if mask.sum() < 100:
        return None, hubo_alpha
    campo = px[..., 3] if hubo_alpha else mask.astype(np.float32)
    # caja 3×3: borra la escalera de píxeles de una máscara dura
    a = np.pad(campo, 1, mode='edge')
    campo = sum(a[di:di + campo.shape[0], dj:dj + campo.shape[1]] for di in range(3) for dj in range(3)) / 9.0

    def area(P):
        return sum(P[k - 1][0] * P[k][1] - P[k][0] * P[k - 1][1] for k in range(len(P))) / 2.0
    lazos = _lazos_iso(campo)
    if not lazos:
        return None, hubo_alpha
    P = max(lazos, key=lambda L: abs(area(L)))
    abierto = [Vector((x, y, 0.0)) for x, y in P] + [Vector((P[0][0], P[0][1], 0.0))]
    P = _esquinas_rehechas([(v.x, v.y) for v in _rdp(abierto, 0.35)][:-1])
    if len(P) < 3:
        return None, hubo_alpha
    if area(P) < 0:
        P.reverse()
    return P, hubo_alpha


class SIRO_OT_gema_svg(bpy.types.Operator):
    """Usa el contorno de tu piedra desde un SVG (el trazado cerrado más grande) o una imagen: PNG, JPG… (con fondo transparente es exacto). Se guarda en la gema: el archivo ya no hace falta"""
    bl_idname = "siro.gema_svg"
    bl_label = "Cargar forma"
    bl_options = {'REGISTER', 'UNDO'}

    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_glob: bpy.props.StringProperty(
        default="*.svg;" + ";".join("*" + e for e in sorted(bpy.path.extensions_image)), options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return gema_de(context.active_object) is not None

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        import os

        gema = gema_de(context.active_object)
        activo = context.view_layer.objects.active
        es_svg = self.filepath.lower().endswith(".svg")
        hubo_alpha = True
        try:
            if es_svg:
                P = contorno_svg(self.filepath)
            else:
                P, hubo_alpha = contorno_imagen(self.filepath, context.scene.siro_dm_tolerancia)
        except (RuntimeError, OSError) as e:
            self.report({'ERROR'}, f"No pude leer la imagen: {e}")
            return {'CANCELLED'}
        context.view_layer.objects.active = activo
        if not P:
            self.report({'ERROR'}, "El SVG no tiene ningún trazado cerrado" if es_svg else
                        "No encontré una forma en la imagen: usa un fondo transparente o liso")
            return {'CANCELLED'}
        xs, ys = [q[0] for q in P], [q[1] for q in P]
        cx, cy = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        if w < 1e-9 or h < 1e-9:
            self.report({'ERROR'}, "La forma no tiene superficie")
            return {'CANCELLED'}
        gema[SVG_KEY] = [c for x, y in P for c in ((x - cx) / (w / 2.0), (y - cy) / (h / 2.0))]
        gema[SVG_PROPORCION] = w / h
        p = gema.siro_gema
        p["svg_nombre"] = os.path.basename(self.filepath)
        p["corte"] = [c[0] for c in CORTES].index('SVG')  # por clave: una sola reconstrucción
        _al_cambiar_corte(p, context)  # ancho con la proporción del dibujo, y reconstruye
        n = len(esquinas(_contorno(p)))
        if not hubo_alpha:
            self.report({'WARNING'}, "Sin fondo transparente: la forma se adivinó por el color de las esquinas. "
                                     "Ajusta la Tolerancia de fondo del relieve o usa un PNG con transparencia")
        else:
            self.report({'INFO'}, f"Forma de {p.svg_nombre}: {len(P)} puntos, {n} esquinas vivas")
        return {'FINISHED'}


def _arbol(obj, dg):
    """BVH de la malla evaluada en coordenadas de mundo"""
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    mw = obj.matrix_world
    arbol = BVHTree.FromPolygons([mw @ v.co for v in me.vertices], [tuple(q.vertices) for q in me.polygons])
    ev.to_mesh_clear()
    return arbol


def _se_tocan(context, a, b):
    dg = context.evaluated_depsgraph_get()
    return bool(_arbol(a, dg).overlap(_arbol(b, dg)))


def gema_seleccionada(context):
    """La gema de la selección, sea la activa o no (como en Restar, el orden no importa)"""
    g = gema_de(context.active_object)
    if g is None:
        g = next((gema_de(o) for o in context.selected_objects if gema_de(o) is not None), None)
    return g


def piezas_seleccionadas(context):
    return [o for o in context.selected_objects if _pieza_valida(None, o) and gema_de(o) is None]


class SIRO_OT_gema_engastar(bpy.types.Operator):
    """Como Restar, con la forma de la gema: le saca a la pieza el asiento (hueco y agujero) y le fusiona el engaste. La pieza es la seleccionada junto con la gema o, si no hay, la que la gema toca"""
    bl_idname = "siro.gema_engastar"
    bl_label = "Engastar en la pieza"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return gema_seleccionada(context) is not None

    def execute(self, context):
        gema = gema_seleccionada(context)
        p = gema.siro_gema
        elegidas = piezas_seleccionadas(context)
        asiento_antes = p.asiento

        def armar(pieza):
            # Rehecho desde donde está la gema AHORA (pudo moverse desde el último
            # cambio) y con la columna saliendo de ESTA pieza
            p["asiento"] = True  # el hueco se resta siempre
            if pieza is not None:
                p.pieza = pieza
            context.view_layer.update()
            _reconstruir(p, context)
            return hijo(gema, 'ASIENTO')

        def no_toca(msg):
            p["asiento"] = asiento_antes
            _reconstruir(p, context)
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}

        if elegidas:
            pieza = elegidas[0]
            asiento = armar(pieza)
            if not _se_tocan(context, asiento, pieza):
                return no_toca(f"La gema no toca {pieza.name}: acércala o húndela en la pieza")
        else:
            # sin pieza seleccionada: la que toca el asiento (primero la anotada)
            asiento = armar(None)
            dg = context.evaluated_depsgraph_get()
            arbol = _arbol(asiento, dg)
            candidatas = [o for o in context.visible_objects
                          if _pieza_valida(None, o) and gema_de(o) is None]
            if p.pieza in candidatas:
                candidatas.remove(p.pieza)
                candidatas.insert(0, p.pieza)
            pieza = next((o for o in candidatas if arbol.overlap(_arbol(o, dg))), None)
            if pieza is None:
                return no_toca("La gema no toca ninguna pieza: apóyala o húndela, o selecciona la pieza con ella")
            if pieza is not p.pieza:
                armar(pieza)
        # El hueco PRIMERO: restado después, se comería la punta de las garras y
        # el asiento del bisel recién fusionados.
        respaldo = pieza.data.copy()  # si el engaste falla tras el hueco, nada a medias
        for rol, operacion in (('ASIENTO', 'DIFFERENCE'), ('ENGASTE', 'UNION')):
            h = hijo(gema, rol)
            if h is None:
                continue
            mw = h.matrix_world.copy()
            h.parent = None
            h.matrix_world = mw
            for o in context.selected_objects:
                o.select_set(False)
            h.select_set(True)
            pieza.select_set(True)
            context.view_layer.objects.active = pieza
            try:
                ok = 'FINISHED' in bpy.ops.siro.boolean(operation=operacion)
            except RuntimeError:  # el aviso de Restar ya salió; en scripts llega como excepción
                ok = False
            if not ok:
                # nada a medias: la pieza como estaba y la gema con sus hijos
                if respaldo is not None:
                    roto, pieza.data = pieza.data, respaldo
                    if roto is not respaldo and not roto.users:
                        bpy.data.meshes.remove(roto)
                bpy.data.objects.remove(h, do_unlink=True)
                p["asiento"] = asiento_antes
                _reconstruir(p, context)
                self.report({'ERROR'}, f"No se engastó en {pieza.name}: su malla no aguanta la resta. "
                                       "Pásale Reparar malla y vuelve a engastar")
                return {'CANCELLED'}

        if not respaldo.users:
            bpy.data.meshes.remove(respaldo)
        # ya están en la pieza: que no vuelvan con el próximo cambio de la gema
        p["engaste"] = 0  # 'NINGUNO'
        p["asiento"] = False
        for o in context.selected_objects:
            o.select_set(False)
        gema.select_set(True)
        context.view_layer.objects.active = gema
        self.report({'INFO'}, f"Gema engastada en {pieza.name}")
        return {'FINISHED'}
