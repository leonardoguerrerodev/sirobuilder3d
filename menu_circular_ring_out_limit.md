quiero el menu circular con las 8 acciones, pero personalizable. // calcular peso futuro en metal de cualquier mesh seleccionado // agrega un tipo de anillo extra, con rombo o cuadrado. pero que funcione distinto a los otros porque aunque tenga puntas, se sigue consideranco el "cuadrado"! que encierra al rombo y no queda como en la imagen. La idea es que la forma es como si estuviera "empujando" desde dentro y queda la forma, no un cuadrado pegado encima

Estoy armando un entorno con Blender headless para poder probar el anillo nuevo antes de entregártelo; luego implemento las tres cosas.

bash

cd /tmp && uv venv --python 3.13 /tmp/bv -q 2>&1 | tail -2; (timeout 280 uv pip install --python /tmp/bv/bin/python bpy 2>&1 | tail -6)

Output

 + idna==3.20
 + numpy==2.5.5
 + requests==2.34.2
 + typing-extensions==4.16.0
 + urllib3==2.8.0
 + zstandard==0.25.0


bash

cd /tmp && /tmp/bv/bin/python -c "import bpy; print(bpy.app.version_string)" 2>&1 | tail -3

Output

5.3.0

Checking the Blender Python version's panel handling.

bash

cd /tmp/sb && sed -n 1,115p ui/panels.py

Output

"""Toolbar de SiroBuilder: una sola pestaña, secciones al ras.

Antes había dos pestañas (`SiroBuilder` y `SiroLab`) y las secciones colgaban de
un panel contenedor que repetía el nombre de la pestaña. Las dos cosas se
fueron: en un N-panel angosto, cada nivel de anidamiento cuesta ancho, y una
pestaña de laboratorio solo tiene sentido mientras la herramienta está en prueba.
"""

import bpy

from ..operators import camera_nav, cut, depthmap_relief, extrude_down, ring, select_mark, shape_cut, texto
from . import iconos, overlay


class SIRO_OT_scene_mm(bpy.types.Operator):
    """Configura la escena en milímetros (unidades y paneles numéricos en mm)"""
    bl_idname = "siro.scene_mm"
    bl_label = "Escena en mm"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        units = context.scene.unit_settings
        units.system = 'METRIC'
        units.scale_length = 0.001
        units.length_unit = 'MILLIMETERS'
        return {'FINISHED'}


BOTON = 1.5  # alto único para todos los botones de acción
EJES = ('X', 'Y', 'Z')


def escena_en_mm(scene):
    u = scene.unit_settings
    return u.system == 'METRIC' and u.length_unit == 'MILLIMETERS' and abs(u.scale_length - 0.001) < 1e-9


def _aviso(layout, texto, icono='INFO'):
    """Los hints van en caja: leídos como aviso y no como texto suelto"""
    layout.box().label(text=texto, icon=icono)


def _sin_pieza(layout, verbo):
    """Aviso de estado vacío. Sin esto los botones simplemente no responden y el
    panel parece roto — pasó con el corte por forma y costó una sesión."""
    _aviso(layout, f"Selecciona una pieza para {verbo}", 'ERROR')


# Las que Blender rellena desde el CONTEXTO en el `invoke` del operador (el
# cursor 3D, la orientación de la vista), no valores del botón. Su "default" no
# es un valor: es un centinela que significa "todavía no se sabe".
#
# `scale` es el caso que rompía: en los operadores de añadir su default es
# (0,0,0) y quiere decir "sin escala", pero escrito literalmente multiplica la
# geometría por cero y la primitiva nace **colapsada en un punto** — 64 vértices
# y 0 mm de lado, invisible. El gizmo quedaba plantado sobre ese objeto de
# tamaño cero en el origen y parecía que nada se podía mover.
_PROPS_DE_CONTEXTO = frozenset({"location", "rotation", "scale", "align"})


def _boton(layout, idname, **kwargs):
    """`layout.operator` que deja las propiedades en su valor por defecto.

    Blender las recuerda de la última vez que corrió el operador, incluido lo
    que se haya tocado en el panel de rehacer (F9). Verificado en el Blender de
    Leo: bajó el ratio de Simplificar a 1 para probar, y desde ahí el botón
    quedó inservible —"no se pudo reducir"— sin ninguna pista de por qué. Un
    botón grande de una toolbar tiene que hacer siempre lo mismo.

    Lo que NO se toca son las propiedades de contexto (ver `_PROPS_DE_CONTEXTO`):
    ahí el default es un centinela, no un valor.
    """
    op = layout.operator(idname, **kwargs)
    for prop in op.bl_rna.properties:
        if prop.identifier == "rna_type" or prop.is_readonly:
            continue
        if prop.identifier in _PROPS_DE_CONTEXTO:
            continue
        try:
            setattr(op, prop.identifier, prop.default)
        except (TypeError, AttributeError):
            pass  # punteros y colecciones no tienen default asignable
    return op


def _fila_ejes(col, data, prop, etiqueta):
    """Los tres ejes de una propiedad vectorial, cada uno con su letra en color.

    Va fila por fila y no `col.prop(data, prop)` de una porque el icono se
    aplica por widget: el vector completo dibuja sus tres campos con las
    etiquetas que le pone Blender y no hay dónde meter el color.
    """
    for i, eje in enumerate(EJES):
        fila = col.row(align=True)
        fila.label(text=etiqueta if i == 0 else "", icon_value=iconos.icono(eje))
        fila.prop(data, prop, index=i, text="")


class _SiroSection:
    """Secciones al ras: misma pestaña, mismo aspecto, sin anidar unas en otras"""
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "SiroBuilder"
    bl_icon = 'DOT'

    def draw_header(self, context):
        self.layout.label(icon=self.bl_icon)


# El orden de las secciones sigue el flujo de trabajo: acciones → añadir →
# transformar → cortar (plano, forma) → rellenar → arreglar malla → espejo y
# acople → relieve. Blender las ordena por orden de registro (ver __init__.py).


class SIRO_PT_main(_SiroSection, bpy.types.Panel):


bash

cd /tmp/sb && sed -n 115,260p ui/panels.py

Output

class SIRO_PT_main(_SiroSection, bpy.types.Panel):
    """Lo que se usa en cualquier momento, sin importar en qué paso del trabajo estés"""
    bl_label = "Acciones"
    bl_icon = 'SHADERFX'

    def draw(self, context):
        layout = self.layout
        col = layout.column(align=True)
        col.scale_y = BOTON
        # setup de una sola vez: no merece un botón permanente en la zona más
        # valiosa del panel, así que se esconde en cuanto está hecho
        if not escena_en_mm(context.scene):
            col.operator("siro.scene_mm", icon='SNAP_INCREMENT')
        col.operator("siro.toggle_dims", icon='DRIVER_DISTANCE', depress=overlay.handler_active())
        col.operator("siro.cam_mode", icon='VIEW_PAN', depress=camera_nav.nav_active())
        col.operator("siro.select_mark", icon='RESTRICT_SELECT_OFF', depress=select_mark.mark_active())

        row = layout.row(align=True)
        row.scale_y = BOTON
        row.operator("siro.group", icon='GROUP')
        row.operator("siro.ungroup", icon='LIBRARY_DATA_BROKEN')

        col = layout.column()
        col.scale_y = BOTON
        _boton(col, "siro.align_base", icon='TRIA_DOWN_BAR')


