"""SiroBuilder v0.31.0: texto que rodea un borde, un agujero, una gema, o va en el canto.

Uso (desde la raíz del repo, la carpeta que contiene `sirobuilder/`):

    blender -b --factory-startup --python tests/test_texto_borde.py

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
TOL = 0.15  # mm: el "O" sobresale del alto de mayúscula y el contorno está suavizado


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
    v = abs(bm.calc_volume())
    bm.free()
    return v


def donut(nombre, R=10.0, r=4.0, alto=2.0, loc=(0.0, 0.0, 0.0)):
    """Disco plano de radio R con agujero r, de z = 0 a z = alto (en su local)."""
    bm = bmesh.new()
    a = bmesh.ops.create_circle(bm, segments=64, radius=R)['verts']
    b = bmesh.ops.create_circle(bm, segments=64, radius=r)['verts']
    aristas = [e for e in bm.edges]
    bmesh.ops.bridge_loops(bm, edges=aristas)
    sube = bmesh.ops.extrude_face_region(bm, geom=bm.faces[:])
    for v in sube['geom']:
        if isinstance(v, bmesh.types.BMVert):
            v.co.z = alto
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(nombre)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(nombre, me)
    bpy.context.collection.objects.link(obj)
    obj.location = loc
    return obj


def cono(nombre, R=10.0, r=2.0, alto=3.0, loc=(0.0, 0.0, 0.0)):
    """Tronco de cono macizo: la cara de arriba es toda bisel."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=96, radius1=R, radius2=r, depth=alto)
    for v in bm.verts:
        v.co.z += alto / 2.0
    me = bpy.data.meshes.new(nombre)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(nombre, me)
    bpy.context.collection.objects.link(obj)
    obj.location = loc
    return obj


def nuevo_texto(*seleccion, activo=None):
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    for o in seleccion:
        o.select_set(True)
    bpy.context.view_layer.objects.active = activo or (seleccion[0] if seleccion else None)
    bpy.ops.siro.texto_add()
    return bpy.context.active_object


def radios(t, centro=(0.0, 0.0)):
    return [math.hypot(v.co.x - centro[0], v.co.y - centro[1]) for v in t.data.vertices]


def lectura(t, eje_cabeza, eje_avance):
    """De qué lado del texto está el palo de una «L»: proyección media de los vértices
    más altos de la letra (solo el palo llega arriba) menos la de todos, sobre el
    eje de avance. Negativa = el palo a la izquierda = se lee bien."""
    vs = [v.co for v in t.data.vertices]
    alto = [v.dot(eje_cabeza) for v in vs]
    tope = max(alto) - 0.25 * (max(alto) - min(alto))
    palo = [v for v, h in zip(vs, alto) if h >= tope]
    media = sum((v.dot(eje_avance) for v in vs)) / len(vs)
    return sum(v.dot(eje_avance) for v in palo) / len(palo) - media


