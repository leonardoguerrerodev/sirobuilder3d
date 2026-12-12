"""Menú circular (pie) de SiroBuilder: 8 acciones que Leo elige, con su atajo.

Qué va en cada uno de los 8 lugares se elige en Preferencias → Complementos →
SiroBuilder, igual que el atajo (default Q en el modo Objeto). El atajo es un
keymap item de Blender: se cambia con el editor de atajos de siempre, dibujado
ahí mismo, y Blender lo guarda solo.
"""

import bpy
import rna_keymap_ui

from . import panels

RAIZ = __package__.rsplit(".", 1)[0]  # el paquete del addon, sin `.ui`

# (id, texto, icono, operador, props). Una acción nueva es una fila más.
ACCIONES = (
    ('FUSIONAR', "Fusionar", 'SELECT_EXTEND', "siro.boolean", {"operation": 'UNION'}),
    ('RESTAR', "Restar", 'SELECT_SUBTRACT', "siro.boolean", {"operation": 'DIFFERENCE'}),
    ('PLANO_CORTE', "Plano de corte", 'MESH_PLANE', "siro.add_cut_plane", {}),
    ('CORTAR', "Cortar", 'UV_EDGESEL', "siro.cut", {}),
    ('LAZO', "Cortar con lazo", 'GREASEPENCIL', "siro.shape_cut", {"shape": 'LASSO'}),
    ('LINEA', "Cortar con línea", 'DRIVER_DISTANCE', "siro.shape_cut", {"shape": 'LINE'}),
    ('PLANO_RELLENO', "Plano de relleno", 'MESH_PLANE', "siro.extrude_plane", {}),
    ('RELLENAR', "Rellenar hacia abajo", 'TRIA_DOWN_BAR', "siro.extrude_down", {}),
    ('ESPEJO_X', "Espejo X", 'MOD_MIRROR', "siro.mirror", {"axis": 'X'}),
    ('ESPEJO_Y', "Espejo Y", 'MOD_MIRROR', "siro.mirror", {"axis": 'Y'}),
    ('ESPEJO_Z', "Espejo Z", 'MOD_MIRROR', "siro.mirror", {"axis": 'Z'}),
    ('BASE', "Alinear a la base", 'TRIA_DOWN_BAR', "siro.align_base", {}),
    ('AGRUPAR', "Agrupar", 'GROUP', "siro.group", {}),
    ('DESAGRUPAR', "Desagrupar", 'LIBRARY_DATA_BROKEN', "siro.ungroup", {}),
    ('AHUSAR', "Ahusar (embudo)", 'MESH_CONE', "siro.forma", {"modo": 'AHUSAR'}),
    ('REPARAR', "Reparar malla A", 'MODIFIER_ON', "siro.repair", {}),
    ('SIMPLIFICAR', "Simplificar", 'MOD_DECIM', "siro.simplify", {}),
    ('ANILLO', "Nuevo anillo", 'MESH_TORUS', "siro.ring_add", {}),
    ('TEXTO', "Nuevo texto", 'FONT_DATA', "siro.texto_add", {}),
    ('GEMA', "Nueva gema", 'MESH_ICOSPHERE', "siro.gema_add", {}),
    ('ENGASTAR', "Engastar en la pieza", 'MESH_ICOSPHERE', "siro.gema_engastar", {}),
    ('ACOPLE', "Modo Acople", 'SNAP_ON', "siro.snap_dock", {}),
    ('REALISTA', "Vista realista", 'MATERIAL', "siro.vista_realista", {}),
    ('FLECHAS', "Flechas de la pieza", 'ORIENTATION_LOCAL', "siro.flechas_locales", {}),
    ('MARCAR', "Marcar selección", 'RESTRICT_SELECT_OFF', "siro.select_mark", {}),
    ('MEDIDAS', "Dimensiones en pantalla", 'DRIVER_DISTANCE', "siro.toggle_dims", {}),
    ('DUPLICAR', "Duplicar", 'DUPLICATE', "object.duplicate_move", {}),
    ('BORRAR', "Borrar", 'TRASH', "object.delete", {}),
    ('REPARAR_B', "Reparar malla B", 'MOD_BOOLEAN', "siro.repair", {"metodo": 'B'}),
    ('SEPARAR', "Separar partes sueltas", 'MOD_EXPLODE', "siro.separar", {}),
    ('FUNDIR', "Fundir (pie curvo)", 'SPHERECURVE', "siro.forma", {"modo": 'FUNDIR'}),
    ('SUAVIZAR', "Suavizar contornos", 'MOD_SMOOTH', "siro.forma", {"modo": 'SUAVIZAR'}),
)
_POR_ID = {a[0]: a for a in ACCIONES}
_ITEMS = [('NINGUNO', "Vacío", "Este lugar queda libre", 'BLANK1', 0)] + [
    (i, t, f"{t} ({op})", ic, k + 1) for k, (i, t, ic, op, _p) in enumerate(ACCIONES)]