# Tamaños en la escala del addon (1 unidad = 1 mm): piezas de ~30 mm, no los
# 2 mm que trae Blender por defecto. Es una tabla y no código suelto para que
# el test headless pueda comprobar las medidas reales que salen de aquí.
PRIMITIVAS = (
    ("mesh.primitive_cube_add", "Cubo", 'MESH_CUBE', {"size": 30.0}),
    ("mesh.primitive_uv_sphere_add", "Esfera", 'MESH_UVSPHERE', {"radius": 15.0}),
    ("mesh.primitive_cylinder_add", "Cilindro", 'MESH_CYLINDER', {"radius": 15.0, "depth": 30.0}),
    ("mesh.primitive_cone_add", "Cono", 'MESH_CONE', {"radius1": 15.0, "depth": 30.0}),
    ("mesh.primitive_torus_add", "Toro", 'MESH_TORUS', {"major_radius": 12.0, "minor_radius": 4.0}),
    ("mesh.primitive_plane_add", "Plano", 'MESH_PLANE', {"size": 30.0}),
)


class SIRO_PT_add(_SiroSection, bpy.types.Panel):
    bl_label = "Añadir"
    bl_icon = 'ADD'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        grid = self.layout.grid_flow(columns=3, align=True)
        grid.scale_y = BOTON
        for idname, texto, icono, props in PRIMITIVAS:
            op = _boton(grid, idname, text=texto, icon=icono)
            for prop, valor in props.items():
                setattr(op, prop, valor)


class SIRO_PT_ring(_SiroSection, bpy.types.Panel):
    """El anillo se genera vivo: mientras no se aplique, cada medida lo reconstruye"""
    bl_label = "Anillo por talla"
    bl_icon = 'MESH_TORUS'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        col = layout.column()
        col.scale_y = BOTON
        _boton(col, "siro.ring_add", icon='MESH_TORUS')

        obj = context.active_object
        p = getattr(obj, "siro_ring", None) if obj is not None else None
        if p is None or not p.activo:
            _aviso(layout, "Selecciona un anillo vivo para ajustarlo")
            return

        col = layout.column()
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(p, "talla")
        if p.talla == 'MEDIDA':
            col.prop(p, "diametro")
            _aviso(col, f"\u2248 talla {ring.talla_cercana(p.diametro)}")
        else:
            _aviso(col, f"\u2300 interior {ring.DIAMETRO[p.talla]} mm")
        col.prop(p, "perfil")
        # La cabeza abombada también lleva la media caña, aunque el perfil sea otro.
        if p.perfil in ('MEDIA_CANA', 'CONFORT') or (p.top != 'NINGUNO' and p.cabeza == 'ABOMBADA'):
            col.prop(p, "abombado")
        if p.perfil == 'CONFORT':
            col.prop(p, "confort")
        if p.perfil == 'BISELADO':
            col.prop(p, "bisel")
        col.prop(p, "ancho")
        col.prop(p, "grosor")
        col.prop(p, "refuerzo")
        col.prop(p, "afinado")

        col.separator()
        col.prop(p, "top")
        if p.top != 'NINGUNO':
            if p.top == 'CIRCULO':
                col.prop(p, "top_largo", text="Diámetro")
            else:
                col.prop(p, "top_largo")
                col.prop(p, "top_ancho")
            col.prop(p, "top_alto")
            col.prop(p, "marco")
            col.prop(p, "pared")
            col.prop(p, "cabeza")
            # Sin efecto en las redondas (sin esquinas) ni en el corazón (cúspides
            # de curva, no vértices de polígono): ver la descripción de la perilla.
            if p.top not in ('OVALO', 'CIRCULO', 'CORAZON'):
                col.prop(p, "redondeo")
            col.prop(p, "giro")
            if p.aviso_huella:
                _aviso(col, "A este giro el sello se parte: la muesca se rellena", 'ERROR')
            col.separator()
            col.prop(p, "masa")
            col.prop(p, "cintura")
        col.separator()
        col.prop(p, "segmentos")
        # El peso es lo que decide si la pieza se puede cotizar, así que se mira
        # mientras se mueven las perillas y no después de exportar.
        # Sin `volumen` (anillo de un .blend anterior a la perilla) la línea no se
        # esconde: en blanco el panel parece roto, y el número vuelve solo al
        # primer cambio de medida.
        _aviso(col, f"{p.volumen:.0f} mm³ · {p.volumen * ring.DENSIDAD_PLATA_950:.2f} g "
                    f"en plata 950" if p.volumen else
                    "Peso: mové cualquier medida para calcularlo")

        col = layout.column()
        col.scale_y = BOTON
        _boton(col, "siro.ring_apply", icon='CHECKMARK')


class SIRO_PT_texto(_SiroSection, bpy.types.Panel):
    """Texto en relieve o grabado: en el plano sobre una curva, o envuelto en la banda"""
    bl_label = "Texto en relieve"
    bl_icon = 'FONT_DATA'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        col = layout.column()
        col.scale_y = BOTON
        _boton(col, "siro.texto_add", icon='FONT_DATA')

        obj = context.active_object
        p = getattr(obj, "siro_texto", None) if obj is not None else None


bash

cd /tmp/sb && sed -n 435,585p ui/panels.py

Output

class SIRO_PT_mesh(_SiroSection, bpy.types.Panel):
    bl_label = "Malla"
    bl_icon = 'MESH_DATA'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        if obj is None or obj.type != 'MESH':
            _sin_pieza(layout, "arreglar")
            return
        row = layout.row(align=True)
        row.scale_y = BOTON
        _boton(row, "siro.boolean", text="Fusionar", icon='SELECT_EXTEND').operation = 'UNION'
        _boton(row, "siro.boolean", text="Restar", icon='SELECT_SUBTRACT').operation = 'DIFFERENCE'
        col = layout.column(align=True)
        col.scale_y = BOTON
        _boton(col, "siro.repair", icon='MODIFIER_ON')
        _boton(col, "siro.simplify", icon='MOD_DECIM')
        _boton(col, "siro.weight", icon='FILE_VOLUME')
        _aviso(layout, "La pieza activa recibe el resultado", 'RESTRICT_SELECT_OFF')


class SIRO_PT_place(_SiroSection, bpy.types.Panel):
    bl_label = "Espejo y Acople"
    bl_icon = 'MOD_MIRROR'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        row = layout.row(align=True)
        row.scale_y = BOTON
        # mismas letras de color que en Transformar: un solo idioma para los ejes
        for eje in EJES:
            _boton(row, "siro.mirror", text=eje, icon_value=iconos.icono(eje)).axis = eje
        from ..operators import snap_dock
        active = snap_dock.dock_active(context.scene.tool_settings)
        col = layout.column()
        col.scale_y = BOTON
        col.operator("siro.snap_dock", icon='SNAP_ON' if active else 'SNAP_OFF', depress=active)


