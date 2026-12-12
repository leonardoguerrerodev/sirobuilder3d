"""Toolbar de SiroBuilder: una sola pestaña, 6 secciones por etapa del trabajo.

Vista y ayudas (siempre) → Pieza en edición (contextual) → Crear → Colocar →
Cortar y rellenar → Malla → Peso. Las secciones que no aplican a la selección actual
no se dibujan (`poll`), así no se apilan avisos de "selecciona una pieza".

Reglas de la barra (revisión de UX, 6-dic-2026), para que sea corta y se entienda:
- lista ▾ para elegir entre 4 o más opciones que se eligen una vez (formas, metal);
- botones partidos para 2 o 3 opciones que se alternan (Relieve│Grabado);
- dos números hermanos van en una fila (`_par`);
- cajas de aviso solo para errores: lo que explica un botón va en su tooltip.
"""

import math

import bpy

from ..operators import cut, depthmap_relief, extrude_down, forma, gema, group, ring, simplify, select_mark, snap_dock, texto, vivo, weight
from . import iconos, overlay, transformar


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


def flechas_locales(scene):
    return scene.transform_orientation_slots[0].type == 'LOCAL'


class SIRO_OT_flechas_locales(bpy.types.Operator):
    """Flechas de la pieza: el gizmo y G X/Y/Z siguen los ejes de la pieza (una gema girada se asoma en diagonal, el plano de corte se corre por su normal). Otro clic: ejes del mundo"""
    bl_idname = "siro.flechas_locales"
    bl_label = "Flechas de la pieza"

    def execute(self, context):
        # Es la orientación de transformación nativa (Global ⇄ Local): vale para
        # todo objeto, y Blender la guarda con el .blend
        slot = context.scene.transform_orientation_slots[0]
        slot.type = 'GLOBAL' if slot.type == 'LOCAL' else 'LOCAL'
        forma.rehacer(context.active_object, context)  # un ajuste en curso cambia de ejes
        return {'FINISHED'}


def _vista3d(context):
    sp = context.space_data
    if sp is not None and sp.type == 'VIEW_3D':
        return sp
    area = next((a for a in context.screen.areas if a.type == 'VIEW_3D'), None) if context.screen else None
    return area.spaces[0] if area else None


def vista_realista(context):
    sp = _vista3d(context)
    return sp is not None and sp.shading.type == 'MATERIAL'


class SIRO_OT_vista_realista(bpy.types.Operator):
    """Vista realista: las gemas se ven transparentes, refractan y destellan en las facetas, y el metal brilla (Material Preview con trazado de rayos). Otro clic: vista Sólida, la liviana para trabajar"""
    bl_idname = "siro.vista_realista"
    bl_label = "Vista realista"

    def execute(self, context):
        sp = _vista3d(context)
        if sp is None:
            return {'CANCELLED'}
        if sp.shading.type == 'MATERIAL':
            sp.shading.type = 'SOLID'
        else:
            # sin trazado de rayos EEVEE no refracta: la gema se vería lechosa
            context.scene.eevee.use_raytracing = True
            sp.shading.type = 'MATERIAL'
        return {'FINISHED'}


BOTON = 1.5  # alto único para todos los botones de acción
EJES = ('X', 'Y', 'Z')


def escena_en_mm(scene):
    u = scene.unit_settings
    return u.system == 'METRIC' and u.length_unit == 'MILLIMETERS' and abs(u.scale_length - 0.001) < 1e-9


def _aviso(layout, texto, icono='INFO'):
    """Los hints van en caja: leídos como aviso y no como texto suelto"""
    layout.box().label(text=texto, icon=icono)


def _par(layout, data, a, b, texto_a=None, texto_b=None):
    """Dos perillas hermanas en una fila, con el nombre dentro del campo"""
    fila = layout.row(align=True)
    fila.use_property_split = False
    for prop, t in ((a, texto_a), (b, texto_b)):
        fila.prop(data, prop, **({} if t is None else {"text": t}))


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
        valor = tuple(prop.default_array) if getattr(prop, "is_array", False) else prop.default
        poner(op, prop.identifier, valor)
    return op


def _aceptar(layout, idname, boton=True, **kwargs):
    """Botón que confirma: resaltado y con ✓ verde. Blender no deja teñir el fondo
    de un botón de verde desde Python (solo rojo, con `alert`): el color va en el
    ícono pintado a mano (ver iconos.py)."""
    fila = layout.row(align=True)
    fila.active_default = True
    kwargs["icon_value"] = iconos.icono('ACEPTAR')
    return _boton(fila, idname, **kwargs) if boton else fila.operator(idname, **kwargs)


def _cancelar(layout, idname, **kwargs):
    """Botón que descarta: rojo (`alert`) y con ✕"""
    fila = layout.row(align=True)
    fila.active_default = False
    fila.alert = True
    kwargs["icon_value"] = iconos.icono('CANCELAR')
    return _boton(fila, idname, **kwargs)


def poner(op, ident, valor):
    """Escribe una propiedad de un botón SIN disparar su `update=`.

    Esto corre en cada `draw`. Las propiedades con `update=` —las del Toro de
    Blender: `mode`, `major_radius`, `minor_radius`— avisan a la ventana al
    escribirse, el aviso pide otro redibujado y el redibujado vuelve a escribir:
    un bucle de ~90 actualizaciones del depsgraph por segundo mientras el panel
    Crear está a la vista. Con ese bucle G y el gizmo no movían ninguna pieza
    (medido en la sesión de Leo, 3-dic-2026: 0 actualizaciones sin el Toro, 126
    en 1,5 s con él). Escribir por clave toca la propiedad cruda y no avisa a
    nadie, el mismo truco que `ring._reconstruir` usa con `aviso_huella`."""
    try:
        prop = op.bl_rna.properties[ident]
        if prop.type == 'ENUM' and not prop.is_enum_flag:
            valor = prop.enum_items[valor].value  # la clave cruda guarda el número
        op[ident] = valor
    except (TypeError, AttributeError, KeyError):
        # enums de items dinámicos, sets, punteros: por atributo y solo si cambia
        try:
            if getattr(op, ident) != valor:
                setattr(op, ident, valor)
        except (TypeError, AttributeError):
            pass  # punteros y colecciones no tienen default asignable


