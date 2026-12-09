import bpy

from .operators import (
    forma,
    align_base,
    boolean_ops,
    cut,
    depthmap_relief,
    extrude_down,
    gema,
    group,
    mirror,
    regla,
    repair,
    ring,
    select_mark,
    texto,
    shape_cut,
    simplify,
    snap_dock,
    vivo,
    weight,
)
from .ui import iconos, overlay, panels, pie

_classes = (
    # El PropertyGroup va primero: `panels._register_props()` le cuelga un
    # PointerProperty y necesita la clase ya registrada.
    ring.SIRO_PG_ring,
    texto.SIRO_PG_texto,
    gema.SIRO_PG_garra,
    gema.SIRO_PG_gema,
    gema.SIRO_OT_gema_add,
    gema.SIRO_OT_gema_engastar,
    gema.SIRO_OT_gema_svg,
    cut.SIRO_OT_add_cut_plane,
    cut.SIRO_OT_cut,
    cut.SIRO_OT_cancel_cut,
    shape_cut.SIRO_OT_shape_cut,
    extrude_down.SIRO_OT_extrude_plane,
    extrude_down.SIRO_OT_extrude_down,
    select_mark.SIRO_OT_select_mark,
    group.SIRO_OT_group,
    group.SIRO_OT_ungroup,
    group.SIRO_OT_separar,
    boolean_ops.SIRO_OT_boolean,
    ring.SIRO_OT_ring_add,
    ring.SIRO_OT_ring_apply,
    vivo.SIRO_OT_unlock_scale,
    texto.SIRO_OT_texto_add,
    texto.SIRO_OT_texto_aplicar,
    texto.SIRO_OT_texto_releer,
    texto.SIRO_OT_texto_fuente,
    texto.SIRO_OT_texto_malla,
    regla.SIRO_OT_regla_add,
    repair.SIRO_OT_repair,
    simplify.SIRO_OT_simplify,
    mirror.SIRO_OT_mirror,
    snap_dock.SIRO_OT_snap_dock,
    align_base.SIRO_OT_align_base,
    depthmap_relief.SIRO_OT_depthmap_relief,
    depthmap_relief.SIRO_OT_prep_depthmap,
    depthmap_relief.SIRO_OT_bake_depthmap,
    depthmap_relief.SIRO_OT_apply_relief,
    overlay.SIRO_OT_toggle_dims,
    panels.SIRO_OT_scene_mm,
    panels.SIRO_OT_flechas_locales,
    panels.SIRO_OT_vista_realista,
    panels.SIRO_OT_primitiva,
    forma.SIRO_OT_forma,
    forma.SIRO_OT_forma_aplicar,
    forma.SIRO_OT_forma_cancelar,
    simplify.SIRO_OT_detalle_aplicar,
    simplify.SIRO_OT_detalle_cancelar,
    pie.SIRO_AddonPrefs,
    pie.SIRO_MT_pie,
    panels.SIRO_MT_relieve,
    # Una sola pestaña. El orden de registro ES el orden en que se dibujan:
    # vista y ayudas → pieza en edición (contextual, con sus subsecciones justo
    # debajo: lo que se está editando, arriba) → crear → colocar → cortar y
    # rellenar → malla → peso. Los padres van antes que sus hijos.
    panels.SIRO_PT_main,
    panels.SIRO_PT_edit,
    panels.SIRO_PT_edit_talla,
    panels.SIRO_PT_edit_cabeza,
    panels.SIRO_PT_edit_punzon,
    panels.SIRO_PT_edit_mapa,
    panels.SIRO_PT_edit_gema,
    panels.SIRO_PT_edit_engaste,
    panels.SIRO_PT_edit_garras,
    panels.SIRO_PT_edit_asiento,
    panels.SIRO_PT_add,
    panels.SIRO_PT_place,
    panels.SIRO_PT_cut,
    panels.SIRO_PT_mesh,
    panels.SIRO_PT_peso,  # al final a propósito: fija abajo
)


def register():
    for cls in _classes:
        try:
            bpy.utils.register_class(cls)
        except ValueError:
            # Ya estaba registrada (versión previa del addon quedó cargada en memoria);
            # la limpiamos y volvemos a registrar la nuestra.
            bpy.utils.unregister_class(cls)
            bpy.utils.register_class(cls)
    panels._register_props()
    iconos.register()
    overlay.add_handler()  # medidas en pantalla encendidas por defecto
    pie.register_keymap()
    group.register_handler()
    texto.register_handler()
    weight.register_handler()


def unregister():
    overlay.remove_handler()
    select_mark.disable()
    pie.unregister_keymap()
    group.unregister_handler()
    texto.unregister_handler()
    weight.unregister_handler()
    iconos.unregister()
    panels._unregister_props()
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