class SIRO_PT_relief(_SiroSection, bpy.types.Panel):
    bl_label = "Relieve desde imagen"
    bl_icon = 'MOD_DISPLACE'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        col = layout.column(align=True)
        col.scale_y = BOTON
        _boton(col, "siro.depthmap_relief", icon='IMPORT')
        _boton(col, "siro.bake_depthmap", icon='MOD_SHRINKWRAP')
        obj = context.active_object
        if obj is None or obj.type != 'MESH':
            _sin_pieza(layout, "aplicar el relieve")
            return
        disp = obj.modifiers.get(depthmap_relief.DISP_MOD)
        if disp is None:
            return

        # Preparar va antes que Suavizado/Profundidad: primero se fabrica el
        # mapa de alturas, después se regula cuánto y con qué suavidad desplaza.
        col = layout.column()
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(scene, "siro_dm_domo")
        col.prop(scene, "siro_dm_contraste")
        col.prop(scene, "siro_dm_tolerancia")
        col.prop(scene, "siro_dm_invertir")
        col = layout.column()
        col.scale_y = BOTON
        _boton(col, "siro.prep_depthmap", icon='IMAGE_ZDEPTH')

        col = layout.column()
        col.use_property_split = True
        col.use_property_decorate = False
        if disp.texture is not None:
            col.prop(disp.texture, "filter_size", text="Suavizado")
        col.prop(disp, "strength", text="Profundidad (mm)")
        col = layout.column()
        col.scale_y = BOTON
        _boton(col, "siro.apply_relief", icon='CHECKMARK')


def _register_props():
    Scene = bpy.types.Scene
    # Los parámetros del anillo viven en el OBJETO, no en la escena: cada anillo
    # lleva los suyos y se pueden tener varios vivos a la vez.
    bpy.types.Object.siro_ring = bpy.props.PointerProperty(type=ring.SIRO_PG_ring)
    bpy.types.Object.siro_texto = bpy.props.PointerProperty(type=texto.SIRO_PG_texto)
    Scene.siro_action = bpy.props.EnumProperty(
        name="Acción",
        items=(
            ('TRIM', "Recortar", "Deja una sola pieza"),
            ('SPLIT', "Partir", "Deja las dos partes como piezas separadas y selladas"),
        ),
        default='TRIM',
    )
    Scene.siro_base_z = bpy.props.FloatProperty(
        name="Fondo",
        description="Altura hasta la que baja la extrusión; 0 es la placa, como en 3D Builder",
        default=0.0,
        unit='LENGTH',
    )
    Scene.siro_resolucion = bpy.props.EnumProperty(
        name="Detalle",
        description="Con cuánto detalle se muestrea la silueta vista desde arriba",
        items=extrude_down.RESOLUCIONES,
        default='256',
    )
    Scene.siro_keep = bpy.props.EnumProperty(
        name="Conservar",
        items=(
            ('OUT', "Exterior", "Se queda con lo de fuera de la forma dibujada"),
            ('IN', "Interior", "Se queda con lo de dentro de la forma dibujada"),
        ),
        default='OUT',
    )
    # "Preparar depthmap": fabricar altura a partir de una imagen a color
    Scene.siro_dm_domo = bpy.props.FloatProperty(
        name="Domo",
        description="Cuánto manda la forma abombada de la silueta y cuánto el detalle de la imagen. 0 = solo detalle, 1 = cabujón liso",
        default=0.5, min=0.0, max=1.0, subtype='FACTOR',
    )
    Scene.siro_dm_contraste = bpy.props.FloatProperty(
        name="Contraste",
        description="Gamma sobre el detalle: por debajo de 1 levanta las zonas bajas, por encima las hunde",
        default=1.0, min=0.2, max=5.0,
    )
    Scene.siro_dm_tolerancia = bpy.props.FloatProperty(
        name="Tolerancia de fondo",
        description="Cuánto se puede parecer un píxel al color de las esquinas para contarlo como fondo. Solo se usa si la imagen no trae alpha",
        default=0.15, min=0.01, max=1.0, subtype='FACTOR',
    )
    Scene.siro_dm_invertir = bpy.props.BoolProperty(
        name="Invertir",
        description="Da vuelta la altura: lo que subía baja. El fondo se queda plano igual",
        default=False,
    )


def _unregister_props():
    for prop in ("siro_action", "siro_base_z", "siro_resolucion", "siro_keep",
                 "siro_dm_domo", "siro_dm_contraste", "siro_dm_tolerancia", "siro_dm_invertir"):
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)
    for prop in ("siro_ring", "siro_texto"):
        if hasattr(bpy.types.Object, prop):
            delattr(bpy.types.Object, prop)

Reviewing the operator signatures for the pie catalog.

bash

cd /tmp/sb && grep -nE "bl_idname|bl_label|bl_options|poll\(|^class |: bpy.props" operators/mirror.py operators/boolean_ops.py operators/shape_cut.py operators/cut.py operators/snap_dock.py operators/align_base.py operators/repair.py operators/simplify.py operators/group.py operators/camera_nav.py operators/select_mark.py operators/extrude_down.py | head -120; sed -n 1,39p operators/camera_nav.py

Output