def _tabla_ejes(layout, obj, columnas):
    """Posición, rotación y medidas lado a lado, una fila por eje: cuatro filas
    en vez de las quince que ocupaban apiladas, para poder tenerlas siempre a la
    vista. La columna de letras (ancho fijo) lleva el color de cada eje.

    `columnas` = ((título, propiedad, editable), ...)
    """
    split = layout.split(factor=0.09)
    letras = split.column(align=True)
    letras.label(text="")
    for eje in EJES:
        letras.label(text="", icon_value=iconos.icono(eje))
    campos = split.row(align=True)
    for titulo, prop, editable in columnas:
        col = campos.column(align=True)
        col.enabled = editable
        col.label(text=titulo, icon='NONE' if editable else 'LOCKED')
        for i in range(3):
            col.prop(obj, prop, index=i, text="")


def _espejo(atributo):
    """get/set de una perilla que muestra `atributo` del objeto con 2 decimales.
    El campo nativo enseña 5 cifras y en la columna angosta se cortaba («11.974 m»,
    que se lee metros). Al hacer clic Blender muestra el número completo, y
    arrastrar, Ctrl+Z y escribir siguen siendo los de siempre."""
    return {"get": lambda self: tuple(getattr(self, atributo)),
            "set": lambda self, v: setattr(self, atributo, v)}


class _SiroSection:
    """Secciones al ras: misma pestaña, mismo aspecto, sin anidar unas en otras"""
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "SiroBuilder"
    bl_icon = 'DOT'
    bl_glifo = None  # glifo propio de color (ver iconos.py); si falta, va bl_icon

    def draw_header(self, context):
        glifo = iconos.icono(self.bl_glifo) if self.bl_glifo else 0
        if glifo:
            self.layout.label(icon_value=glifo)
        else:
            self.layout.label(icon=self.bl_icon)


def _hay_plano_o_malla(context):
    obj = context.active_object
    return context.scene.objects.get(cut.CUTTER_NAME) is not None or (obj is not None and obj.type == 'MESH')


def _tipo_edicion(obj):
    """Qué se está editando en vivo: 'ANILLO', 'TEXTO', 'GEMA', 'RELIEVE' o None.

    Es lo que decide si existe la sección \"Pieza en edición\": una pieza ya
    aplicada a malla no tiene nada que ajustar ahí."""
    if obj is None:
        return None
    r = getattr(obj, "siro_ring", None)
    if r is not None and r.activo:
        return 'ANILLO'
    t = getattr(obj, "siro_texto", None)
    if t is not None and t.activo:
        return 'TEXTO'
    if gema.gema_de(obj) is not None:  # la gema, o su engaste o asiento
        return 'GEMA'
    if obj.type == 'MESH' and obj.modifiers.get(depthmap_relief.DISP_MOD) is not None:
        return 'RELIEVE'
    return None


# 1. VISTA Y AYUDAS ----------------------------------------------------------

class SIRO_PT_main(_SiroSection, bpy.types.Panel):
    """Lo que se usa en cualquier momento, sin importar en qué paso del trabajo estés"""
    bl_label = "Vista y ayudas"
    bl_options = {'HIDE_HEADER'}
    bl_icon = 'SHADERFX'
    bl_glifo = 'VISTA'

    def draw(self, context):
        layout = self.layout
        # setup de una sola vez: se esconde en cuanto está hecho
        if not escena_en_mm(context.scene):
            col = layout.column()
            col.scale_y = BOTON
            col.operator("siro.scene_mm", icon='SNAP_INCREMENT')

        # Solo iconos: son interruptores de vista, el tooltip dice cuál es cuál. La
        # regla va al lado de las medidas: es una ayuda para medir, no una pieza
        row = layout.row(align=True)
        row.operator("siro.toggle_dims", text="", icon='DRIVER_DISTANCE', depress=overlay.handler_active())
        _boton(row, "siro.regla_add", text="", icon='FIXED_SIZE')
        row.operator("siro.select_mark", text="", icon='RESTRICT_SELECT_OFF', depress=select_mark.mark_active())
        acople = snap_dock.dock_active(context.scene.tool_settings)
        row.operator("siro.snap_dock", text="", icon='SNAP_ON' if acople else 'SNAP_OFF', depress=acople)
        row.operator("siro.flechas_locales", text="", icon='ORIENTATION_LOCAL',
                     depress=flechas_locales(context.scene))
        row.operator("siro.vista_realista", text="", icon='MATERIAL', depress=vista_realista(context))


# 2. CREAR -------------------------------------------------------------------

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
    # cilindro de 3 lados: dos caras triangulares y tres caras rectangulares
    ("mesh.primitive_cylinder_add", "Prisma", 'PRISMA', {"vertices": 3, "radius": 15.0, "depth": 30.0}),
)

