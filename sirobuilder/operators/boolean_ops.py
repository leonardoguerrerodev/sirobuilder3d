import bmesh
import bpy

from . import vivo


def _apply_bool(context, obj, cortador, operation, solver):
    """Un boolean aplicado de una: lo usan el corte por forma y el relleno"""
    mod = obj.modifiers.new("SiroBool", 'BOOLEAN')
    mod.object = cortador
    mod.operation = operation
    mod.solver = solver
    context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)


def _make_single_user(obj):
    """Copias enlazadas comparten malla y `modifier_apply` se niega a tocarlas."""
    if obj.data.users > 1:
        obj.data = obj.data.copy()


def _hornear_escala(obj):
    """La escala del objeto pasa a la malla (escala 1, nada se mueve en pantalla).

    Las tolerancias del addon —soldar, «sobre el plano», el vóxel de Reparar—
    están en unidades LOCALES. Con la escala sin aplicar dejan de ser mm: la
    tabla Medida de Colocar escala el objeto, y un relieve de 5 mm de alto quedó
    ×188 en Z (Relieve.001 de Leo, 5-dic-2026). Ahí el vóxel de Reparar era más
    grueso que todo el relieve en local y se comía el detalle (0,39 mm de
    desvío), y el triangulado de sus ngons cambiaba con la escala (527 cruces en
    local, 203 en mm). No toca piezas vivas (su escala es la de su receta) ni una
    malla con modificadores (un Displace en coordenadas locales se correría)."""
    from mathutils import Matrix
    # ponytail: objetos con hijos o con delta_scale quedan como están; se agregan si aparecen
    if (obj.type != 'MESH' or vivo.es_vivo(obj) or obj.modifiers or obj.children
            or tuple(obj.delta_scale) != (1.0, 1.0, 1.0) or tuple(obj.scale) == (1.0, 1.0, 1.0)):
        return
    _make_single_user(obj)
    s = obj.scale.copy()
    obj.data.transform(Matrix.Diagonal((s.x, s.y, s.z, 1.0)))
    if s.x * s.y * s.z < 0:
        obj.data.flip_normals()  # una escala negativa invertía las caras sin que se viera
    obj.scale = (1.0, 1.0, 1.0)
    # matrix_world no se recalcula sola hasta el próximo depsgraph: sin esto, el
    # corte ubicaba el plano con la escala vieja y el volumen salía ×188
    bpy.context.view_layer.update()


def _apply_pending_modifiers(context, obj):
    """Hornea el stack en orden antes de operar sobre la malla base.

    Sin esto, un boolean/decimate se aplica al final del stack pero sobre la
    malla base — resultado fuera de orden. El ghost preview se quita en vez de
    hornearse (aplicarlo dejaría el material fantasma pegado a la pieza).
    """
    from . import ghost_preview
    ghost_preview.remove_ghost_preview(obj)
    if not obj.modifiers:
        _hornear_escala(obj)
        return
    _make_single_user(obj)
    view_layer = context.view_layer
    previo = view_layer.objects.active
    view_layer.objects.active = obj
    for name in [m.name for m in obj.modifiers]:
        try:
            bpy.ops.object.modifier_apply(modifier=name)
        except RuntimeError:
            # ponytail: un modificador que no se puede aplicar (inválido, sin
            # objeto asignado) tampoco aporta geometría — se descarta
            obj.modifiers.remove(obj.modifiers[name])
    view_layer.objects.active = previo
    _hornear_escala(obj)


def _volumen_mundo(obj):
    """Volumen real en mm³ (escala del objeto incluida, sin signo)"""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    vol = bm.calc_volume(signed=True)
    bm.free()
    return abs(vol * obj.matrix_world.determinant())