# Los 8 lugares en el orden en que Blender reparte un pie: O, E, S, N, NO, NE, SO, SE.
LUGARES = (
    ("Izquierda", 'FUSIONAR'),
    ("Derecha", 'RESTAR'),
    ("Abajo", 'BASE'),
    ("Arriba", 'PLANO_CORTE'),
    ("Arriba a la izquierda", 'ESPEJO_X'),
    ("Arriba a la derecha", 'LAZO'),
    ("Abajo a la izquierda", 'AGRUPAR'),
    ("Abajo a la derecha", 'REPARAR'),
)


def _pref():
    addon = bpy.context.preferences.addons.get(RAIZ)
    return addon.preferences if addon is not None else None


def slots():
    """Las 8 acciones elegidas, en el orden del pie (id o 'NINGUNO')"""
    p = _pref()
    return [getattr(p, f"slot_{i}") if p is not None else defecto
            for i, (_lugar, defecto) in enumerate(LUGARES, 1)]


_kmis = []  # [(keymap, keymap_item)]


def _kmi_usuario():
    """El atajo tal como lo ve y edita el usuario (la copia del keyconfig `user`)"""
    kc = bpy.context.window_manager.keyconfigs.user
    km = kc.keymaps.get("Object Mode")
    if km is None:
        return None, None
    for kmi in km.keymap_items:
        if kmi.idname == "wm.call_menu_pie" and kmi.properties.name == SIRO_MT_pie.bl_idname:
            return km, kmi
    return km, None


def _dibujar_prefs(self, context):
    layout = self.layout
    layout.label(text="Menú circular", icon='PROP_CON')
    col = layout.column()
    col.use_property_split = True
    col.use_property_decorate = False
    for i, (lugar, _d) in enumerate(LUGARES, 1):
        col.prop(self, f"slot_{i}", text=lugar)
    km, kmi = _kmi_usuario()
    box = layout.box()
    if kmi is not None:
        box.label(text="Atajo (clic para cambiar la tecla):")
        box.context_pointer_set("keymap", km)
        rna_keymap_ui.draw_kmi([], context.window_manager.keyconfigs.user, km, kmi, box, 0)
    else:
        box.label(text="El atajo aparece al reactivar el addon", icon='INFO')


# Con `type()` y no una clase escrita: las 8 propiedades salen de la tabla, con el
# default de cada lugar en LUGARES. Agregarlas a `__annotations__` después de
# crear la clase no sirve en Python 3.14 (anotaciones diferidas).
SIRO_AddonPrefs = type("SIRO_AddonPrefs", (bpy.types.AddonPreferences,), {
    "bl_idname": RAIZ,
    "draw": _dibujar_prefs,
    "__annotations__": {
        f"slot_{i}": bpy.props.EnumProperty(name=lugar, items=_ITEMS, default=defecto)
        for i, (lugar, defecto) in enumerate(LUGARES, 1)
    },
})


class SIRO_MT_pie(bpy.types.Menu):
    bl_idname = "SIRO_MT_pie"
    bl_label = "SiroBuilder"

    def draw(self, context):
        pie = self.layout.menu_pie()
        for ident in slots():
            accion = _POR_ID.get(ident)
            if accion is None:
                pie.separator()
                continue
            _i, texto, icono, operador, props = accion
            op = panels._boton(pie, operador, text=texto, icon=icono)
            for prop, valor in props.items():
                panels.poner(op, prop, valor)


def register_keymap():
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc is None:  # modo background, sin keymaps
        return
    km = kc.keymaps.new(name="Object Mode", space_type='EMPTY')
    kmi = km.keymap_items.new("wm.call_menu_pie", 'Q', 'PRESS')
    kmi.properties.name = SIRO_MT_pie.bl_idname
    _kmis.append((km, kmi))


def unregister_keymap():
    for km, kmi in _kmis:
        km.keymap_items.remove(kmi)
    _kmis.clear()