operators/mirror.py:8:class SIRO_OT_mirror(bpy.types.Operator):
operators/mirror.py:10:    bl_idname = "siro.mirror"
operators/mirror.py:11:    bl_label = "Espejo"
operators/mirror.py:12:    bl_options = {'REGISTER', 'UNDO'}
operators/mirror.py:14:    axis: bpy.props.EnumProperty(
operators/mirror.py:21:    def poll(cls, context):
operators/boolean_ops.py:67:class SIRO_OT_boolean(bpy.types.Operator):
operators/boolean_ops.py:70:    bl_idname = "siro.boolean"
operators/boolean_ops.py:71:    bl_label = "Boolean"
operators/boolean_ops.py:72:    bl_options = {'REGISTER', 'UNDO'}
operators/boolean_ops.py:74:    operation: bpy.props.EnumProperty(
operators/boolean_ops.py:82:    solver: bpy.props.EnumProperty(
operators/boolean_ops.py:90:    delete_operands: bpy.props.BoolProperty(
operators/boolean_ops.py:96:    def poll(cls, context):
operators/shape_cut.py:277:class StrokeState:
operators/shape_cut.py:379:class SIRO_OT_shape_cut(bpy.types.Operator):
operators/shape_cut.py:383:    bl_idname = "siro.shape_cut"
operators/shape_cut.py:384:    bl_label = "Cortar con forma"
operators/shape_cut.py:385:    bl_options = {'REGISTER', 'UNDO'}
operators/shape_cut.py:387:    shape: bpy.props.EnumProperty(
operators/shape_cut.py:392:    action: bpy.props.EnumProperty(
operators/shape_cut.py:400:    keep: bpy.props.EnumProperty(
operators/shape_cut.py:410:    def poll(cls, context):
operators/cut.py:70:class SIRO_OT_add_cut_plane(bpy.types.Operator):
operators/cut.py:72:    bl_idname = "siro.add_cut_plane"
operators/cut.py:73:    bl_label = "Añadir plano de corte"
operators/cut.py:74:    bl_options = {'REGISTER', 'UNDO'}
operators/cut.py:77:    def poll(cls, context):
operators/cut.py:298:class SIRO_OT_cut(bpy.types.Operator):
operators/cut.py:300:    bl_idname = "siro.cut"
operators/cut.py:301:    bl_label = "Cortar"
operators/cut.py:302:    bl_options = {'REGISTER', 'UNDO'}
operators/cut.py:304:    side: bpy.props.EnumProperty(
operators/cut.py:313:    max_hole_sides: bpy.props.IntProperty(
operators/cut.py:319:    keep_cutter: bpy.props.BoolProperty(
operators/cut.py:325:    def poll(cls, context):
operators/cut.py:378:class SIRO_OT_cancel_cut(bpy.types.Operator):
operators/cut.py:380:    bl_idname = "siro.cancel_cut"
operators/cut.py:381:    bl_label = "Cancelar corte"
operators/cut.py:382:    bl_options = {'REGISTER', 'UNDO'}
operators/snap_dock.py:18:class SIRO_OT_snap_dock(bpy.types.Operator):
operators/snap_dock.py:20:    bl_idname = "siro.snap_dock"
operators/snap_dock.py:21:    bl_label = "Modo Acople"
operators/align_base.py:5:class SIRO_OT_align_base(bpy.types.Operator):
operators/align_base.py:7:    bl_idname = "siro.align_base"
operators/align_base.py:8:    bl_label = "Alinear a la base"
operators/align_base.py:9:    bl_options = {'REGISTER', 'UNDO'}
operators/align_base.py:12:    def poll(cls, context):
operators/repair.py:50:class SIRO_OT_repair(bpy.types.Operator):
operators/repair.py:52:    bl_idname = "siro.repair"
operators/repair.py:53:    bl_label = "Reparar malla"
operators/repair.py:54:    bl_options = {'REGISTER', 'UNDO'}
operators/repair.py:56:    merge_distance: bpy.props.FloatProperty(
operators/repair.py:65:    def poll(cls, context):
operators/simplify.py:29:class SIRO_OT_simplify(bpy.types.Operator):
operators/simplify.py:31:    bl_idname = "siro.simplify"
operators/simplify.py:32:    bl_label = "Simplificar"
operators/simplify.py:33:    bl_options = {'REGISTER', 'UNDO'}
operators/simplify.py:35:    ratio: bpy.props.FloatProperty(
operators/simplify.py:45:    def poll(cls, context):
operators/group.py:34:class SIRO_OT_group(bpy.types.Operator):
operators/group.py:36:    bl_idname = "siro.group"
operators/group.py:37:    bl_label = "Agrupar"
operators/group.py:38:    bl_options = {'REGISTER', 'UNDO'}
operators/group.py:41:    def poll(cls, context):
operators/group.py:52:class SIRO_OT_ungroup(bpy.types.Operator):
operators/group.py:54:    bl_idname = "siro.ungroup"
operators/group.py:55:    bl_label = "Desagrupar"
operators/group.py:56:    bl_options = {'REGISTER', 'UNDO'}
operators/group.py:59:    def poll(cls, context):
operators/camera_nav.py:27:class SIRO_OT_cam_mode(bpy.types.Operator):
operators/camera_nav.py:29:    bl_idname = "siro.cam_mode"
operators/camera_nav.py:30:    bl_label = "Modo Cámara"
operators/select_mark.py:53:class SIRO_OT_select_mark(bpy.types.Operator):
operators/select_mark.py:55:    bl_idname = "siro.select_mark"
operators/select_mark.py:56:    bl_label = "Marcar selección"
operators/extrude_down.py:170:class SIRO_OT_extrude_plane(bpy.types.Operator):
operators/extrude_down.py:172:    bl_idname = "siro.extrude_plane"
operators/extrude_down.py:173:    bl_label = "Plano de altura"
operators/extrude_down.py:174:    bl_options = {'REGISTER', 'UNDO'}
operators/extrude_down.py:177:    def poll(cls, context):
operators/extrude_down.py:211:class SIRO_OT_extrude_down(bpy.types.Operator):
operators/extrude_down.py:213:    bl_idname = "siro.extrude_down"
operators/extrude_down.py:214:    bl_label = "Extrudir hacia abajo"
operators/extrude_down.py:215:    bl_options = {'REGISTER', 'UNDO'}
operators/extrude_down.py:217:    resolucion: bpy.props.EnumProperty(
operators/extrude_down.py:225:    def poll(cls, context):
import bpy

_kmis = []  # [(keymap, keymap_item)]


def nav_active():
    return bool(_kmis) and _kmis[0][1].active


def register_keymap():
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc is None:  # modo background, sin keymaps
        return
    km = kc.keymaps.new(name="3D View", space_type='VIEW_3D')
    for op, button in (("view3d.rotate", 'LEFTMOUSE'), ("view3d.move", 'RIGHTMOUSE')):
        kmi = km.keymap_items.new(op, button, 'CLICK_DRAG')
        kmi.active = False
        _kmis.append((km, kmi))


def unregister_keymap():
    for km, kmi in _kmis:
        km.keymap_items.remove(kmi)
    _kmis.clear()


class SIRO_OT_cam_mode(bpy.types.Operator):
    """Modo Cámara estilo 3D Builder: arrastrar con botón izquierdo orbita, con el derecho hace pan, la rueda hace zoom. El clic normal sigue seleccionando"""
    bl_idname = "siro.cam_mode"
    bl_label = "Modo Cámara"

    def execute(self, context):
        if not _kmis:
            self.report({'ERROR'}, "Keymap no disponible")
            return {'CANCELLED'}
        state = not nav_active()
        for _, kmi in _kmis:
            kmi.active = state
        return {'FINISHED'}

Ya tengo Blender headless funcionando y leí el código; ahora implemento el menú circular, el peso por metal y el anillo facetado, y los pruebo.

bash

cd /tmp/sb && sed -n 379,420p operators/shape_cut.py; sed -n 352,390p ui/panels.py; sed -n 8,30p operators/mirror.py; sed -n 67,100p operators/boolean_ops.py

Output

class SIRO_OT_shape_cut(bpy.types.Operator):
    """Corta la pieza activa dibujando una forma sobre el viewport.
Arrastra para dibujar (en Polígono, un clic por vértice y Enter para cerrar).
Escape o clic derecho cancela sin tocar la pieza"""
    bl_idname = "siro.shape_cut"
    bl_label = "Cortar con forma"
    bl_options = {'REGISTER', 'UNDO'}

    shape: bpy.props.EnumProperty(
        name="Forma",
        items=[(i, n, d, ic, k) for k, (i, n, d, ic) in enumerate(SHAPES)],
        default='LASSO',
    )
    action: bpy.props.EnumProperty(
        name="Acción",
        items=(
            ('TRIM', "Recortar", "Deja una sola pieza"),
            ('SPLIT', "Partir", "Deja las dos partes como piezas separadas y selladas"),
        ),
        default='TRIM',
    )
    keep: bpy.props.EnumProperty(
        name="Conservar",
        items=(
            ('IN', "Interior", "Lo que quedó dentro de la forma dibujada"),
            ('OUT', "Exterior", "Lo que quedó fuera de la forma dibujada"),
        ),
        default='OUT',
    )

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH' and context.mode == 'OBJECT'

    def invoke(self, context, event):
        if context.area is None or context.area.type != 'VIEW_3D':
            self.report({'ERROR'}, "Pon el cursor sobre el viewport 3D antes de cortar")
            return {'CANCELLED'}
        # La vista se captura ACÁ y resolviendo la región WINDOW a mano. Si se
        # confía en context.region/region_data, un botón del N-panel entrega la
        # región UI, donde region_data es None: es exactamente lo que hacía el
class SIRO_PT_shape_cut(_SiroSection, bpy.types.Panel):
    """Corte por forma dibujada sobre el viewport, estilo Nomad Sculpt"""
    bl_label = "Corte por forma"
    bl_icon = 'GREASEPENCIL'

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        obj = context.active_object
        if obj is None or obj.type != 'MESH':
            _sin_pieza(layout, "cortar")
            return

        # Recortar/Partir es el MODO, y cada forma es la acción que arranca el
        # trazo: elegís la forma y ya estás dibujando, como en Nomad y 3D
        # Builder. Cuando la forma era un simple selector parecía un botón de
        # acción, se clickeaba, y no pasaba nada.
        row = layout.row(align=True)
        row.scale_y = BOTON
        row.prop(scene, "siro_action", expand=True)

        grid = layout.grid_flow(columns=2, align=True)
        grid.scale_y = BOTON
        for ident, nombre, _desc, icono in shape_cut.SHAPES:
            op = grid.operator("siro.shape_cut", text=nombre, icon=icono)
            op.shape = ident
            op.action = scene.siro_action
            op.keep = scene.siro_keep

        col = layout.column()
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(scene, "siro_keep")

        _aviso(layout, "Dibuja sobre el viewport · Esc cancela", 'MOUSE_MOVE')


class SIRO_PT_extrude(_SiroSection, bpy.types.Panel):
class SIRO_OT_mirror(bpy.types.Operator):
    """Refleja la pieza sobre el eje elegido: la voltea en su lugar, sin duplicarla ni moverla"""
    bl_idname = "siro.mirror"
    bl_label = "Espejo"
    bl_options = {'REGISTER', 'UNDO'}

    axis: bpy.props.EnumProperty(
        name="Eje",
        items=(('X', "X", ""), ('Y', "Y", ""), ('Z', "Z", "")),
        default='X',
    )

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH'

    def execute(self, context):
        obj = context.active_object
        _make_single_user(obj)

        # El eje es el de MUNDO, el mismo que muestra el gizmo del viewport y del
        # que los botones toman su color. Antes se reflejaba sobre el eje local:
class SIRO_OT_boolean(bpy.types.Operator):
    """Fusionar: une las piezas seleccionadas a la activa. Restar: quita las seleccionadas de la activa.
La pieza activa (la última que clickeaste) es la que recibe el resultado"""
    bl_idname = "siro.boolean"
    bl_label = "Boolean"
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


Setting up a test harness for the addon.

Checking how the addon imports in background mode.

Designing a faceted top geometry.

Deriving the facet-boundary condition for the head.

Mapping facet boundaries along each radial section.

Sorting the facet breakpoints for the rectangular case.

Generalizing breakpoint handling across section cases.

Writing a generic envelope solver for the head's kinks.

Defining the breakpoints for the narrow and wide head cases.

Checking where the head's facets meet the band surface.

Testing where the head's profile crosses the band edge.

Checking how the band's wall meets the head.

Checking the face edges and corner sampling.

Adding exact sections at the polygon's corner angles.

Checking the facet planes against the head's section formula.

Checking whether the facets clear the band's surface.

Checking whether the head's facets clear the band.

Testing whether the facet planes reach the band.

Deciding where the head's facets end.

Checking whether the facets can be clamped to the band.

Ruling out facets that would flare around the bore.

Exploring facet slopes defined by a base offset.

Checking whether the facet planes stay inside the band.

Testing where the head's facets stop at the band.

Checking whether the facet planes meet the band at oblique edges.

Testing the head's end angle per side.

Checking per-section head presence along each side.

Checking the facet slopes against the band's wall.

Computing facet slopes from the band surface.

Adding square and rhombus base options to the faceted top.

Verifying the vertex sections for the faceted top.

Checking how the head's envelope kinks are located.

Locating where the head's envelope kinks fall.

Deciding how many kinks to keep per section.

Limiting kink slots to the symmetric rhombus and square cases.

Limiting kink slots to symmetric rhombus and square cases.

Handling hidden kinks at the junctions.

Finding where the head's profile meets the band.

Locating where the head's profile meets the band edge.

Defining the band-left and band-right slots for the sampling.

Planning the sampling layout for each section.

Sampling the band slots for the new section function.

Checking facet-to-band sharp edge shading.

Checking facet slopes against the band's surface.

Refactoring the faceted-top builder into a shared mesh assembly.

bash

cd /tmp/sb && grep -n "ring\.\|siro_ring\|\.top\b\|top_" operators/texto.py | head -30; grep -rn "contorno_top\|construir(" --include=*.py . | grep -v "^./operators/ring.py" | head

Output

366:        if anillo is not None and getattr(anillo, "siro_ring", None) and anillo.siro_ring.top != 'NINGUNO':
367:            pr = anillo.siro_ring
368:            base = ring.r_banda(pr, 0.0) + pr.top_alto  # la cara del sello
391:    if bm.calc_volume(signed=True) < 0.0:  # mismo criterio que ring.construir
436:    ring.fijar_escala(obj)  # el alto de letra es en mm, igual que la talla
572:        if activo is not None and getattr(activo, "siro_ring", None) and activo.siro_ring.activo:
./operators/texto.py:345:def construir(p):
./operators/texto.py:424:def _reconstruir(self, context):
./operators/texto.py:432:    bm = construir(self)
./operators/texto.py:463:                _reconstruir(t, bpy.context)
./operators/texto.py:484:            _reconstruir(t, bpy.context)
./operators/texto.py:578:        _reconstruir(p, context)
./operators/weight.py:3:El anillo vivo ya muestra su peso en el panel —lo calcula `construir()` de paso—,


Verificando que el texto use solo la cara de la placa.

Preparando una prueba base importando el paquete.

bash

mkdir -p /tmp/pkg && ln -sfn /tmp/sb /tmp/pkg/sirobuilder && cat > /tmp/base_test.py << 'EOF'
import sys, types, math
sys.path.insert(0, "/tmp/pkg")
import bpy
from sirobuilder.operators import ring

def P(**kw):
    d = dict(talla='14', diametro=17.2, perfil='MEDIA_CANA', abombado=1.0, bisel=0.6, confort=0.25,
             ancho=4.0, grosor=1.8, top='RECTANGULO', top_largo=14.0, top_ancho=9.0, top_alto=1.5,
             pared=0.5, cabeza='PLANA', afinado=0.0, marco=0.6, redondeo=1.5, giro=0.0, masa=0.6,
             cintura=0.35, refuerzo=1.0, segmentos='256', facetas='ROMBO', faceta=2.0)
    d.update(kw)
    return types.SimpleNamespace(**d)

def stats(bm):
    open_e = sum(1 for e in bm.edges if len(e.link_faces) == 1)
    nonman = sum(1 for e in bm.edges if len(e.link_faces) > 2)
    return len(bm.verts), len(bm.faces), open_e, nonman, bm.calc_volume(signed=True)

if __name__ == "__main__":
    import time
    t = time.time()
    bm, partida, vol = ring.construir(P())
    print("rect", stats(bm), round(time.time()-t, 3))
EOF
cd /tmp && /tmp/bv/bin/python /tmp/base_test.py 2>&1 | tail -5

Output

rect (7428, 7440, 0, 0, 1023.2989857451951) 0.03


Implementing the facet-adding code in ring.py.

Adding the new helper functions and tail refactor.

Assembling the facet pieces into the final shape.

Checking the facet plane geometry for the band.

Verifying the envelope's breakpoints in the section planes.

Checking the breakpoint search in the envelope code.

Locating where the facet meets the band's body.

Finding where the junction meets the band's body.

Defining the outer sample points for the ring.

Checking how the facet code builds the mesh.

Aligning the facet angles with the contour vertices.

Aligning facet angles with the envelope's section planes.

Aligning facet angles with the section ring order.

bash

cd /tmp/sb && cp operators/ring.py /tmp/ring_original.py && python3 - << 'PYEOF'
import re
src = open('operators/ring.py', encoding='utf-8').read()

# 1) TOPS: nueva forma
src = src.replace(
"""    ('ESCUDO', "Escudo", "Borde recto y punta al otro lado, para grabar. Girá 90° para que la punta mire al frente"),
    ('NINGUNO',""",
"""    ('ESCUDO', "Escudo", "Borde recto y punta al otro lado, para grabar. Girá 90° para que la punta mire al frente"),
    ('FACETADO', "Facetado", "Facetas planas que nacen del aro, como empujadas desde adentro: rombo o cuadrado. No hay bloque ni placa debajo: la silueta ES la de las facetas"),
    ('NINGUNO',""")

FACETAS_ITEMS = '''
# Qué contorno tiene la cara plana del top `Facetado`. Es la cara de arriba, no la
# silueta del anillo: la silueta sale de las facetas que bajan de ella hasta la banda.
FACETAS = (
    ('ROMBO', "Rombo", "La cara es un rombo: `Largo` y `Ancho del top` son sus diagonales. Con los dos iguales da un cuadrado girado 45°"),
    ('CUADRADO', "Cuadrado", "La cara es un rectángulo de lados rectos: `Largo` × `Ancho del top`. Con los dos iguales da un cuadrado"),
)
'''
src = src.replace("# Qué es la cara de arriba de la CABEZA por fuera", FACETAS_ITEMS.lstrip('\n') + "\n# Qué es la cara de arriba de la CABEZA por fuera", 1)

# 2) contorno_top: rombo
src = src.replace(
"""        elif forma == 'HEXAGONO':""",
"""        elif forma == 'ROMBO':
            # Diagonales `a` (sobre x) y `b` (sobre y): las puntas sobre los ejes.
            pts = [(a, 0.0), (0.0, b), (-a, 0.0), (0.0, -b)]
        elif forma == 'HEXAGONO':""", 1)
open('operators/ring.py', 'w', encoding='utf-8').write(src)
PYEOF
grep -n "FACETADO\|'ROMBO'\|FACETAS" operators/ring.py

Output

75:    ('FACETADO', "Facetado", "Facetas planas que nacen del aro, como empujadas desde adentro: rombo o cuadrado. No hay bloque ni placa debajo: la silueta ES la de las facetas"),
81:FACETAS = (
82:    ('ROMBO', "Rombo", "La cara es un rombo: `Largo` y `Ancho del top` son sus diagonales. Con los dos iguales da un cuadrado girado 45°"),
262:        elif forma == 'ROMBO':


bash

cd /tmp/sb && cat > /tmp/facetado_block.py << 'PYEOF'
# --- Top `Facetado` ----------------------------------------------------------
#
# Los otros tops son una PLACA que corta el cuerpo: su huella manda el ancho de la
# sección y `masa` sostiene el ancho del bbox, así que un rombo sale parado sobre
# un bloque cuadrado —el cuadrado que lo encierra— y no como una forma empujada.
#
# Éste es otro modelo: la cabeza es un POLIEDRO convexo. Su cara de arriba es el
# plano de siempre (`z = z_placa`, con el contorno del rombo o del rectángulo) y de
# cada lado de la cara baja una FACETA plana. El anillo es la unión de la banda con
# ese poliedro, y la silueta es donde las facetas topan con la banda: no hay bloque
# ni placa, solo lo que las facetas encierran.
#
# Cada faceta es el plano  z = z_placa - s·(n·(x,y) - c)  con `n` la normal del lado
# en planta. Su pendiente `s` NO es una perilla de ángulo: con un ángulo fijo la
# faceta de la punta de un sello largo no llega nunca a la banda (la punta está
# 4 mm sobre ella y el plano cae por afuera del aro, tangente). La perilla es el
# AVANCE `faceta`, en mm: cuánto se aleja la faceta de la cara antes de tocar la
# banda, medido en planta desde el medio del lado. La pendiente sale de ahí.
#
# Sigue siendo un barrido sin boolean (se puede reconstruir en vivo). A cada
# ángulo `th` el poliedro se expresa como un radio por altura `y`:
#     r(y) = min( z_placa / cos(th),  (z_placa + s·c - s·ny·y) / (cos(th) + s·nx·sin(th)) )
# o sea la envolvente inferior de unas pocas rectas, cuyos quiebres son las aristas.


def _parametros_banda(p, a):
    """Medidas de la banda pelada en el ángulo `a`: (r, semiancho, abombado, chaflán, confort)."""
    r_b = r_banda(p, a)
    w_b = p.ancho / 2.0 * (1.0 - p.afinado * (1.0 - math.cos(a)) / 2.0)
    grosor = r_b - diametro_interior(p) / 2.0
    cana = min(p.abombado, grosor, w_b * 0.9) if p.perfil in ('MEDIA_CANA', 'CONFORT') else 0.0
    chaflan = min(p.bisel, w_b * 0.35) if p.perfil == 'BISELADO' else 0.0
    confort = min(p.confort, grosor * 0.5) if p.perfil == 'CONFORT' else 0.0
    return r_b, w_b, cana, chaflan, confort


def _lomo_banda(y, r_b, w_b, cana, chaflan, r_int):
    \"\"\"Radio exterior de la banda pelada a la altura `y`: media caña, plano o biselado.\"\"\"
    v = min(1.0, abs(y) / w_b)
    r = r_b - cana * (1.0 - math.sqrt(max(0.0, 1.0 - v * v)))
    if chaflan:
        s = max(0.0, 1.0 - chaflan / w_b)
        if v > s:
            r -= chaflan * (v - s) / max(1e-9, 1.0 - s)
    return max(r, r_int + 0.02)


def _z_cuerpo(p, x, y):
    \"\"\"Altura (z) de la superficie de la banda en el punto (x, y) de la planta.\"\"\"
    r_int = diametro_interior(p) / 2.0
    a, r = 0.0, 0.0
    for _ in range(8):  # el radio depende del ángulo (refuerzo) y el ángulo del radio
        r_b, w_b, cana, chaflan, _c = _parametros_banda(p, a)
        r = _lomo_banda(y, r_b, w_b, cana, chaflan, r_int)
        a = math.asin(max(-0.98, min(0.98, x / r)))
    return r * math.cos(a)


def _poligono_facetas(p):
    \"\"\"Contorno de la cara plana, sin redondeo ni giro: rombo o rectángulo.\"\"\"
    forma = 'ROMBO' if p.facetas == 'ROMBO' else 'RECTANGULO'
    return contorno_top(forma, p.top_largo, p.top_ancho, 0.0, 0.0)


def _facetas(p, contorno, z_placa):
    \"\"\"Un plano por lado del contorno: `(nx, ny, c, s)`. Ver el bloque de arriba.\"\"\"
    planos = []
    n = len(contorno)
    for i in range(n):
        x0, y0 = contorno[i]
        x1, y1 = contorno[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        largo = math.hypot(dx, dy)
        if largo < 1e-9:
            continue
        nx, ny = dy / largo, -dx / largo  # hacia afuera: el contorno va antihorario
        c = nx * x0 + ny * y0
        # Punto de la banda a `faceta` mm del medio del lado, hacia afuera.
        px = (x0 + x1) / 2.0 + nx * p.faceta
        py = (y0 + y1) / 2.0 + ny * p.faceta
        s = (z_placa - _z_cuerpo(p, px, py)) / p.faceta
        planos.append((nx, ny, c, min(8.0, max(0.2, s))))
    return planos


def _planos_seccion(d, z_placa, facetas):
    \"\"\"Rectas `r = A - B·y` de la sección en el ángulo `d`: la cara y cada faceta.\"\"\"
    co, si = math.cos(d), math.sin(d)
    planos = [(z_placa / co, 0.0)]
    for nx, ny, c, s in facetas:
        den = co + s * nx * si
        if den > 1e-9:  # con den <= 0 el plano no acota ese rayo
            planos.append(((z_placa + s * c) / den, s * ny / den))
    return planos


def _quiebres(planos):
    \"\"\"Alturas `y` donde cambia el plano activo de la envolvente inferior.\"\"\"
    cand = sorted({(a1 - a2) / (b1 - b2)
                   for k, (a1, b1) in enumerate(planos) for (a2, b2) in planos[k + 1:]
                   if abs(b1 - b2) > 1e-12})
    if not cand:
        return []
    medios = [cand[0] - 1.0] + [(u + v) / 2.0 for u, v in zip(cand, cand[1:])] + [cand[-1] + 1.0]
    activo = [min(planos, key=lambda q: q[0] - q[1] * y) for y in medios]
    return [cand[k] for k in range(len(cand))
            if abs(activo[k][0] - activo[k + 1][0]) > 1e-9 or abs(activo[k][1] - activo[k + 1][1]) > 1e-9]


def _seccion_facetada(p, d, z_placa, facetas, n_y, permitir):
    \"\"\"Sección en el ángulo `d`: `(puntos (y, r), hay_cabeza)`. Siempre `2*n_y` puntos.

    El contorno exterior es `max(poliedro, banda)`, y sus quiebres caen en puestos
    FIJOS —extremo, unión con la banda, arista de la cara, arista, unión, extremo—
    así el vértice `k` de una sección es el `k` de la vecina. Un puesto cuyo tramo
    mide cero (la cabeza no existe a ese ángulo) queda con los vértices encima y los
    suelda el `remove_doubles` del final, igual que en el resto del generador.
    \"\"\"
    r_int = diametro_interior(p) / 2.0
    a = abs(d)
    r_b, w_b, cana, chaflan, confort = _parametros_banda(p, a)

    def cuerpo(y):
        return _lomo_banda(y, r_b, w_b, cana, chaflan, r_int)

    piso = cuerpo(w_b)  # más allá del borde de la banda, el cuerpo es su borde extendido
    cabeza = None
    j = k = 0.0
    if permitir:
        planos = _planos_seccion(d, z_placa, facetas)

        def cabeza(y):
            return min(A - B * y for A, B in planos)

        def dif(y):
            return cabeza(y) - cuerpo(y)

        quiebres = _quiebres(planos)
        if dif(0.0) <= 1e-7:  # la cabeza ya no asoma de la banda
            cabeza = None
        else:
            # Unión con el cuerpo, lado +y (el contorno es simétrico en y).
            xs = sorted({0.0, w_b} | {q for q in quiebres if 0.0 < q < w_b})
            j = None
            for u, v in zip(xs, xs[1:]):
                if dif(v) <= 0.0:
                    lo, hi = u, v
                    for _ in range(50):
                        medio = (lo + hi) / 2.0
                        lo, hi = (medio, hi) if dif(medio) > 0.0 else (lo, medio)
                    j = (lo + hi) / 2.0
                    break
            if j is None:
                # La cabeza pasa del ancho de la banda: ahí el cuerpo es el piso y la
                # faceta baja recta hasta él. Hay que ir plano por plano.
                y_ini = w_b
                resto = sorted(q for q in quiebres if q > w_b)
                j = w_b
                for _ in range(8):
                    A, B = min(planos, key=lambda q: q[0] - q[1] * (y_ini + 1e-6))
                    if B <= 1e-9:
                        break
                    raiz = (A - piso) / B
                    if resto and resto[0] < raiz:
                        y_ini = resto.pop(0)
                        continue
                    j = max(raiz, w_b)
                    break
            k = max((q for q in quiebres), default=0.0)
            k = min(max(k, 0.0), j)  # una arista tapada por la banda no cuenta

    if cabeza is None:
        j = k = 0.0
    ext = max(w_b, j)
    cortes = (-ext, -j, -k, k, j, ext)

    nb = max(3, n_y // 3)  # muestras de cada tramo de banda: ahí la curva es la media caña

    def tramo(u, v):
        return [u + (v - u) * i / (nb + 1) for i in range(1, nb + 1)]

    ys = [cortes[0]] + tramo(cortes[0], cortes[1]) + list(cortes[1:5]) + tramo(cortes[4], cortes[5]) + [cortes[5]]

    def radio(y):
        r = cuerpo(y)
        return max(r, cabeza(y)) if cabeza is not None else r

    def agujero(y):
        u = min(1.0, abs(y) / w_b)
        return r_int + confort * (1.0 - math.sqrt(max(0.0, 1.0 - u * u)))

    n_hueco = 2 * n_y - len(ys) - 2
    pts = [(y, radio(y)) for y in ys]
    pts.append((cortes[5], agujero(cortes[5])))
    pts.extend((w_b - 2.0 * w_b * i / (n_hueco + 1), agujero(w_b - 2.0 * w_b * i / (n_hueco + 1)))
               for i in range(1, n_hueco + 1))
    pts.append((cortes[0], agujero(cortes[0])))
    return pts, cabeza is not None


def _construir_facetado(p):
    \"\"\"bmesh cerrado del anillo con top `Facetado`. Mismo contrato que `construir`.\"\"\"
    n = int(p.segmentos)
    n_y = _MUESTRAS_Y[n]
    contorno = _poligono_facetas(p)
    z_placa = r_banda(p, 0.0) + p.top_alto
    facetas = _facetas(p, contorno, z_placa)

    # Ángulos con signo, de -π a π. Los pasos van parejos salvo los de cada VÉRTICE
    # de la cara, que se meten exactos: sin ellos las puntas del rombo se cortan.
    ds = [(2.0 * math.pi * i / n) if i <= n // 2 else (2.0 * math.pi * i / n - 2.0 * math.pi)
          for i in range(n)]
    tol = math.pi / n * 0.25
    for x in sorted({round(q[0], 9) for q in contorno}):
        extra = math.atan(x / z_placa)
        j = min(range(len(ds)), key=lambda i: abs(ds[i] - extra))
        if abs(ds[j] - extra) < tol:
            ds[j] = extra
        else:
            ds.append(extra)

    # De adentro hacia afuera en cada lado: la cabeza, una vez que dejó de asomar,
    # no vuelve (el plano de una faceta puede volver a salir del aro mucho más allá).
    vivo = {1: True, -1: True}
    secciones = {}
    for i in sorted(range(len(ds)), key=lambda i: abs(ds[i])):
        d = ds[i]
        lado = 1 if d >= 0.0 else -1
        pts, hay = _seccion_facetada(p, d, z_placa, facetas, n_y, vivo[lado])
        if not hay:
            vivo[lado] = False
            if d == 0.0:
                vivo[-lado] = False
        secciones[i] = pts

    bm = bmesh.new()
    anillos = []
    for i in sorted(range(len(ds)), key=lambda i: ds[i] if ds[i] >= 0.0 else ds[i] + 2.0 * math.pi):
        s, c = math.sin(ds[i]), math.cos(ds[i])
        anillos.append([bm.verts.new((r * s, y, r * c)) for y, r in secciones[i]])
    return _ensamblar(bm, anillos, False)


PYEOF
python3 - << 'PYEOF'
src = open('/tmp/sb/operators/ring.py', encoding='utf-8').read()
blk = open('/tmp/facetado_block.py', encoding='utf-8').read().replace('\\"\\"\\"', '"""')

# tail refactor
old_tail_start = "    m = len(anillos[0])\n    for i in range(len(anillos)):"
i = src.index(old_tail_start)
j = src.index("    return bm, partida, abs(volumen)\n", i) + len("    return bm, partida, abs(volumen)\n")
tail = src[i:j]
src = src[:i] + "    return _ensamblar(bm, anillos, partida)\n" + src[j:]
helper = "def _ensamblar(bm, anillos, partida):\n    \"\"\"Puentea las secciones (cíclico), cierra y orienta la malla. Devuelve `(bm, partida, volumen)`.\"\"\"\n" + tail + "\n\n"
# insert helper + facetado block before construir
k = src.index("def construir(p):")
src = src[:k] + helper + blk + src[k:]
# early branch
src = src.replace('''    r_int = diametro_interior(p) / 2.0

    def w_banda(a):''', '''    if p.top == 'FACETADO':
        return _construir_facetado(p)
    r_int = diametro_interior(p) / 2.0

    def w_banda(a):''', 1)
# props
src = src.replace('''    aviso_huella: bpy.props.BoolProperty(''', '''    facetas: bpy.props.EnumProperty(
        name="Base", description="Contorno de la cara plana del top Facetado",
        items=FACETAS, default='ROMBO', update=_reconstruir,
    )
    faceta: bpy.props.FloatProperty(
        name="Faceta",
        description="Cuánto se aleja cada faceta de la cara antes de tocar la banda, en planta y "
                    "desde el medio del lado. Chico: facetas empinadas, el sello sale casi parado. "
                    "Grande: facetas tendidas",
        default=2.0, min=0.3, unit='LENGTH', update=_reconstruir,
    )
    aviso_huella: bpy.props.BoolProperty(''', 1)
open('/tmp/sb/operators/ring.py', 'w', encoding='utf-8').write(src)
PYEOF
cd /tmp && /tmp/bv/bin/python -c "
import sys; sys.path.insert(0,'/tmp')
import base_test as b
from sirobuilder.operators import ring
bm,pa,vol = ring.construir(b.P())
print('rect', b.stats(bm))
import time
for fa in ('ROMBO','CUADRADO'):
    t=time.time()
    bm,pa,vol = ring.construir(b.P(top='FACETADO', facetas=fa))
    print(fa, b.stats(bm), round(time.time()-t,3))
" 2>&1 | tail -12

Output

rect (7428, 7440, 0, 0, 1023.2989857451951)
ROMBO (6621, 6638, 0, 0, 1214.1402090399195) 0.028
CUADRADO (7129, 7142, 0, 0, 681.79514123107) 0.025


Comparando los volúmenes de dos figuras cerradas.

Comparando el volumen de las figuras con el refuerzo por defecto.

bash

cd /tmp && cat > /tmp/dbg.py << 'EOF'
import sys, math; sys.path.insert(0,'/tmp')
import base_test as b
from sirobuilder.operators import ring
for fa in ('ROMBO','CUADRADO'):
    p = b.P(top='FACETADO', facetas=fa)
    cont = ring._poligono_facetas(p)
    zp = ring.r_banda(p,0.0)+p.top_alto
    fac = ring._facetas(p, cont, zp)
    print(fa, 'contorno', [(round(x,2),round(y,2)) for x,y in cont], 'z_placa', round(zp,3))
    print(' facetas', [(round(a,3),round(c,3),round(d,3),round(s,3)) for a,c,d,s in fac])
    for d in (0.0, 0.2, 0.4, 0.5, 0.6, 0.8):
        pts, hay = ring._seccion_facetada(p, d, zp, fac, 17, True)
        ys = [round(y,2) for y,r in pts[:16]]
        rs = [round(r,2) for y,r in pts[:16]]
        print('  d',d,'hay',hay, 'ys', ys[:14])
        print('       rs', rs[:14])
EOF
/tmp/bv/bin/python /tmp/dbg.py 2>&1 | tail -40

Output

ROMBO contorno [(7.0, 0.0), (0.0, 4.5), (-7.0, 0.0), (0.0, -4.5)] z_placa 12.9
 facetas [(0.541, 0.841, 3.785, 1.811), (-0.541, 0.841, 3.785, 1.811), (-0.541, -0.841, 3.785, 1.811), (0.541, -0.841, 3.785, 1.811)]
  d 0.0 hay True ys [-2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0]
       rs [12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9]
  d 0.2 hay True ys [-2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0]
       rs [13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16]
  d 0.4 hay True ys [-4.11, -4.11, -4.11, -4.11, -4.11, -4.11, -4.11, -4.11, 4.11, 4.11, 4.11, 4.11, 4.11, 4.11]
       rs [10.36, 10.36, 10.36, 10.36, 10.36, 10.36, 10.36, 10.36, 10.36, 10.36, 10.36, 10.36, 10.36, 10.36]
  d 0.5 hay True ys [-3.83, -3.83, -3.83, -3.83, -3.83, -3.83, -3.83, -3.83, 3.83, 3.83, 3.83, 3.83, 3.83, 3.83]
       rs [10.34, 10.34, 10.34, 10.34, 10.34, 10.34, 10.34, 10.34, 10.34, 10.34, 10.34, 10.34, 10.34, 10.34]
  d 0.6 hay True ys [-3.64, -3.64, -3.64, -3.64, -3.64, -3.64, -3.64, -3.64, 3.64, 3.64, 3.64, 3.64, 3.64, 3.64]
       rs [10.31, 10.31, 10.31, 10.31, 10.31, 10.31, 10.31, 10.31, 10.31, 10.31, 10.31, 10.31, 10.31, 10.31]
  d 0.8 hay True ys [-3.56, -3.56, -3.56, -3.56, -3.56, -3.56, -3.56, -0.0, 0.0, 3.56, 3.56, 3.56, 3.56, 3.56]
       rs [10.25, 10.25, 10.25, 10.25, 10.25, 10.25, 10.25, 14.12, 14.12, 10.25, 10.25, 10.25, 10.25, 10.25]
CUADRADO contorno [(7.0, 4.5), (-7.0, 4.5), (-7.0, -4.5), (7.0, -4.5)] z_placa 12.9
 facetas [(0.0, 1.0, 4.5, 1.25), (-1.0, -0.0, 7.0, 3.119), (0.0, -1.0, 4.5, 1.25), (1.0, -0.0, 7.0, 3.119)]
  d 0.0 hay True ys [-2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0]
       rs [12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9, 12.9]
  d 0.2 hay True ys [-2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0]
       rs [13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16, 13.16]
  d 0.4 hay True ys [-2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0]
       rs [14.01, 14.01, 14.01, 14.01, 14.01, 14.01, 14.01, 14.01, 14.01, 14.01, 14.01, 14.01, 14.01, 14.01]
  d 0.5 hay True ys [-2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0]
       rs [14.64, 14.64, 14.64, 14.64, 14.64, 14.64, 14.64, 14.64, 14.64, 14.64, 14.64, 14.64, 14.64, 14.64]
  d 0.6 hay True ys [-2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0]
       rs [13.43, 13.43, 13.43, 13.43, 13.43, 13.43, 13.43, 13.43, 13.43, 13.43, 13.43, 13.43, 13.43, 13.43]
  d 0.8 hay True ys [-2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0]
       rs [11.84, 11.84, 11.84, 11.84, 11.84, 11.84, 11.84, 11.84, 11.84, 11.84, 11.84, 11.84, 11.84, 11.84]