def _mesh_fingerprint(obj):
    """Huella barata de la malla: si no cambia, el boolean no hizo nada.

    Contar vértices no alcanza — restar media pieza de un cubo deja los mismos
    8 vértices en otras posiciones — por eso va la suma de coordenadas.
    """
    me = obj.data
    co = [0.0] * (len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    return len(me.vertices), len(me.polygons), round(sum(co), 5)


def _open_edge_count(obj):
    """Aristas de borde o no-manifold: >0 significa malla abierta (no fusionable limpio)"""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    count = sum(1 for e in bm.edges if not e.is_manifold)
    bm.free()
    return count


class SIRO_OT_boolean(bpy.types.Operator):
    """Fusionar: une las piezas seleccionadas a la activa. Restar: quita las seleccionadas de la activa.
La pieza activa (la última que clickeaste) es la que recibe el resultado"""
    bl_idname = "siro.boolean"
    bl_label = "Combinar mallas"
    bl_options = {'REGISTER', 'UNDO'}

    operation: bpy.props.EnumProperty(
        name="Operación",
        items=(
            ('UNION', "Fusionar", "Une las piezas en un sólido único"),
            ('DIFFERENCE', "Restar", "Resta las piezas seleccionadas de la activa"),
        ),
        default='DIFFERENCE',
    )
    solver: bpy.props.EnumProperty(
        name="Calidad",
        items=(
            ('EXACT', "Exacta", "Robusta, la indicada para piezas finales"),
            ('FLOAT', "Rápida", "Liviana, para mallas muy densas"),
        ),
        default='EXACT',
    )
    delete_operands: bpy.props.BoolProperty(
        name="Borrar piezas usadas",
        default=True,
    )

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (
            obj is not None and obj.type == 'MESH'
            and sum(o.type == 'MESH' for o in context.selected_objects) >= 2
        )

    def execute(self, context):
        target = context.active_object
        tools = [o for o in context.selected_objects if o is not target and o.type == 'MESH']

        _make_single_user(target)
        _apply_pending_modifiers(context, target)
        for tool in tools:
            _make_single_user(tool)
            _apply_pending_modifiers(context, tool)

        # La comprobación va ANTES de tocar nada, igual que en el relleno: con
        # una malla abierta el boolean no tiene "adentro" que respetar y deja la
        # pieza peor de lo que estaba (medido: no-manifold de 0 a 12). Antes se
        # hacía igual y solo se conservaban los operandos, con un mensaje —
        # "piezas conservadas"— que se leía como "no hice nada".
        abiertas = [o.name for o in (target, *tools) if _open_edge_count(o)]
        if abiertas:
            self.report(
                {'ERROR'},
                f"Malla abierta o pellizcada en: {', '.join(abiertas)} — no se hizo "
                "nada para no dañar la pieza. Pasa Reparar malla (o Aplicar relieve) primero.",
            )
            return {'CANCELLED'}
        # Cerrada no basta: una malla que se dobla y se atraviesa a sí misma mide
        # volumen 0 y el boolean la deshace (anillo de Leo, 4-dic: de 1203 mm³
        # reales a 37 mm³ al engastar una gema).
        planas = [o.name for o in (target, *tools) if _volumen_mundo(o) < 1e-3]
        if planas:
            self.report({'ERROR'}, f"Malla que se cruza consigo misma (volumen 0) en: {', '.join(planas)} — "
                                   "no se hizo nada. Pasa Reparar malla primero.")
            return {'CANCELLED'}
        # con las entradas cerradas, MANIFOLD garantiza salida manifold
        solver = 'MANIFOLD' if self.solver == 'EXACT' else self.solver
        borrar = self.delete_operands

        # Un anillo vivo se congela antes: si no, el próximo cambio de perilla lo
        # reconstruye desde cero y el boolean desaparece sin avisar.
        congelado = getattr(target, "siro_ring", None) is not None and target.siro_ring.activo
        # Todo lo que entra al boolean deja de ser paramétrico: el objetivo y las
        # herramientas que sobrevivan (anillos o textos vivos conservados).
        for o in (target, *tools):
            vivo.congelar(o)

        context.view_layer.objects.active = target
        respaldo = target.data.copy()
        hechas, sin_efecto, a_borrar = [], [], []
        sello = ""
        for tool in tools:
            vol_antes, vol_tool = _volumen_mundo(target), _volumen_mundo(tool)
            antes = _mesh_fingerprint(target)
            mod = target.modifiers.new("SiroBool", 'BOOLEAN')
            mod.object = tool
            mod.operation = self.operation
            mod.solver = solver
            try:
                bpy.ops.object.modifier_apply(modifier=mod.name)
            except RuntimeError:
                target.modifiers.remove(mod)
                sin_efecto.append(tool.name)
                continue
            if _mesh_fingerprint(target) == antes:
                # el boolean no cambió nada: la pieza NO se borra, si no
                # desaparecería sin haber aportado al resultado
                sin_efecto.append(tool.name)
                continue
            # El volumen no miente: restar no puede sacar más de lo que mide la
            # herramienta, fusionar no puede achicar, y nada puede dejar 0.
            vol = _volumen_mundo(target)
            tope = {'DIFFERENCE': vol_antes - vol_tool, 'UNION': vol_antes}.get(self.operation, 0.0)
            if vol < 1e-3 or vol < tope - 0.01 * vol_antes - 0.01:
                roto = target.data
                target.data = respaldo
                bpy.data.meshes.remove(roto)
                self.report({'ERROR'}, f"{target.name} quedaba destruida ({vol_antes:.0f} → {vol:.0f} mm³): "
                                       "se deshizo. Pasa Reparar malla y vuelve a intentarlo.")
                return {'CANCELLED'}
            hechas.append(tool.name)
            from .repair import sellar
            sello = sellar(context, target) or sello
            if borrar:
                a_borrar.append(tool)
        if respaldo.users == 0:
            bpy.data.meshes.remove(respaldo)
        for tool in a_borrar:
            data = tool.data
            bpy.data.objects.remove(tool, do_unlink=True)
            if not data.users:
                bpy.data.meshes.remove(data)

        # si el grupo se quedó sin las otras piezas, la clave sobra: si no, el
        # resultado sigue "agrupado" con piezas que ya no existen
        from .group import GROUP_KEY
        gid = target.get(GROUP_KEY)
        if gid is not None and not any(
            o is not target and o.get(GROUP_KEY) == gid for o in bpy.data.objects
        ):
            del target[GROUP_KEY]

        verbo = "fusionadas con" if self.operation == 'UNION' else "restadas de"
        msg = f"{len(hechas)} piezas {verbo} {target.name}"
        nivel = 'INFO'
        if congelado:
            msg += " · el anillo quedó aplicado a malla (ya no se ajusta por talla)"
        if sin_efecto:
            nivel = 'WARNING'
            msg += f" · sin efecto (conservadas): {', '.join(sin_efecto)}"
        msg += sello
        self.report({nivel}, msg)
        return {'FINISHED'}
