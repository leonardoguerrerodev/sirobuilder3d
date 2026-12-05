import bmesh
import bpy

from . import vivo, weight
from .boolean_ops import _apply_pending_modifiers, _make_single_user

# Cuánto puede encoger la pieza antes de que valga avisar. No es un tope sobre el
# conteo de caras —la cantidad de polígonos nunca fue la variable—: es la
# deformación real. Medido al ratio 0.5, la pérdida depende de la densidad y no
# del tamaño: 63 % con 12 triángulos, 16 % con 48, 3,7 % con 192, 0,7 % con 768 y
# 0,1 % con 3072. Abajo de unos 200 triángulos el Decimate no tiene margen y
# devuelve otra cosa con cara de éxito.
DEFORMACION_AVISO = 0.05


def _tri_count(obj):
    """Decimate Collapse trabaja en triángulos: contar caras engaña (150 quads
    = 300 tris; al ratio 0.5 quedan 150 tris y parece que no redujo nada)"""
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


def _volumen(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    vol = bm.calc_volume(signed=True)
    bm.free()
    return vol


class SIRO_OT_simplify(bpy.types.Operator):
    """Reduce la cantidad de polígonos preservando la forma (Decimate Collapse)"""
    bl_idname = "siro.simplify"
    bl_label = "Simplificar"
    bl_options = {'REGISTER', 'UNDO'}

    ratio: bpy.props.FloatProperty(
        name="Proporción",
        description="0.5 = deja la mitad de los polígonos",
        default=0.5,
        min=0.01,
        max=1.0,
        subtype='FACTOR',
    )

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH'

    def execute(self, context):
        obj = context.active_object
        _make_single_user(obj)
        _apply_pending_modifiers(context, obj)
        before = _tri_count(obj)
        vol_antes = _volumen(obj)
        mod = obj.modifiers.new("SiroDecimate", 'DECIMATE')
        mod.ratio = self.ratio
        # Collapse no colapsa nada en mallas con ngons — justo lo que dejan los
        # booleans, que es cuando más falta hace simplificar. Solo se triangula
        # si hace falta: en malla de quads destruiría topología limpia a cambio de nada
        mod.use_collapse_triangulate = any(len(p.vertices) > 4 for p in obj.data.polygons)
        bpy.ops.object.modifier_apply(modifier=mod.name)
        after = _tri_count(obj)
        if after >= before:
            self.report({'WARNING'}, f"No se pudo reducir ({before} triángulos) — prueba Reparar malla primero")
            return {'FINISHED'}

        vivo.congelar(obj)  # redujo de verdad: la malla ya no es paramétrica

        # bajar el conteo no es haber salido bien: en mallas de pocas caras el
        # Decimate reduce igual y se lleva la forma puesta, y el mensaje viejo
        # ("Triángulos: 12 → 6") lo daba por éxito
        vol_despues = _volumen(obj)
        deformacion = abs(vol_despues - vol_antes) / abs(vol_antes) if vol_antes else 0.0
        # cuánto cambió el peso, en el metal del panel Peso: lo que importa al cotizar
        nombre, densidad = weight.metal(context.scene)
        dg = (abs(vol_despues) - abs(vol_antes)) * abs(obj.matrix_world.determinant()) * densidad
        if deformacion > DEFORMACION_AVISO:
            self.report(
                {'WARNING'},
                f"Triángulos: {before} → {after}, pero la pieza cambió {deformacion * 100:.0f}% "
                "de volumen: quedaba poca malla para reducir. Deshaz (Ctrl+Z) y prueba una "
                "proporción más alta",
            )
        else:
            self.report({'INFO'}, f"Triángulos: {before} → {after} · peso {dg * 1000:+.0f} mg en {nombre}")
        return {'FINISHED'}


# --- Detalle con slider -------------------------------------------------------
#
# Un solo número: ×0,5 deja la mitad de las caras, ×4 las cuadruplica. Se ve en
# vivo con modificadores (la sección Peso mide la malla evaluada, así que el
# cambio de peso también se ve en vivo) y no toca la malla hasta Aplicar.
# Más detalle = subdivisión SIMPLE: agrega caras sin mover la superficie (la
# Catmull-Clark redondearía los cantos de la pieza). Entre potencias de 4, un
# Decimate encima recorta hasta el número pedido.

MOD_MAS, MOD_MENOS = "SiroDetalle+", "SiroDetalle−"


def _quitar_detalle(obj):
    for nombre in (MOD_MAS, MOD_MENOS):
        m = obj.modifiers.get(nombre)
        if m is not None:
            obj.modifiers.remove(m)


def _al_cambiar_detalle(obj, context):
    import math

    _quitar_detalle(obj)
    f = obj.siro_detalle
    if abs(f - 1.0) < 1e-4:
        return
    ratio = f
    if f > 1.0:
        niveles = math.ceil(math.log(f, 4) - 1e-9)
        sub = obj.modifiers.new(MOD_MAS, 'SUBSURF')
        sub.subdivision_type = 'SIMPLE'
        sub.levels = sub.render_levels = niveles
        ratio = f / 4 ** niveles
    if ratio < 0.999:
        dec = obj.modifiers.new(MOD_MENOS, 'DECIMATE')
        dec.ratio = ratio
        dec.use_collapse_triangulate = any(len(p.vertices) > 4 for p in obj.data.polygons)


def detalle_pendiente(obj):
    return obj is not None and any(obj.modifiers.get(n) for n in (MOD_MAS, MOD_MENOS))


class SIRO_OT_detalle_aplicar(bpy.types.Operator):
    """Deja la malla con el detalle elegido"""
    bl_idname = "siro.detalle_aplicar"
    bl_label = "Aplicar detalle"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return detalle_pendiente(context.active_object)

    def execute(self, context):
        obj = context.active_object
        _make_single_user(obj)
        antes, vol_antes = _tri_count(obj), _volumen(obj)
        for nombre in (MOD_MAS, MOD_MENOS):
            if obj.modifiers.get(nombre) is not None:
                bpy.ops.object.modifier_apply(modifier=nombre)
        # Volver a ×1 dispara el update, que solo quita modificadores: ya no hay.
        # (Por clave no se puede: en Blender 5 las props del objeto no son ID-props.)
        obj.siro_detalle = 1.0
        vivo.congelar(obj)
        nombre, densidad = weight.metal(context.scene)
        dg = (abs(_volumen(obj)) - abs(vol_antes)) * abs(obj.matrix_world.determinant()) * densidad
        self.report({'INFO'}, f"Triángulos: {antes} → {_tri_count(obj)} · peso {dg * 1000:+.0f} mg en {nombre}")
        return {'FINISHED'}


class SIRO_OT_detalle_cancelar(bpy.types.Operator):
    """Vuelve al detalle que tenía la malla"""
    bl_idname = "siro.detalle_cancelar"
    bl_label = "Cancelar detalle"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return detalle_pendiente(context.active_object)

    def execute(self, context):
        obj = context.active_object
        obj.siro_detalle = 1.0  # el update quita los modificadores
        return {'FINISHED'}