def main():
    import sirobuilder
    sirobuilder.register()
    from sirobuilder.operators import texto as tx
    bpy.context.scene.unit_settings.system = 'METRIC'

    print("Borde exterior de un donut")
    d = donut("Donut", loc=(30.0, 0.0, 0.0))
    t = nuevo_texto(d)
    p = t.siro_texto
    check("seleccionar una pieza y Nuevo texto → rodea su borde",
          p.trayectoria == 'BORDE' and p.anillo is d and t.parent is d)
    p.alto, p.margen, p.profundidad = 1.5, 0.5, 0.4
    p.texto = "OBSEDIUM"
    rs = radios(t)
    zs = [v.co.z for v in t.data.vertices]
    check("franja dentro del borde: R − margen − alto … R − margen",
          min(rs) > 10.0 - 0.5 - 1.5 - TOL and max(rs) < 10.0 - 0.5 + TOL, f"r ∈ [{min(rs):.2f}, {max(rs):.2f}]")
    check("apoyado en la cara de arriba", min(zs) > 2.0 - tx.SOLAPE - 1e-3 and max(zs) < 2.0 + 0.4 + 1e-3,
          f"z ∈ [{min(zs):.2f}, {max(zs):.2f}]")
    check("arriba (posición 0)", sum(v.co.y for v in t.data.vertices) > 0)
    check("cerrado", abiertas(t) == 0 and len(t.data.polygons) > 0, f"abiertas={abiertas(t)}")
    check("informa el contorno", tx._info[t.name]["contorno"] == "Contorno 1 de 2: exterior",
          tx._info[t.name]["contorno"])

    p.texto = "L"
    medio = 10.0 - 0.5 - 0.75
    r_l = sum(radios(t)) / len(t.data.vertices)
    lee = lectura(t, Vector((0, 1, 0)), Vector((1, 0, 0)))
    check("sin girar: pies hacia el centro y se lee de izquierda a derecha",
          r_l < medio and lee < 0, f"r medio {r_l:.2f} (franja {medio:.2f}), palo {lee:+.2f}")
    p.girar = True
    rs = radios(t)
    r_l = sum(rs) / len(rs)
    check("girada: misma franja, pies hacia el borde",
          min(rs) > 10.0 - 2.0 - TOL and max(rs) < 9.5 + TOL and r_l > medio, f"r medio {r_l:.2f}")
    p.girar = False

    print("Agujero")
    p.texto = "OBSEDIUM"
    p.contorno = 2
    rs = radios(t)
    check("franja afuera del agujero: r + margen … r + margen + alto",
          min(rs) > 4.5 - TOL and max(rs) < 6.0 + TOL, f"r ∈ [{min(rs):.2f}, {max(rs):.2f}]")
    check("informa agujero", tx._info[t.name]["contorno"] == "Contorno 2 de 2: agujero")
    p.contorno = 7
    check("contorno de más: se queda en el último", tx._info[t.name]["contorno"] == "Contorno 2 de 2: agujero")
    p.contorno = 1

    print("Reverso")
    p.texto = "L"
    p.cara = 'ABAJO'
    zs = [v.co.z for v in t.data.vertices]
    check("en la cara de abajo", min(zs) > -0.4 - 1e-3 and max(zs) < tx.SOLAPE + 1e-3, f"z ∈ [{min(zs):.2f}, {max(zs):.2f}]")
    lee = lectura(t, Vector((0, 1, 0)), Vector((1, 0, 0)))
    check("espejada: desde abajo se lee bien", lee > 0, f"palo {lee:+.2f}")
    check("reverso cerrado", abiertas(t) == 0)
    p.cara = 'ARRIBA'

    print("Repartir")
    p.texto = "TE AMO"
    p.repartir = True
    p.abarca = 50.0
    angs = sorted(math.atan2(v.co.x, v.co.y) for v in t.data.vertices)
    hueco = max(max(b - a for a, b in zip(angs, angs[1:])), angs[0] + 2 * math.pi - angs[-1])
    tramo = 2 * math.pi - hueco
    check("50 %: media vuelta", abs(tramo - math.pi) < 0.08 * math.pi, f"{math.degrees(tramo):.0f}°")
    p.texto = "TEAMOTEAMO"
    p.abarca = 100.0
    angs = sorted(math.atan2(v.co.x, v.co.y) for v in t.data.vertices)
    huecos = [b - a for a, b in zip(angs, angs[1:])] + [angs[0] + 2 * math.pi - angs[-1]]
    entre = sorted(h for h in huecos if h > math.radians(2.5))  # entre letras (adentro, ~1,6°)
    junta, resto = entre[-1], entre[:-1]
    media = sum(resto) / len(resto)
    check("100 %: la junta mide como los huecos entre letras",
          len(entre) == 10 and abs(junta - media) < 0.4 * media,
          f"junta {math.degrees(junta):.1f}° · media {math.degrees(media):.1f}° · huecos {len(entre)}")
    p.repartir = False
    p.texto = "OBSEDIUM " * 6
    check("avisa si da más de una vuelta", any("más de una vuelta" in a for a in tx._info[t.name]["avisos"]))
    p.texto = "OBSEDIUM"

    print("Margen que no cabe")
    p.contorno = 1
    p.margen = 9.0
    check("avisa y no rompe", any("no caben" in a for a in tx._info[t.name]["avisos"]) and len(t.data.polygons) > 0)
    p.margen = 0.5

    print("Grabar")
    p.operacion = 'GRABADO'
    v0 = volumen(d)
    t.select_set(True)
    bpy.context.view_layer.objects.active = t
    res = bpy.ops.siro.texto_aplicar()
    check("grabado en el borde", res == {'FINISHED'} and volumen(d) < v0 - 0.1 and abiertas(d) == 0,
          f"{v0:.1f} → {volumen(d):.1f} mm³")

    print("Pieza escalada y movida")
    d2 = donut("Donut2", loc=(0.0, 60.0, 0.0))
    d2.scale = (2.0, 2.0, 2.0)
    bpy.context.view_layer.update()
    t = nuevo_texto(d2)
    p = t.siro_texto
    p.alto, p.margen = 1.5, 0.5
    ws = [t.matrix_world @ v.co for v in t.data.vertices]
    rs = [math.hypot(w.x, w.y - 60.0) for w in ws]
    check("mide en mm de verdad sobre la pieza escalada",
          min(rs) > 20.0 - 2.0 - TOL and max(rs) < 19.5 + TOL and abs(min(w.z for w in ws) - (4.0 - tx.SOLAPE)) < 1e-3,
          f"r ∈ [{min(rs):.2f}, {max(rs):.2f}]")
    check("letras de alto real", max(abs(s - 1.0) for s in t.matrix_world.to_scale()) < 1e-4)

    print("Alrededor de una gema, sobre un bisel")
    c = cono("Sello", loc=(0.0, 120.0, 0.0))
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    bpy.ops.siro.gema_add()
    g = bpy.context.active_object
    g.siro_gema.engaste = 'BISEL'
    g.location = (0.0, 120.0, 1.5)
    bpy.context.view_layer.update()
    bisel = sirobuilder.operators.gema.hijo(g, 'ENGASTE')
    t = nuevo_texto(c, g, activo=g)
    p = t.siro_texto
    check("gema + pieza → rodea el bisel apoyado en la pieza",
          p.trayectoria == 'BORDE' and p.borde is bisel and p.anillo is c, f"borde={p.borde} pieza={p.anillo}")
    p.alto, p.margen = 1.0, 0.3
    r_bisel = max(math.hypot(*(c.matrix_world.inverted() @ bisel.matrix_world @ v.co).xy) for v in bisel.data.vertices)
    rs = radios(t)
    check("las letras no pisan el bisel", min(rs) > r_bisel + 0.3 - TOL, f"r mín {min(rs):.2f}, bisel {r_bisel:.2f}")

    # Cara del cono: z = 3·(10 − r)/8. La base se hunde SOLAPE por la normal y el
    # tope sale `profundidad`: en vertical, a lo más ~1,1 veces eso (pendiente 20,6°).
    dz = [v.co.z - 3.0 * (10.0 - math.hypot(v.co.x, v.co.y)) / 8.0 for v in t.data.vertices]
    check("sigue la pendiente del bisel", min(dz) > -tx.SOLAPE * 1.1 - 0.05 and max(dz) < p.profundidad * 1.1 + 0.05,
          f"sobre la cara: [{min(dz):.2f}, {max(dz):.2f}]")
    check("sobre el bisel cerrado", abiertas(t) == 0)
    antes = min(radios(t))
    g.siro_gema.largo = 8.0  # la gema crece: el bisel también, y el texto se aleja solo
    bpy.context.view_layer.update()
    check("la gema cambia y el texto la sigue", min(radios(t)) > antes + 0.5, f"{antes:.2f} → {min(radios(t)):.2f}")
    g.location.x += 1.0
    bpy.context.view_layer.update()
    xs = [v.co.x for v in t.data.vertices]
    check("la gema se mueve y el texto la sigue", abs((max(xs) + min(xs)) / 2.0 - 1.0) < 0.2,
          f"centro x {(max(xs) + min(xs)) / 2.0:.2f}")

    print("Canto")
    d3 = donut("Moneda", alto=3.0, loc=(0.0, -60.0, 0.0))
    t = nuevo_texto(d3)
    p = t.siro_texto
    p.lugar = 'CANTO'
    p.alto, p.profundidad = 1.5, 0.3
    p.texto = "OBSEDIUM"
    rs = radios(t)
    zs = [v.co.z for v in t.data.vertices]
    check("en la pared exterior", min(rs) > 10.0 - tx.SOLAPE - 0.05 and max(rs) < 10.0 + 0.3 + 0.05,
          f"r ∈ [{min(rs):.2f}, {max(rs):.2f}]")
    check("a media altura", min(zs) > 1.5 - 0.75 - TOL and max(zs) < 1.5 + 0.75 + TOL, f"z ∈ [{min(zs):.2f}, {max(zs):.2f}]")
    check("canto cerrado", abiertas(t) == 0 and len(t.data.polygons) > 0)
    p.texto = "L"
    # Parado en +Y mirando la pared, la derecha es −X: se lee hacia −X
    lee = lectura(t, Vector((0, 0, 1)), Vector((-1, 0, 0)))
    check("se lee desde afuera", lee < 0, f"palo {lee:+.2f}")
    p.texto = "OBSEDIUM"
    p.contorno = 2
    rs = radios(t)
    check("en la pared del agujero, saliendo hacia el hueco",
          min(rs) > 4.0 - 0.3 - 0.05 and max(rs) < 4.0 + tx.SOLAPE + 0.05, f"r ∈ [{min(rs):.2f}, {max(rs):.2f}]")
    p.desplazamiento = 0.5
    zs = [v.co.z for v in t.data.vertices]
    check("Altura lo sube", abs((max(zs) + min(zs)) / 2.0 - 2.0) < TOL)

    print("Recta sobre una pieza que no es anillo (relieve de Leo, 5-dic-2026)")
    pieza = cono("Meseta", R=10.0, r=7.0, alto=3.0, loc=(5.0, 0.0, 30.0))
    t = nuevo_texto(pieza)
    p = t.siro_texto
    p.donde = 'RECTA'
    p.texto = "OBSEDIUM"
    zs = [v.co.z for v in t.data.vertices]
    check("apoyado en la cara de arriba, no flotando",
          min(zs) > 3.0 - tx.SOLAPE - TOL and max(zs) < 3.0 + p.profundidad + TOL, f"z ∈ [{min(zs):.2f}, {max(zs):.2f}]")
    zw = min((t.matrix_world @ v.co).z for v in t.data.vertices)
    check("en mundo también", abs(zw - (33.0 - tx.SOLAPE)) < TOL, f"{zw:.2f}")
    p.cara = 'ABAJO'
    zs = [v.co.z for v in t.data.vertices]
    check("cara de abajo", min(zs) > -p.profundidad - TOL and max(zs) < tx.SOLAPE + TOL, f"z ∈ [{min(zs):.2f}, {max(zs):.2f}]")
    p.cara = 'ARRIBA'
    p.alto = 3.0  # letras que llegan al bisel: lo siguen
    zs = [v.co.z for v in t.data.vertices]
    check("sigue el bisel cuando las letras lo alcanzan", min(zs) < 3.0 - tx.SOLAPE - 0.05, f"z mín {min(zs):.2f}")
    check("cerrado", abiertas(t) == 0)
    placa = cono("Placa", R=10.0, r=9.9, alto=0.24, loc=(30.0, 0.0, 0.0))
    t = nuevo_texto(placa)
    t.siro_texto.donde = 'RECTA'
    zs = [v.co.z for v in t.data.vertices]
    check("en una placa de 0,24 mm no asoma por debajo", min(zs) >= 0.0 - 1e-4, f"z mín {min(zs):.3f}")

    print("Borde de una pieza con canto de píxeles (relieve desde imagen; texto de Leo, 5-dic-2026)")
    from sirobuilder.operators import repair
    paso = 0.008
    esc = []
    for k in range(6000):
        a = 2 * math.pi * k / 6000
        q = (round(6.0 * math.cos(a) / paso) * paso, round(7.0 * math.sin(a) / paso) * paso)
        if not esc or q != esc[-1]:
            if esc and q[0] != esc[-1][0] and q[1] != esc[-1][1]:
                esc.append((q[0], esc[-1][1]))  # escalón: primero en X, después en Y
            esc.append(q)
    if esc[-1] == esc[0]:
        esc.pop()
    bm = bmesh.new()
    cara = bm.faces.new([bm.verts.new((x, y, 0.0)) for x, y in esc])
    r = bmesh.ops.extrude_face_region(bm, geom=[cara])
    for v in r['geom']:
        if isinstance(v, bmesh.types.BMVert):
            v.co.z = 2.5
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("Pixeles")
    bm.to_mesh(me)
    bm.free()
    pix = bpy.data.objects.new("Pixeles", me)
    bpy.context.collection.objects.link(pix)
    pix.location = (0.0, 40.0, 0.0)
    t = nuevo_texto(pix)
    p = t.siro_texto
    p.donde = 'BORDE'
    p.alto = 1.29
    p.margen = 0.44
    p.texto = "ODONTOLOGIA"
    check(f"canto de {len(esc)} puntos: letras sin cruces", repair._cruces(t) == 0, f"cruces {repair._cruces(t)}")
    check("cerrado", abiertas(t) == 0)

    print("Fundido junto a un borde levantado (relieve de Leo, 5-dic-2026)")
    bm = bmesh.new()
    bmesh.ops.create_circle(bm, cap_ends=True, segments=128, radius=7.0)
    tapa = bm.faces[:]
    r = bmesh.ops.extrude_face_region(bm, geom=tapa)
    for v in r['geom']:
        if isinstance(v, bmesh.types.BMVert):
            v.co.z = 2.5
    arriba = [f for f in bm.faces if f.calc_center_median().z > 2.4 and len(f.verts) > 4]
    bmesh.ops.inset_region(bm, faces=arriba, thickness=0.8)
    r = bmesh.ops.extrude_face_region(bm, geom=arriba)
    bmesh.ops.delete(bm, geom=arriba, context='FACES')
    for v in r['geom']:
        if isinstance(v, bmesh.types.BMVert):
            v.co.z = 1.7  # piso hundido 0,8 mm, con pared vertical en r = 6,2
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("Aro")
    bm.to_mesh(me)
    bm.free()
    aro = bpy.data.objects.new("Aro", me)
    bpy.context.collection.objects.link(aro)
    aro.location = (0.0, -40.0, 0.0)
    t = nuevo_texto(aro)
    p = t.siro_texto
    p.donde = 'BORDE'
    p.alto = 1.29
    p.margen = 0.85  # el borde de las letras queda a 0,05 mm de la pared
    p.texto = "ODONTOLOGIA"
    p.fundido = 0.24
    zmax = max((t.matrix_world @ v.co).z for v in t.data.vertices)
    check("el pie no se sube al borde", zmax <= 1.7 + p.profundidad + 0.01, f"z máx {zmax:.3f}")
    check("cerrado", abiertas(t) == 0)

    print("Fuente del sistema")
    fuentes = tx.buscar_fuentes()
    check("encuentra fuentes instaladas", len(fuentes) > 0, f"{len(fuentes)}")
    if fuentes:
        bpy.context.view_layer.objects.active = t
        ruta = next((f[0] for f in fuentes if "DejaVuSans" in f[0]), fuentes[0][0])
        caras = len(t.data.polygons)
        res = bpy.ops.siro.texto_fuente(fuente=ruta)
        check("la elige y rehace el texto", res == {'FINISHED'} and p.fuente is not None
              and len(t.data.polygons) != caras, os.path.basename(ruta))

    print("Convertir en malla")
    bpy.context.view_layer.objects.active = t
    caras = len(t.data.polygons)
    check("malla sin fusionar", bpy.ops.siro.texto_malla() == {'FINISHED'} and not p.activo
          and t.parent is None and len(t.data.polygons) == caras and t.name in bpy.data.objects)

    print("Lado del contorno elegido a mano")
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    bpy.ops.mesh.primitive_cylinder_add(vertices=128, radius=15, depth=2, location=(0, 80, 1))
    pl = bpy.context.active_object
    bpy.ops.mesh.primitive_cylinder_add(vertices=128, radius=6, depth=4, location=(0, 80, 1))
    hueco = bpy.context.active_object
    m = pl.modifiers.new("b", 'BOOLEAN')
    m.object, m.operation = hueco, 'DIFFERENCE'
    bpy.context.view_layer.objects.active = pl
    bpy.ops.object.modifier_apply(modifier="b")
    bpy.data.objects.remove(hueco)
    t = nuevo_texto(pl)
    p = t.siro_texto
    p.donde, p.texto, p.alto, p.margen = 'BORDE', "OBSEDIUM", 1.5, 0.5
    for c, lado, lo, hi in ((1, 'AUTO', 0, 15), (1, 'FUERA', 15, 99), (2, 'AUTO', 6, 15), (2, 'DENTRO', 0, 6)):
        p.contorno, p.lado_borde = c, lado
        rs = [math.hypot(w.x, w.y - 80.0) for w in (t.matrix_world @ v.co for v in t.data.vertices)]
        check(f"contorno {c} {lado}", lo < min(rs) and max(rs) < hi, f"{min(rs):.2f}..{max(rs):.2f}")

    print("Sin pieza")
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    bpy.context.view_layer.objects.active = None
    bpy.ops.siro.texto_add()
    t = bpy.context.active_object
    t.siro_texto.trayectoria = 'BORDE'
    check("pide la pieza sin romper", "Elige la pieza" in tx._info[t.name]["avisos"] and len(t.data.polygons) > 0)
    t.siro_texto.lugar = 'CANTO'
    check("canto sin pieza tampoco rompe", len(t.data.polygons) > 0)


try:
    main()
except Exception:
    traceback.print_exc()
    FALLOS.append("excepción")

print("\nRESULTADO:", "TODO OK" if not FALLOS else f"{len(FALLOS)} FALLAS: {FALLOS}")
sys.exit(1 if FALLOS else 0)