# Lados de las formas curvas. Blender trae 32: en una pieza de 30 mm cada cara
# mide ~3 mm y se ve (y se imprime) facetada.
_LADOS = {
    "Esfera": lambda n: {"segments": n, "ring_count": max(4, n // 2)},
    "Cilindro": lambda n: {"vertices": n},
    "Cono": lambda n: {"vertices": n},
    "Toro": lambda n: {"major_segments": n, "minor_segments": max(8, n // 3)},
}


_items_formas = []  # Blender exige guardar la lista de un enum dinámico


def _formas(self, context):
    """Las formas de PRIMITIVAS. Dinámico solo por el Prisma, cuyo glifo propio
    tiene número de icono recién al registrar iconos.py. El id es el nombre
    («Cilindro»): así lo llaman los tests y el menú circular."""
    _items_formas[:] = [
        (nombre, nombre, f"Agrega un {nombre.lower()} a escala de joya",
         iconos.icono(icono) if iconos.es_glifo(icono) else icono, i)
        for i, (_idname, nombre, icono, _props) in enumerate(PRIMITIVAS)]
    return _items_formas


class SIRO_OT_primitiva(bpy.types.Operator):
    """Agrega la forma a escala de joya. Las curvas salen con la resolución de «Lados» y sombreado suave; se ajusta después en el panel de abajo a la izquierda (F9)"""
    bl_idname = "siro.primitiva"
    bl_label = "Agregar forma"
    bl_options = {'REGISTER', 'UNDO'}

    cual: bpy.props.EnumProperty(name="Forma", items=_formas, options={'SKIP_SAVE'})
    lados: bpy.props.IntProperty(name="Lados", description="Resolución de la curva: más lados = más redonda",
                                 default=0, min=0, soft_min=8, soft_max=512, options={'SKIP_SAVE'})

    def execute(self, context):
        fila = next((f for f in PRIMITIVAS if f[1] == self.cual), None)
        if fila is None:
            return {'CANCELLED'}
        idname, nombre, _icono, props = fila
        props = dict(props)
        if nombre in _LADOS:
            if self.lados < 3:  # 0 = los de la última vez; queda escrito para F9
                self.lados = context.scene.siro_lados
            else:  # cambiado en F9: la próxima forma nace igual
                context.scene.siro_lados = self.lados
            props.update(_LADOS[nombre](self.lados))
        grupo, op = idname.split(".")
        getattr(getattr(bpy.ops, grupo), op)(**props)
        if nombre in _LADOS:
            # suave entre lados, filo en los cantos (tapas del cilindro, base del cono)
            bpy.ops.object.shade_smooth_by_angle(angle=math.radians(40))
        return {'FINISHED'}

    def draw(self, context):
        if self.cual in _LADOS:
            self.layout.prop(self, "lados")


class SIRO_PT_add(_SiroSection, bpy.types.Panel):
    bl_label = "Crear"
    bl_icon = 'ADD'
    bl_glifo = 'CREAR'

    def draw(self, context):
        layout = self.layout
        fila = layout.row(align=True)
        _boton(fila, "siro.ring_add", text="Anillo", icon='MESH_TORUS')
        _boton(fila, "siro.texto_add", text="Texto", icon='FONT_DATA')
        _boton(fila, "siro.gema_add", text="Gema", icon='MESH_ICOSPHERE')
        # Listas que actúan al elegir: un botón por forma eran 3 filas para algo
        # que se usa de vez en cuando. Los lados de las curvas, en F9.
        fila = layout.row(align=True)
        fila.operator_menu_enum("siro.primitiva", "cual", text="Forma", icon='MESH_CUBE')
        fila.menu("SIRO_MT_relieve", text="Relieve", icon='IMAGE_DATA')


class SIRO_MT_relieve(bpy.types.Menu):
    """Relieve desde una imagen o desde otra pieza 3D"""
    bl_idname = "SIRO_MT_relieve"
    bl_label = "Relieve"

    def draw(self, context):
        _boton(self.layout, "siro.depthmap_relief", text="Desde imagen", icon='IMAGE_DATA')
        _boton(self.layout, "siro.bake_depthmap", text="Desde pieza 3D", icon='MOD_SHRINKWRAP')


# 3. PIEZA EN EDICIÓN (contextual) --------------------------------------------

class SIRO_PT_edit(_SiroSection, bpy.types.Panel):
    """Anillo vivo, texto vivo o relieve sin aplicar: mientras no se aplique, cada
    medida reconstruye la pieza. Solo existe si la pieza activa es una de esas."""
    bl_label = "Pieza en edición"
    bl_icon = 'MODIFIER'
    bl_glifo = 'EDICION'

    @classmethod
    def poll(cls, context):
        return _tipo_edicion(context.active_object) is not None

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        tipo = _tipo_edicion(obj)

        if tipo == 'ANILLO':
            p = obj.siro_ring
            # el peso, en vivo, está en la sección Peso del final
            col = layout.column()
            col.scale_y = BOTON
            _aceptar(col, "siro.ring_apply")
        elif tipo == 'TEXTO':
            _dibujar_texto(layout, obj, obj.siro_texto)
        elif tipo == 'GEMA':
            p = gema.gema_de(obj).siro_gema
            caja = layout.box().column(align=True)
            fila = caja.row()
            fila.label(text=f"{gema.quilates(p):.2f} ct", icon='MESH_ICOSPHERE')
            fila.label(text=f"Piedra {p.largo:.2f} × {p.ancho if p.corte != 'REDONDO' else p.largo:.2f} mm")
            if p.exterior[0] > 0.0:
                # lo que se mide con el pie de metro por fuera del metal
                caja.label(text=f"Con {'garras' if p.engaste == 'GARRAS' else 'bisel'}: "
                                f"{p.exterior[0]:.2f} × {p.exterior[1]:.2f} mm", icon='DRIVER_DISTANCE')
            # como Restar: la pieza seleccionada con la gema, o la que toca
            elegidas = gema.piezas_seleccionadas(context)
            col = layout.column()
            col.scale_y = BOTON
            _aceptar(col, "siro.gema_engastar",
                     text=f"Engastar en {elegidas[0].name}" if elegidas else "Engastar en la pieza que toca")
        else:
            col = layout.column()
            col.scale_y = BOTON
            _aceptar(col, "siro.apply_relief")
            # las dos perillas del relieve, sin subpanel propio (26 px de cabecera)
            disp = obj.modifiers.get(depthmap_relief.DISP_MOD)
            col = layout.column()
            col.use_property_split = True
            col.use_property_decorate = False
            if disp.texture is not None:
                col.prop(disp.texture, "filter_size", text="Suavizado")
            col.prop(disp, "strength", text="Profundidad (mm)")


class _SiroSub:
    """Subsección plegable de \"Pieza en edición\", solo para un tipo de pieza"""
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_parent_id = "SIRO_PT_edit"
    tipo = None

    @classmethod
    def poll(cls, context):
        return _tipo_edicion(context.active_object) == cls.tipo

    def _col(self):
        col = self.layout.column()
        col.use_property_split = True
        col.use_property_decorate = False
        return col


class SIRO_PT_edit_talla(_SiroSub, bpy.types.Panel):
    bl_label = "Talla y banda"
    tipo = 'ANILLO'

    def draw(self, context):
        p = context.active_object.siro_ring
        col = self._col()
        col.prop(p, "talla")
        if p.talla == 'MEDIDA':
            col.prop(p, "diametro")
            col.label(text=f"\u2248 talla {ring.talla_cercana(p.diametro)}", icon='DRIVER_DISTANCE')
        else:
            col.label(text=f"\u2300 interior {ring.DIAMETRO[p.talla]} mm", icon='DRIVER_DISTANCE')
        col.prop(p, "perfil")
        # La cabeza abombada también lleva la media caña, aunque el perfil sea otro.
        if p.perfil in ('MEDIA_CANA', 'CONFORT') or (p.top != 'NINGUNO' and p.cabeza == 'ABOMBADA'):
            col.prop(p, "abombado")
        if p.perfil == 'CONFORT':
            col.prop(p, "confort")
        if p.perfil == 'BISELADO':
            col.prop(p, "bisel")
        _par(col, p, "ancho", "grosor")
        cab, cuerpo = self.layout.panel("siro_talla_mas", default_closed=True)
        cab.label(text="Más")
        if cuerpo is not None:
            c = cuerpo.column()
            c.use_property_split = True
            c.use_property_decorate = False
            c.prop(p, "refuerzo")
            c.prop(p, "afinado")
            c.prop(p, "segmentos")


class SIRO_PT_edit_cabeza(_SiroSub, bpy.types.Panel):
    bl_label = "Cabeza"
    tipo = 'ANILLO'

    def draw(self, context):
        p = context.active_object.siro_ring
        col = self._col()
        col.prop(p, "top")
        if p.top == 'NINGUNO':
            return
        if p.top == 'CIRCULO':
            col.prop(p, "top_largo", text="Diámetro")
        else:
            _par(col, p, "top_largo", "top_ancho", "Largo", "Ancho")
        col.prop(p, "top_alto")
        _par(col, p, "marco", "pared")
        col.prop(p, "cabeza")
        # el error, fuera del pliegue: se ve aunque «Más» esté cerrado
        if p.aviso_huella:
            _aviso(self.layout, "A este giro el sello se parte: la muesca se rellena", 'ERROR')
        cab, cuerpo = self.layout.panel("siro_cabeza_mas", default_closed=True)
        cab.label(text="Más")
        if cuerpo is None:
            return
        c = cuerpo.column()
        c.use_property_split = True
        c.use_property_decorate = False
        # Sin efecto en las redondas (sin esquinas) ni en el corazón (cúspides
        # de curva, no vértices de polígono): ver la descripción de la perilla.
        if p.top not in ('OVALO', 'CIRCULO', 'CORAZON'):
            c.prop(p, "redondeo")
        c.prop(p, "giro")
        c.prop(p, "masa")
        c.prop(p, "cintura")


class SIRO_PT_edit_punzon(_SiroSub, bpy.types.Panel):
    bl_label = "Punzón"
    bl_options = {'DEFAULT_CLOSED'}
    tipo = 'ANILLO'

    def draw_header(self, context):
        # El interruptor en la cabecera: apagado, el subpanel es una sola fila.
        self.layout.prop(context.active_object.siro_ring, "punzon", text="")

    def draw(self, context):
        p = context.active_object.siro_ring
        col = self._col()
        col.active = p.punzon
        _par(col, p, "pz_largo", "pz_ancho")
        col.prop(p, "pz_alto")
        _par(col, p, "pz_angulo", "pz_desplazamiento")
        _par(col, p, "pz_empuje", "pz_giro")
        fila = col.row(align=True)
        fila.use_property_split = False
        fila.prop(p, "tela_modo", expand=True)
        if p.tela_modo == 'CAIDA':
            _par(col, p, "tela_caida", "tela_suavizado")
        else:
            col.prop(p, "tela_tension")
        _par(col, p, "tela_curva", "tela_fundido")
        fila = col.row(align=True)
        fila.use_property_split = False
        fila.prop(p, "tela_interior", expand=True)


def _contorno_texto(col, obj, p):
    """Contorno con lo que es («Exterior 1/2», «Agujero 2/2») y el botón de releer"""
    corto = texto._info.get(obj.name, {}).get("corto") or "Contorno"
    fila = col.row(align=True)
    fila.prop(p, "contorno", text=corto)
    fila.operator("siro.texto_releer", text="", icon='FILE_REFRESH')


def _dibujar_texto(layout, obj, p):
    """Texto vivo, sin subpanel propio, en el orden en que se piensa: confirmar →
    qué dice → dónde → cómo. Lo que se ajusta poco va a «Más opciones»."""
    col = layout.column()
    col.scale_y = BOTON
    fila = col.row(align=True)
    _aceptar(fila, "siro.texto_aplicar",
             text="Fusionar en la pieza" if p.operacion == 'RELIEVE' else "Grabar en la pieza")
    _boton(fila, "siro.texto_malla", text="Solo malla", icon='MESH_DATA')
    # Relieve│Grabado al lado del botón que cambia, con su profundidad
    fila = layout.row(align=True)
    fila.prop(p, "operacion", expand=True)
    fila.prop(p, "profundidad", text="")

    # qué dice
    layout.prop(p, "texto", text="")
    fila = layout.row(align=True)
    # Una sola forma de elegir la fuente (antes: lista de Blender, «Open» y lupa)
    fila.operator("siro.texto_fuente", text=p.fuente.name if p.fuente else "Fuente predeterminada",
                  icon='FONT_DATA')
    fila.operator("siro.texto_fuente", text="", icon='FILEBROWSER').archivo = True
    d = p.donde
    curva = d in ('CIRCULO', 'OVALO', 'CURVA', 'BORDE', 'CANTO')
    if p.repartir and curva:
        layout.prop(p, "alto")  # repartido, el espaciado lo pone el largo del contorno
    else:
        _par(layout, p, "alto", "espaciado", "Alto", "Espaciado")

    # dónde
    col = layout.column()
    col.use_property_split = True
    col.use_property_decorate = False
    col.prop(p, "donde")
    col.prop(p, "anillo", text="Sobre")
    if d == 'CIRCULO':
        _par(col, p, "radio", "posicion")
    elif d == 'OVALO':
        _par(col, p, "ovalo_largo", "ovalo_ancho")
    elif d == 'CURVA':
        col.prop(p, "curva")
    if d in ('CIRCULO', 'OVALO', 'CURVA'):
        col.row(align=True).prop(p, "lado", expand=True)
    if d == 'OVALO':
        col.prop(p, "posicion")
    elif d == 'BORDE':
        col.prop(p, "borde")
        _contorno_texto(col, obj, p)
        _par(col, p, "margen", "posicion", "Distancia")
    elif d == 'CANTO':
        _contorno_texto(col, obj, p)
        _par(col, p, "desplazamiento", "posicion", "Altura")
    elif d in ('FUERA', 'DENTRO'):
        if p.anillo is None:
            col.prop(p, "radio")
        _par(col, p, "angulo", "desplazamiento")
    for a in texto._info.get(obj.name, {}).get("avisos", ()):
        _aviso(layout, a, 'ERROR')

    # cómo, en fino
    cab, cuerpo = layout.panel("siro_texto_mas", default_closed=True)
    cab.label(text="Más opciones")
    if cuerpo is None:
        return
    c = cuerpo.column()
    c.use_property_split = True
    c.use_property_decorate = False
    if d == 'BORDE':
        c.row(align=True).prop(p, "lado_borde", expand=True)
        c.prop(p, "cara")
    if d in ('BORDE', 'CANTO'):
        c.prop(p, "girar")
    if curva:
        c.prop(p, "repartir")
        if p.repartir:
            c.prop(p, "abarca")
    c.prop(p, "fundido")
    c.prop(p, "detalle")


class SIRO_PT_edit_gema(_SiroSub, bpy.types.Panel):
    """Qué piedra es: forma, facetado y material"""
    bl_label = "Piedra"
    tipo = 'GEMA'

    def draw(self, context):
        p = gema.gema_de(context.active_object).siro_gema
        col = self._col()
        # la lista queda en su lugar (apagada con la forma propia): nada salta al marcar
        fila = col.row()
        fila.active = not p.forma_propia
        fila.prop(p, "corte_lista")
        col.prop(p, "forma_propia")
        if p.forma_propia:
            col.row(align=True).operator("siro.gema_svg", text=p.svg_nombre or "Cargar forma…", icon='FILEBROWSER')
            col.prop(p, "facetado")
            if not p.svg_nombre:
                _aviso(self.layout, "Carga un SVG o una imagen: mientras tanto es un óvalo", 'INFO')
        col.prop(p, "piedra")
        if p.corte == 'REDONDO':
            col.prop(p, "largo", text="Diámetro")
        else:
            col.prop(p, "largo")
            fila = col.row(align=True)
            fila.prop(p, "ancho")
            # el candado al lado del ancho: con él cerrado la piedra crece pareja
            fila.prop(p, "proporcion_fija", text="", icon='LOCKED' if p.proporcion_fija else 'UNLOCKED')
        fila = col.row(align=True)
        fila.prop(p, "punta_x")
        fila.prop(p, "punta_y")


class SIRO_PT_edit_engaste(_SiroSub, bpy.types.Panel):
    bl_label = "Engaste"
    tipo = 'GEMA'

    def draw(self, context):
        p = gema.gema_de(context.active_object).siro_gema
        fila = self.layout.row(align=True)
        fila.prop(p, "engaste", expand=True)
        col = self._col()
        if p.engaste == 'GARRAS':
            _par(col, p, "n_garras", "grosor")
            col.prop(p, "giro_garras")
        elif p.engaste == 'BISEL':
            col.prop(p, "pared")
        if p.engaste != 'NINGUNO':
            _par(col, p, "sobre", "bajo", "Sobre", "Bajo")


class SIRO_PT_edit_garras(bpy.types.Panel):
    """Una perilla de giro por garra: la corre por el borde de la piedra"""
    bl_label = "Garras una por una"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_parent_id = "SIRO_PT_edit_engaste"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        g = gema.gema_de(context.active_object)
        return g is not None and g.siro_gema.engaste == 'GARRAS'

    def draw(self, context):
        p = gema.gema_de(context.active_object).siro_gema
        col = self.layout.column(align=True)
        for i, it in enumerate(p.garras_giro, 1):
            col.prop(it, "giro", text=f"Garra {i}")


class SIRO_PT_edit_asiento(_SiroSub, bpy.types.Panel):
    """El hueco de la piedra en la pieza: se resta al engastar"""
    bl_label = "Asiento en la pieza"
    bl_options = {'DEFAULT_CLOSED'}
    tipo = 'GEMA'

    def draw_header(self, context):
        self.layout.prop(gema.gema_de(context.active_object).siro_gema, "asiento", text="")

    def draw(self, context):
        p = gema.gema_de(context.active_object).siro_gema
        self._col().prop(p, "pieza")
        col = self._col()
        col.active = p.asiento
        _par(col, p, "sobre_asiento", "holgura", "Despeje", "Holgura")
        col.prop(p, "agujero")
        col.prop(p, "profundidad")


class SIRO_PT_edit_mapa(_SiroSub, bpy.types.Panel):
    bl_label = "Mapa de alturas"
    bl_options = {'DEFAULT_CLOSED'}
    tipo = 'RELIEVE'

    def draw(self, context):
        scene = context.scene
        col = self._col()
        col.prop(scene, "siro_dm_domo")
        col.prop(scene, "siro_dm_contraste")
        col.prop(scene, "siro_dm_tolerancia")
        col.prop(scene, "siro_dm_invertir")
        _boton(self.layout, "siro.prep_depthmap", icon='IMAGE_ZDEPTH')


# 4. COLOCAR -----------------------------------------------------------------

class SIRO_PT_place(_SiroSection, bpy.types.Panel):
    bl_label = "Colocar"
    bl_icon = 'OBJECT_ORIGIN'
    bl_glifo = 'COLOCAR'

    @classmethod
    def poll(cls, context):
        return context.active_object is not None

    def draw_header_preset(self, context):
        """Lo que hace el Mover/Rotar/Escalar en curso, como el peso: a la vista aunque
        Colocar esté plegado. Solo estado de Python (ver transformar.py)"""
        transformar.dibujar_lectura(self.layout, context, iconos.icono, flechas_locales(context.scene))

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        viva = vivo.es_vivo(obj)

        # Una sola fila, solo iconos (el tooltip dice cuál es cuál): Mover, Rotar y
        # Escalar nativos · apoyar en la base · espejo con las letras de color
        fila = layout.row(align=True)
        transformar.dibujar_barra(fila, context, solo_icono=True)
        fila.separator()
        _boton(fila, "siro.align_base", text="", icon='TRIA_DOWN_BAR')
        fila.separator()
        fila.label(text="", icon='MOD_MIRROR')
        for eje in EJES:
            _boton(fila, "siro.mirror", text="", icon_value=iconos.icono(eje)).axis = eje

        # En una pieza viva la escala se resetea en la siguiente reconstrucción:
        # editarla acá no hace nada, así que su columna se muestra pero apagada.
        _tabla_ejes(layout, obj, (("Posición", "siro_pos", True),
                                  ("Rotación", "siro_rot", True),
                                  ("Medida", "siro_med", not viva)))
        if not viva and any(obj.lock_scale):
            _boton(layout, "siro.unlock_scale", text="Desbloquear escala", icon='UNLOCKED')


# 5. CORTAR Y RELLENAR -------------------------------------------------------

class SIRO_PT_cut(_SiroSection, bpy.types.Panel):
    """Plano de corte, corte por forma y relleno hacia abajo: un selector y un
    solo flujo visible. Plano y relleno comparten el mismo plano en la escena, así
    que mientras haya uno puesto el selector se apaga y manda el modo del plano."""
    bl_label = "Cortar y rellenar"
    bl_icon = 'MOD_BOOLEAN'
    bl_glifo = 'CORTAR'
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return _hay_plano_o_malla(context)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        plano = scene.objects.get(cut.CUTTER_NAME)
        obj = context.active_object

        if plano is not None:
            # el relleno bloquea la rotación del plano (ver extrude_plane)
            modo = 'RELLENAR' if any(plano.lock_rotation) else 'PLANO'
        else:
            modo = scene.siro_cut_modo

        row = layout.row(align=True)
        row.enabled = plano is None
        row.prop(scene, "siro_cut_modo", expand=True)

        if modo == 'PLANO':
            self._plano(layout, plano)
        elif modo == 'FORMA':
            self._forma(layout, scene)
        else:
            self._rellenar(context, layout, scene, plano, obj)

    def _plano(self, layout, plano):
        col = layout.column(align=True)
        col.scale_y = BOTON
        _boton(col, "siro.add_cut_plane", icon='MESH_PLANE')
        if plano is None:
            return  # cómo se usa: en el tooltip del botón
        layout.label(text="Sólido = se conserva · fantasma = se descarta", icon='GHOST_ENABLED')
        fila = layout.row(align=True)
        fila.scale_y = BOTON
        # `boton=False`: Cortar recuerda qué lado conservar de la vez anterior
        _aceptar(fila, "siro.cut", boton=False, text="Cortar")
        _cancelar(fila, "siro.cancel_cut", text="Cancelar")

    def _forma(self, layout, scene):
        # Recortar/Partir es el MODO, y elegir la forma ES la acción que arranca
        # el trazo, como en Nomad y 3D Builder: una lista que actúa al elegir (un
        # selector suelto parecía botón, se clickeaba y no pasaba nada). Recortar
        # y Conservar los lee el operador de la escena; «Esc cancela» lo dice la
        # barra de estado mientras se dibuja.
        row = layout.row(align=True)
        row.prop(scene, "siro_action", expand=True)
        if scene.siro_action == 'TRIM':  # Partir deja las dos partes: no hay qué conservar
            col = layout.column()
            col.use_property_split = True
            col.use_property_decorate = False
            col.prop(scene, "siro_keep")
        col = layout.column()
        col.scale_y = BOTON
        col.operator_menu_enum("siro.shape_cut", "shape", text="Dibujar forma", icon='GREASEPENCIL')

    def _rellenar(self, context, layout, scene, plano, obj):
        col = layout.column()
        col.scale_y = BOTON
        _boton(col, "siro.extrude_plane", icon='MESH_PLANE')
        if plano is None:
            return

        col = layout.column()
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(plano, "location", index=2, text="Altura")
        col.prop(scene, "siro_base_z")
        col.prop(scene, "siro_resolucion")

        # el paso depende del tamaño de la pieza, así que el número abstracto de
        # la grilla no le dice nada a nadie. Va como texto y no en caja.
        pieza = scene.objects.get(plano.get("siro_target", "")) or obj
        if pieza is not None and pieza.type == 'MESH':
            paso = extrude_down.paso_silueta(pieza, int(scene.siro_resolucion))
            col.label(text=f"Escalón del borde: {paso:.3f} mm")

        fila = layout.row(align=True)
        fila.scale_y = BOTON
        _aceptar(fila, "siro.extrude_down", text="Rellenar").resolucion = scene.siro_resolucion
        _cancelar(fila, "siro.cancel_cut", text="Cancelar")


# 6. MALLA -------------------------------------------------------------------

class SIRO_PT_mesh(_SiroSection, bpy.types.Panel):
    bl_label = "Malla"
    bl_icon = 'MESH_DATA'
    bl_glifo = 'MALLA'
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH'

    def draw(self, context):
        """De a pares, en el orden del trabajo: juntar o cortar piezas, dejarlas
        sanas, ordenarlas, y la forma con su resolución (8-dic-2026)."""
        layout = self.layout
        col = layout.column(align=True)
        fila = col.row(align=True)
        _boton(fila, "siro.boolean", text="Fusionar", icon='SELECT_EXTEND').operation = 'UNION'
        _boton(fila, "siro.boolean", text="Restar", icon='SELECT_SUBTRACT').operation = 'DIFFERENCE'
        fila = col.row(align=True)
        _boton(fila, "siro.repair", text="Reparar A", icon='MODIFIER_ON')
        _boton(fila, "siro.repair", text="Reparar B", icon='MOD_BOOLEAN').metodo = 'B'
        fila = col.row(align=True)
        # un botón para una acción: si la selección ya es un grupo, lo deshace
        if any(group.GROUP_KEY in o.keys() for o in context.selected_objects):
            fila.operator("siro.ungroup", text="Desagrupar", icon='LIBRARY_DATA_BROKEN')
        else:
            fila.operator("siro.group", text="Agrupar", icon='GROUP')
        fila.operator("siro.separar", text="Separar", icon='MOD_EXPLODE')

        obj = context.active_object
        modo = obj.siro_forma_modo
        fila = col.row(align=True)
        for ident, texto_boton, icono in (('AHUSAR', "Ahusar", 'MESH_CONE'), ('FUNDIR', "Fundir", 'SPHERECURVE'),
                                           ('SUAVIZAR', "Suavizar", 'MOD_SMOOTH')):
            fila.operator("siro.forma", text=texto_boton, icon=icono, depress=modo == ident).modo = ident

        if modo != 'NO' and obj.mode == 'OBJECT':
            caja = layout.box()
            ejes = " (ejes de la pieza)" if forma.ejes_de_la_pieza(context) else ""
            caja.label(text={'AHUSAR': "Queda igual", 'FUNDIR': "Se funde", 'SUAVIZAR': "Contornos de la cara"}[modo] + ejes + ":")
            caja.row(align=True).prop(obj, "siro_forma_lado", expand=True)
            if modo == 'AHUSAR':
                caja.prop(obj, "siro_forma_punta", text="Punta ×", slider=True)
            else:
                caja.prop(obj, "siro_forma_radio", text="Radio")
            if modo == 'SUAVIZAR' and not obj.get("siro_forma_cantos", 1):
                caja.label(text="Ese lado no tiene cantos: elige otro", icon='ERROR')
            fila = caja.row(align=True)
            fila.scale_y = BOTON
            _aceptar(fila, "siro.forma_aplicar", text="Aplicar")
            _cancelar(fila, "siro.forma_cancelar", text="Cancelar")
            return

        fila = layout.row()
        fila.prop(obj, "siro_detalle", text="Detalle ×", slider=True)
        if simplify.detalle_pendiente(obj):
            # solo lectura: las caras de la malla y de la que se ve (evaluada)
            ev = obj.evaluated_get(context.evaluated_depsgraph_get())
            _aviso(layout, f"Caras: {len(obj.data.polygons):,} → {len(ev.data.polygons):,}".replace(",", "."),
                   'MOD_DECIM')
            fila = layout.row(align=True)
            fila.scale_y = BOTON
            _aceptar(fila, "siro.detalle_aplicar", text="Aplicar")
            _cancelar(fila, "siro.detalle_cancelar", text="Cancelar")


# 7. PESO (siempre a la vista) -----------------------------------------------

class SIRO_PT_peso(_SiroSection, bpy.types.Panel):
    """Peso en vivo de lo seleccionado. Solo LEE el caché de weight.py: un draw que
    calcula o escribe datos dispara otra actualización (ver `poner`)."""
    bl_label = "Peso"
    bl_icon = 'FILE_VOLUME'
    bl_options = {'DEFAULT_CLOSED'}

    def draw_header_preset(self, context):
        """La lectura, siempre a la vista aunque el panel esté plegado. Solo LEE el caché"""
        piezas, vol, abiertas, pendientes = weight.lectura(context)
        if not piezas:
            return
        if abiertas:
            self.layout.label(text="malla abierta", icon='ERROR')
        elif pendientes:
            self.layout.label(text="midiendo…", icon='TIME')
        else:
            _nombre, densidad = weight.metal(context.scene)
            extra = f" · {len(piezas)} piezas" if len(piezas) > 1 else ""
            self.layout.label(text=f"{vol * densidad:.2f} g{extra}")

    def draw(self, context):
        layout = self.layout
        layout.prop(context.scene, "siro_metal", text="")
        piezas, vol, abiertas, pendientes = weight.lectura(context)
        if not piezas:
            _aviso(layout, "Selecciona una pieza para pesarla")
            return
        if abiertas:
            _aviso(layout, f"{abiertas[0]}: malla abierta, el volumen no sirve → Reparar", 'ERROR')
            return
        if pendientes:
            _aviso(layout, "Midiendo…", 'TIME')
            return
        nombre, densidad = weight.metal(context.scene)
        fila = layout.box().row()
        fila.scale_y = 1.3
        fila.label(text=f"{vol * densidad:.2f} g", icon='FILE_VOLUME')
        fila.label(text=f"{vol:,.0f} mm³".replace(",", "."))
        if len(piezas) > 1:
            _aviso(layout, f"{len(piezas)} piezas, sumadas por separado: si se tocan, Fusionar da el real")


def _register_props():
    Scene = bpy.types.Scene
    # Los parámetros del anillo viven en el OBJETO, no en la escena: cada anillo
    # lleva los suyos y se pueden tener varios vivos a la vez.
    bpy.types.Object.siro_ring = bpy.props.PointerProperty(type=ring.SIRO_PG_ring)
    bpy.types.Object.siro_texto = bpy.props.PointerProperty(type=texto.SIRO_PG_texto)
    bpy.types.Object.siro_gema = bpy.props.PointerProperty(type=gema.SIRO_PG_gema)
    # Posición, rotación y medida con 2 decimales para la tabla de Colocar
    bpy.types.Object.siro_pos = bpy.props.FloatVectorProperty(
        name="Posición", size=3, precision=2, subtype='TRANSLATION', unit='LENGTH', **_espejo("location"))
    bpy.types.Object.siro_rot = bpy.props.FloatVectorProperty(
        name="Rotación", size=3, precision=2, subtype='EULER', unit='ROTATION', **_espejo("rotation_euler"))
    bpy.types.Object.siro_med = bpy.props.FloatVectorProperty(
        name="Medida", size=3, precision=2, subtype='XYZ_LENGTH', unit='LENGTH', **_espejo("dimensions"))
    bpy.types.Scene.siro_lados = bpy.props.IntProperty(
        name="Lados", description="Resolución con que nacen esfera, cilindro, cono y toro (Blender trae 32)",
        default=128, min=8, soft_max=512)
    ajustar = lambda obj, context: forma.rehacer(obj, context)
    bpy.types.Object.siro_forma_modo = bpy.props.EnumProperty(items=forma.MODOS, default='NO')
    bpy.types.Object.siro_forma_lado = bpy.props.EnumProperty(name="Lado", items=forma.LADOS, default='POS_Z',
                                                             update=ajustar)
    bpy.types.Object.siro_forma_punta = bpy.props.FloatProperty(
        name="Punta ×", description="Tamaño del lado opuesto (1 = igual, menos achica, más agranda)",
        default=0.7, min=0.01, soft_max=2.0, update=ajustar)
    bpy.types.Object.siro_forma_radio = bpy.props.FloatProperty(
        name="Radio", description="Radio de la curva. Fundir ensancha esa medida; Suavizar redondea el canto en esa distancia",
        default=0.5, min=0.0, soft_max=5.0, step=5, unit='LENGTH', update=ajustar)
    bpy.types.Object.siro_forma_orig = bpy.props.PointerProperty(type=bpy.types.Mesh)
    bpy.types.Object.siro_forma_firma = bpy.props.StringProperty()
    bpy.types.Object.siro_detalle = bpy.props.FloatProperty(
        name="Detalle", description="×0,5 deja la mitad de las caras, ×4 las cuadruplica. Se ve en vivo; "
                                    "la malla cambia recién al Aplicar",
        default=1.0, min=0.02, max=16.0, soft_min=0.05, soft_max=8.0, step=10,
        update=simplify._al_cambiar_detalle)
    Scene.siro_metal = bpy.props.EnumProperty(
        name="Metal", description="Aleación con la que se calcula el peso",
        items=weight.METALES_ITEMS, default='PLATA_950',
    )
    Scene.siro_cut_modo = bpy.props.EnumProperty(
        name="Modo",
        items=(
            ('PLANO', "Plano", "Corta con un plano"),
            ('FORMA', "Forma", "Corta con una forma dibujada sobre el viewport"),
            ('RELLENAR', "Rellenar", "Rellena hacia abajo hasta el fondo, como Extrudir hacia abajo de 3D Builder"),
        ),
        default='PLANO',
    )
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
    for prop in ("siro_metal", "siro_lados", "siro_cut_modo", "siro_action", "siro_base_z", "siro_resolucion", "siro_keep",
                 "siro_dm_domo", "siro_dm_contraste", "siro_dm_tolerancia", "siro_dm_invertir"):
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)
    for prop in ("siro_ring", "siro_texto", "siro_gema", "siro_detalle", "siro_forma_modo", "siro_forma_lado", "siro_forma_punta",
                 "siro_forma_radio", "siro_forma_orig", "siro_forma_firma", "siro_pos", "siro_rot", "siro_med"):
        if hasattr(bpy.types.Object, prop):
            delattr(bpy.types.Object, prop)
