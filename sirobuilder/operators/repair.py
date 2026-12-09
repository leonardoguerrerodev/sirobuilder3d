import math

import bmesh
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

from . import vivo
from .boolean_ops import _hornear_escala, _make_single_user


def _nonmanifold_edges(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    count = sum(1 for e in bm.edges if not e.is_manifold)
    bm.free()
    return count


def _pinched_edges(obj):
    """Aristas compartidas por MÁS de dos caras: la superficie se toca consigo
    misma. Es un defecto distinto del agujero y no se arregla soldando — el
    cráneo de Leo tenía exactamente una, y el consejo de subir la distancia de
    soldado no servía para nada."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    count = sum(1 for e in bm.edges if len(e.link_faces) > 2)
    bm.free()
    return count


def _mesh_stats(obj):
    """(agujeros, aristas no-manifold). Un agujero = un contorno cerrado de
    aristas de borde, que es lo que un usuario cuenta como "hueco" en la pieza"""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    no_manifold = sum(1 for e in bm.edges if not e.is_manifold)

    pendientes = {e for e in bm.edges if e.is_boundary}
    agujeros = 0
    while pendientes:
        agujeros += 1
        frente = [pendientes.pop()]
        while frente:  # camina el contorno por vértices compartidos
            arista = frente.pop()
            for vert in arista.verts:
                for vecina in vert.link_edges:
                    if vecina in pendientes:
                        pendientes.remove(vecina)
                        frente.append(vecina)
    bm.free()
    return agujeros, no_manifold


def _cruces(obj):
    """Pares de triángulos que se atraviesan sin compartir vértice: la malla se
    mete dentro de sí misma (dos piezas juntadas con Ctrl+J, un texto encimado).
    Por arista se ve cerrada, pero el slicer y el volumen la cuentan dos veces.
    El filtro de vecinos va en numpy: el árbol devuelve ~12 pares por triángulo
    (los que se tocan por una arista también cuentan como solapados)."""
    me = obj.data
    me.calc_loop_triangles()
    n_v, n_t = len(me.vertices), len(me.loop_triangles)
    if not n_t:
        return 0
    co = np.empty(n_v * 3, np.float32)
    me.vertices.foreach_get("co", co)
    tri = np.empty(n_t * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", tri)
    tri = tri.reshape(-1, 3)
    arbol = BVHTree.FromPolygons(co.reshape(-1, 3).tolist(), tri.tolist(), all_triangles=True)
    pares = np.array(arbol.overlap(arbol), np.int64).reshape(-1, 2)
    pares = pares[pares[:, 0] < pares[:, 1]]
    if not len(pares):
        return 0
    A, B = tri[pares[:, 0]], tri[pares[:, 1]]
    comparten = (A[:, :, None] == B[:, None, :]).any(axis=(1, 2))
    return int((~comparten).sum())


def _aplicar(context, obj, mod):
    context.view_layer.objects.active = obj
    try:
        bpy.ops.object.modifier_apply(modifier=mod.name)
        return True
    except RuntimeError:
        obj.modifiers.remove(mod)
        return False


def _resolver_cruces(context, obj):
    """Boolean exacto de la malla consigo misma: une lo encimado en un solo
    cascarón. No tapa agujeros (medido: los empeora), por eso va después."""
    mod = obj.modifiers.new("SiroRepara", 'BOOLEAN')
    mod.operation = 'UNION'
    mod.solver = 'EXACT'
    mod.operand_type = 'COLLECTION'
    mod.use_self = True
    mod.use_hole_tolerant = True
    return _aplicar(context, obj, mod)


def _por_voxeles(context, obj, voxel):
    """Rehace la superficie desde un volumen: siempre sale cerrada y sin cruces,
    a cambio de redondear lo más fino que el vóxel"""
    mod = obj.modifiers.new("SiroRepara", 'REMESH')
    mod.mode = 'VOXEL'
    mod.voxel_size = voxel
    mod.adaptivity = 0.0
    mod.use_remove_disconnected = False
    return _aplicar(context, obj, mod)


def _estado(obj):
    """(abiertas, no_contiguas, volumen firmado, hay_ngons). No contigua = arista
    con dos caras que la recorren en el mismo sentido: una cara al revés de su
    vecina. Por aristas la malla se ve cerrada, pero el volumen sale mal."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    abiertas = sum(1 for e in bm.edges if not e.is_manifold)
    no_contiguas = sum(1 for e in bm.edges if e.is_manifold and not e.is_contiguous)
    vol = bm.calc_volume(signed=True)
    ngons = any(len(f.verts) > 4 for f in bm.faces)
    bm.free()
    return abiertas, no_contiguas, vol, ngons


def _con_bmesh(obj, hacer):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    hacer(bm)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def _triangular_ngons(bm):
    """Un ngon cóncavo o alabeado se triangula mal al exportar: sus triángulos se
    cruzan sin que la malla haya cambiado. Medido en los relieves de Leo
    (5-dic-2026): de 203 cruces a 23, de 10 a 0, de 144 a 7, sin mover un vértice.

    Dos ngons que comparten dos vértices no vecinos pueden elegir la misma
    diagonal: esa arista queda con cuatro caras y la malla se abre (34 aristas en
    Relieve.001). Por eso se prueba primero en una copia y esos ngons se dejan
    como están."""
    bm.faces.index_update()
    ngons = [f.index for f in bm.faces if len(f.verts) > 4]
    if not ngons:
        return

    def clave(e):
        return frozenset((e.verts[0].index, e.verts[1].index))
    prueba = bm.copy()
    prueba.verts.index_update()
    prueba.faces.ensure_lookup_table()
    capa = prueba.faces.layers.int.new("siro_orig")
    for f in prueba.faces:
        f[capa] = f.index
    sanas_antes = {clave(e) for e in prueba.edges if e.is_manifold}
    todas_antes = {clave(e) for e in prueba.edges}
    metodo = dict(quad_method='BEAUTY', ngon_method='BEAUTY')
    bmesh.ops.triangulate(prueba, faces=[prueba.faces[i] for i in ngons], **metodo)
    malos = {f[capa] for e in prueba.edges if not e.is_manifold
             and (clave(e) in sanas_antes or clave(e) not in todas_antes) for f in e.link_faces}
    prueba.free()
    bm.faces.ensure_lookup_table()
    bmesh.ops.triangulate(bm, faces=[bm.faces[i] for i in ngons if i not in malos], **metodo)


def _orientar(bm):
    # cada isla con sus caras hacia afuera (una pieza al revés, o caras sueltas invertidas)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def _islas(bm):
    """Vértices de cada parte conectada"""
    pendientes, islas = set(bm.verts), []
    while pendientes:
        frente = [pendientes.pop()]
        isla = list(frente)
        while frente:
            v = frente.pop()
            for e in v.link_edges:
                w = e.other_vert(v)
                if w in pendientes:
                    pendientes.remove(w)
                    frente.append(w)
                    isla.append(w)
        islas.append(isla)
    return islas


def _separar_pellizcos(bm):
    """Dos piezas que se tocan por una arista o un vértice: se separan ahí y cada
    una vuelve a soldar sus propias costuras. Antes se borraban los vértices del
    pellizco y se tapaba el hueco: con dos cubos que comparten una arista se perdía
    un cubo entero (de 128 a 64 mm³, banco del 5-dic-2026)."""
    malos = [v for v in bm.verts if not v.is_manifold and not v.is_boundary and v.link_faces]
    if not malos:
        return
    bmesh.ops.split_edges(bm, edges=list({e for v in malos for e in v.link_edges}), use_verts=True)
    for isla in _islas(bm):
        bmesh.ops.remove_doubles(bm, verts=isla, dist=1e-6)


def _hay_pellizcos(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    hay = any(not v.is_manifold and not v.is_boundary and v.link_faces for v in bm.verts)
    bm.free()
    return hay


def _coser(bm, dist):
    """Grietas: bordes que casi coinciden (STL mal soldado). Solo vértices de borde"""
    borde = [v for v in bm.verts if v.is_boundary]
    if borde:
        bmesh.ops.remove_doubles(bm, verts=borde, dist=dist)


def _pasada(merge_distance):
    for op in (
        lambda: bpy.ops.mesh.delete_loose(),
        lambda: bpy.ops.mesh.dissolve_degenerate(),
        lambda: bpy.ops.mesh.remove_doubles(threshold=merge_distance),
    ):
        bpy.ops.mesh.select_all(action='SELECT')
        op()
    # caras interiores: residuo típico de booleans, dejan la pieza
    # no-manifold aunque por fuera se vea cerrada
    bpy.ops.mesh.select_all(action='DESELECT')
    bpy.ops.mesh.select_interior_faces()
    bpy.ops.mesh.delete(type='FACE')
    # Pellizcos que _separar_pellizcos no resolvió (aristas con más de dos caras
    # que no separan dos piezas): se borran los VÉRTICES ofensores y fill_holes
    # cierra el hueco chico. select_non_manifold necesita modo vértice y devuelve
    # vértices sueltos, por eso se borra por vértice (cráneo de Leo: 7 caras de
    # 174 138). `use_boundary=False`: el borde de un agujero lo tapa fill_holes.
    bpy.ops.mesh.select_mode(type='VERT')
    bpy.ops.mesh.select_all(action='DESELECT')
    bpy.ops.mesh.select_non_manifold(
        extend=False, use_wire=True, use_boundary=False,
        use_multi_face=True, use_non_contiguous=True, use_verts=True,
    )
    bpy.ops.mesh.delete(type='VERT')
    for op in (
        lambda: bpy.ops.mesh.fill_holes(sides=0),
        lambda: bpy.ops.mesh.normals_make_consistent(inside=False),
    ):
        bpy.ops.mesh.select_all(action='SELECT')
        op()


def _tapar(context, obj, coser, merge_distance):
    """Coser grietas, la pasada de limpieza (una o dos veces) y triangular lo tapado"""
    _con_bmesh(obj, lambda bm: _coser(bm, coser))
    modo_seleccion = tuple(context.scene.tool_settings.mesh_select_mode)
    context.view_layer.objects.active = obj
    for _ in range(2):
        bpy.ops.object.mode_set(mode='EDIT')
        _pasada(merge_distance)
        bpy.ops.object.mode_set(mode='OBJECT')
        # tapar puede destapar caras interiores que la primera pasada no veía
        if not _nonmanifold_edges(obj):
            break
    context.scene.tool_settings.mesh_select_mode = modo_seleccion
    # fill_holes deja ngons del tamaño del agujero: en triángulos se exportan bien
    _con_bmesh(obj, _triangular_ngons)


def _por_octree(context, obj, voxel):
    """Rehecho con cantos: Remesh «Sharp» (octree con dual contouring) pone los
    vértices sobre los cantos vivos en vez de dejarlos en la grilla. El vóxel +
    Shrinkwrap deja el canto en serrucho del tamaño del vóxel: cada vértice de la
    grilla cae a la cara de arriba o a la pared (Relieve.011, 6-dic-2026). La
    celda queda como el vóxel pedido; tope en profundidad 10 (~1 M caras)."""
    mod = obj.modifiers.new("SiroRepara", 'REMESH')
    mod.mode = 'SHARP'
    mod.scale = 0.99
    mod.octree_depth = max(6, min(10, math.ceil(math.log2(max(obj.dimensions) / (voxel * mod.scale)))))
    mod.sharpness = 1.0
    mod.use_remove_disconnected = False
    return _aplicar(context, obj, mod)


def _por_voxeles_fiel(context, obj, voxel):
    """Vóxeles y después cada vértice de vuelta a la superficie que había
    (Shrinkwrap al punto más cercano): cierra como el vóxel y conserva la forma.
    Si la reproyección cruza la malla (paredes muy finas), queda el vóxel solo.
    Devuelve (rehecha, reproyectada)."""
    guia = bpy.data.objects.new("SiroGuia", obj.data.copy())
    guia.matrix_world = obj.matrix_world
    context.scene.collection.objects.link(guia)
    try:
        if not _por_voxeles(context, obj, voxel):
            return False, False
        bloque = obj.data.copy()
        mod = obj.modifiers.new("SiroFiel", 'SHRINKWRAP')
        mod.wrap_method = 'NEAREST_SURFACEPOINT'
        mod.target = guia
        fiel = _aplicar(context, obj, mod)
        if fiel and (_nonmanifold_edges(obj) or _cruces(obj)):
            peor = obj.data
            obj.data = bloque
            bpy.data.meshes.remove(peor)
            return True, False
        bpy.data.meshes.remove(bloque)
        return True, fiel
    finally:
        datos = guia.data
        bpy.data.objects.remove(guia, do_unlink=True)
        bpy.data.meshes.remove(datos)


def _unir_cascarones(context, obj):
    """Reparar B: cada parte suelta (cascarón) a su propio objeto, y todas unidas
    con el solver Manifold. Solo corta donde se cruzan: los cantos y la densidad
    de la malla quedan como estaban, nada se remuestrea.

    Medido (8-dic-2026, Blender 5.2): si UNA parte está abierta, Manifold devuelve
    la base sola y las demás desaparecen sin error. Por eso se exige que todas
    cierren antes, y se comprueba después que no falte nada."""
    # ponytail: un hueco interior (cascarón dentro de otro) se une como pieza; restarlo si aparece
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    n_islas = len(_islas(bm))
    bm.free()
    if n_islas < 2:
        return
    seleccion, activo = list(context.selected_objects), context.view_layer.objects.active
    col = bpy.data.collections.new("SiroCascarones")
    context.scene.collection.children.link(col)
    tmp = bpy.data.objects.new("SiroCascaron", obj.data.copy())
    col.objects.link(tmp)
    partes = []
    try:
        for o in seleccion:
            o.select_set(False)
        tmp.select_set(True)
        context.view_layer.objects.active = tmp
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.separate(type='LOOSE')
        bpy.ops.object.mode_set(mode='OBJECT')
        partes = list(col.objects)
        medidas = []
        for p in partes:
            ab, _nc, vol, _ng = _estado(p)
            if ab or vol <= 0:
                return  # una parte abierta: Manifold perdería piezas
            medidas.append(vol)
        base = partes[medidas.index(max(medidas))]
        col.objects.unlink(base)
        context.scene.collection.objects.link(base)
        mod = base.modifiers.new("SiroRepara", 'BOOLEAN')
        mod.operation = 'UNION'
        mod.solver = 'MANIFOLD'
        mod.operand_type = 'COLLECTION'
        mod.collection = col
        mod.material_mode = 'INDEX'  # las partes traen las mismas ranuras que la pieza
        context.view_layer.objects.active = base
        bpy.ops.object.modifier_apply(modifier=mod.name)
        vol = _estado(base)[2]
        # La caja de la unión es la de todas las partes; si falta una, se nota acá o en el volumen
        def caja(objs):
            co = []
            for o in objs:
                c = np.empty(len(o.data.vertices) * 3, np.float64)
                o.data.vertices.foreach_get("co", c)
                co.append(c.reshape(-1, 3))
            co = np.concatenate(co)
            return list(co.min(axis=0)) + list(co.max(axis=0))
        tol = 1e-4 * max(obj.dimensions)
        if vol < max(medidas) - tol or any(abs(a - b) > tol for a, b in zip(caja([base]), caja(partes))):
            return
        viejo, nombre = obj.data, obj.data.name
        obj.data = base.data
        bpy.data.meshes.remove(viejo)
        obj.data.name = nombre
    except RuntimeError:
        return
    finally:
        if context.object and context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        for p in partes:
            datos = p.data
            bpy.data.objects.remove(p, do_unlink=True)
            if datos is not obj.data and not datos.users:
                bpy.data.meshes.remove(datos)
        bpy.data.collections.remove(col)
        for o in seleccion:
            if o.name in bpy.data.objects:
                o.select_set(True)
        context.view_layer.objects.active = activo


def _reparar(context, obj, coser=0.01, merge_distance=0.0001, completa=True, voxeles=True, voxel=0.0, metodo='A'):
    """Las etapas. Cada una trabaja sobre una copia de la malla y solo se queda
    si mejora lo que vino a arreglar sin empeorar lo demás (la copia es gratis:
    copy-on-write). `completa=False` es la red de seguridad tras cortar o
    fusionar: solo orienta, separa pellizcos y tapa, sin medir cruces (caros en
    mallas de 800 mil caras). Devuelve la lista de etapas que se quedaron."""
    hechas = []

    def medida():
        ab, nc, vol, ng = _estado(obj)
        return ab, nc, vol, ng, (_cruces(obj) if completa else 0)

    def etapa(nombre, hacer, mejor):
        respaldo = obj.data.copy()
        antes = medida()
        hacer()
        despues = medida()
        if not len(obj.data.polygons) or not mejor(antes, despues):
            peor = obj.data
            obj.data = respaldo
            bpy.data.meshes.remove(peor)
            return False
        bpy.data.meshes.remove(respaldo)
        hechas.append(nombre if isinstance(nombre, str) else nombre())
        return True

    ab, nc, vol, ngons, cr = medida()
    # ngons primero: sin mover un vértice, la mayoría de los "cruces" eran de ellos
    if ngons and (cr or not completa):
        etapa("ngons en triángulos", lambda: _con_bmesh(obj, _triangular_ngons),
              lambda a, d: d[0] <= a[0] and d[4] <= a[4])
    ab, nc, vol, ngons, cr = medida()
    if vol <= 0 or nc:
        etapa("orientación arreglada", lambda: _con_bmesh(obj, _orientar),
              lambda a, d: d[0] <= a[0] and (d[1] < a[1] or d[2] > a[2]))
    if _nonmanifold_edges(obj) and _hay_pellizcos(obj):
        etapa("pellizcos separados", lambda: _con_bmesh(obj, _separar_pellizcos),
              lambda a, d: d[0] < a[0])
    if _nonmanifold_edges(obj):
        # Una malla cerrada no pasa por acá: soldar y disolver sobre una malla sana
        # abren huecos (una esfera rellenada salía con 3064 aristas de borde).
        etapa("tapada", lambda: _tapar(context, obj, coser, merge_distance),
              lambda a, d: d[0] <= a[0] and d[2] > 0)
    if not completa:
        return hechas
    menos_cruces = lambda a, d: d[0] <= a[0] and d[4] < a[4] and d[2] > 0
    if metodo == 'B' and _cruces(obj):
        etapa("partes unidas (Manifold)", lambda: _unir_cascarones(context, obj), menos_cruces)
    if _cruces(obj):
        etapa("cruces unidos", lambda: _resolver_cruces(context, obj), menos_cruces)
        if _estado(obj)[2] <= 0:
            etapa("orientación arreglada", lambda: _con_bmesh(obj, _orientar),
                  lambda a, d: d[0] <= a[0] and d[2] > a[2])
    if metodo == 'B':
        return hechas  # B nunca rehace la superficie: lo que no cierre, se avisa
    ab, nc, vol, ngons, cr = medida()
    if (ab or cr or vol <= 0) and voxeles:
        tam = voxel or min(0.2, max(0.02, max(obj.dimensions) / 400.0))
        sana = lambda a, d: d[0] == 0 and d[1] == 0 and d[4] == 0 and d[2] > 0
        if etapa(f"rehecha con cantos (celda de {tam:.3f} mm)", lambda: _por_octree(context, obj, tam), sana):
            return hechas
        resultado = {}

        def rehacer():
            resultado["fiel"] = _por_voxeles_fiel(context, obj, tam)[1]
        etapa(lambda: f"rehecha por vóxeles de {tam:.3f} mm" + (" y devuelta a su forma" if resultado.get("fiel") else ""),
              rehacer, lambda a, d: d[0] == 0 and d[4] == 0 and d[2] > 0)
    return hechas


def sellar(context, obj):
    """Red de seguridad tras cortar, fusionar o aplicar relieve: ngons en
    triángulos y, si quedó abierta, la reparación suave. Devuelve el texto para
    el report del operador ("" si no hizo falta nada visible)."""
    if obj is None or obj.type != 'MESH' or not obj.data.polygons:
        return ""
    _con_bmesh(obj, _triangular_ngons)
    if not _nonmanifold_edges(obj):
        return ""
    _reparar(context, obj, completa=False)
    return " · quedó abierta y se tapó sola" if not _nonmanifold_edges(obj) else " · quedó abierta: pasa Reparar"


class SIRO_OT_repair(bpy.types.Operator):
    """Repara la malla por etapas, sin dejarla nunca peor: orienta las caras, separa pellizcos, cose grietas y tapa agujeros; une lo que se atraviesa; y si aún no cierra, la rehace por vóxeles y la devuelve a su forma"""
    bl_idname = "siro.repair"
    bl_label = "Reparar malla"
    bl_options = {'REGISTER', 'UNDO'}

    coser: bpy.props.FloatProperty(
        name="Coser grietas",
        description="Bordes abiertos más cercanos que esto se cosen (grietas de un STL mal soldado)",
        default=0.01, min=0.0, unit='LENGTH', precision=3,
    )
    merge_distance: bpy.props.FloatProperty(
        name="Distancia de soldado",
        description="Vértices más cercanos que esto se fusionan",
        default=0.0001,
        min=0.0,
        precision=5,
    )
    voxeles: bpy.props.BoolProperty(
        name="Rehacer por vóxeles si no cierra",
        description="Último recurso: siempre cierra; después cada vértice vuelve a la superficie original",
        default=True,
    )
    voxel: bpy.props.FloatProperty(
        name="Vóxel", description="Detalle del rehecho: más chico = más fiel y más pesado. 0 = automático",
        default=0.0, min=0.0, unit='LENGTH', precision=3,
    )
    metodo: bpy.props.EnumProperty(
        name="Método",
        items=[('A', "A", "Si no cierra, rehace la superficie (Remesh Sharp o vóxeles): siempre cierra, pero redondea lo más fino"),
               ('B', "B", "Une las partes con Manifold y nunca rehace la superficie: conserva cantos y resolución; si no cierra, avisa")],
        default='A', options={'SKIP_SAVE'},
    )

    @classmethod
    def description(cls, context, properties):
        """Un tooltip por botón: A y B son el mismo operador"""
        if properties.metodo == 'B':
            return ("Reparar B: cierra la malla y une las partes que se cruzan sin rehacerla: conserva cantos y "
                    "cantidad de caras. Una pieza que se pliega sobre sí misma no la arregla: ahí, Reparar A")
        return ("Reparar A: cierra la malla y, si no basta, la rehace entera: siempre queda sana, pero redondea "
                "lo más fino y suma muchas caras")

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "metodo", expand=True)
        layout.prop(self, "coser")
        layout.prop(self, "merge_distance")
        if self.metodo == 'A':
            layout.prop(self, "voxeles")
            layout.prop(self, "voxel")

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH'

    def execute(self, context):
        obj = context.active_object
        _make_single_user(obj)
        _hornear_escala(obj)
        agujeros_antes, nm_antes = _mesh_stats(obj)
        cruces_antes = _cruces(obj)
        _ab, nc_antes, vol_antes, _ng = _estado(obj)
        if nm_antes == 0 and cruces_antes == 0 and vol_antes > 0 and nc_antes == 0:
            self.report({'INFO'}, f"La malla ya está cerrada y sin cruces ({len(obj.data.polygons)} caras) — imprimible ✓")
            return {'FINISHED'}

        hechas = _reparar(context, obj, self.coser, self.merge_distance, True, self.voxeles, self.voxel, self.metodo)

        agujeros, no_manifold = _mesh_stats(obj)
        cruces = _cruces(obj)
        vol = _estado(obj)[2]
        if hechas:
            vivo.congelar(obj)  # la malla cambió: ya no es paramétrica
        detalle = (f"Agujeros {agujeros_antes} → {agujeros} · aristas abiertas {nm_antes} → {no_manifold} · "
                   f"cruces {cruces_antes} → {cruces} · volumen {vol_antes:.1f} → {vol:.1f} mm³")
        pasos = f"{self.metodo}: " + (", ".join(hechas) if hechas else "sin cambios")
        if no_manifold == 0 and cruces == 0 and vol > 0:
            self.report({'INFO'}, f"{detalle} ({pasos}) — imprimible ✓")
        elif self.metodo == 'B':
            self.report({'WARNING'}, f"{detalle} ({pasos}) — B no la pudo cerrar sin rehacerla: prueba Reparar A")
        elif no_manifold == 0:
            self.report({'WARNING'}, f"{detalle} ({pasos}) — cerrada, pero todavía se atraviesa: "
                                     "activa «Rehacer por vóxeles» en el panel de rehacer (F9)")
        else:
            self.report({'WARNING'}, f"{detalle} ({pasos}) — aún NO imprimible ✗: prueba un vóxel más chico (F9)")
        return {'FINISHED'}
