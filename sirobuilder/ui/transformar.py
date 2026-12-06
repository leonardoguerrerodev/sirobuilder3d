"""Barra Mover · Rotar · Escalar de Colocar y la lectura en vivo de lo que se hace.

Los tres botones son las herramientas nativas de Blender (las de la barra de la
izquierda, con su gizmo y sus iconos): otro clic vuelve a la de seleccionar.

La lectura («X = 12.30 mm») no la entrega Blender: un G/R/S en curso escribe su
valor en el operador recién al terminar. Así que se mide. Durante el arrastre
Blender avisa NC_OBJECT|ND_TRANSFORM y la barra lateral se redibuja en cada paso;
el header de Colocar aprovecha eso:
- sin transformación en curso, guarda la matriz de la pieza activa como base;
- con una en curso (G, R, S o el gizmo), lee la diferencia contra esa base;
- al terminar deja la lectura final, apagada, hasta cambiar de pieza. Si se
  canceló, la pieza volvió a la base y la lectura queda vacía.
Todo es estado de Python, nada de RNA: el draw no escribe (ver panels.poner).
"""

import math

from bl_ui.space_toolsystem_common import ToolSelectPanelHelper

# (herramienta, texto, icono nativo de la barra de herramientas)
HERRAMIENTAS = (
    ("builtin.move", "Mover", "ops.transform.translate"),
    ("builtin.rotate", "Rotar", "ops.transform.rotate"),
    ("builtin.scale", "Escalar", "ops.transform.resize"),
)
_SELECCIONAR = "builtin.select_box"

_TIPO = {
    "TRANSFORM_OT_translate": 'MOVER',
    "TRANSFORM_OT_rotate": 'ROTAR',
    "TRANSFORM_OT_trackball": 'ROTAR',  # R R
    "TRANSFORM_OT_resize": 'ESCALAR',
}

# Bajo esto no se muestra: es lo que se redondea a 0.00
_MIN = {'MOVER': 0.005, 'ROTAR': 0.005, 'ESCALAR': 0.0005}

_estado = {"obj": None, "base": None, "tipo": None, "partes": ()}


def _icono_nativo(handle):
    try:
        return ToolSelectPanelHelper._icon_value_from_icon_handle(handle)
    except Exception:  # API privada de bl_ui: si un día cambia, botón sin icono
        return 0


def dibujar_barra(layout, context, solo_icono=False):
    """Mover · Rotar · Escalar, hundido el que está puesto"""
    ws = context.workspace
    tool = ws.tools.from_space_view3d_mode(context.mode, create=False) if ws else None
    actual = tool.idname if tool is not None else ""
    fila = layout.row(align=True)
    for ident, texto, icono in HERRAMIENTAS:
        puesta = actual == ident
        fila.operator("wm.tool_set_by_id", text="" if solo_icono else texto, icon_value=_icono_nativo(icono),
                      depress=puesta).name = _SELECCIONAR if puesta else ident


def en_curso(window):
    """'MOVER', 'ROTAR', 'ESCALAR' o None según la transformación modal activa"""
    for op in getattr(window, "modal_operators", ()):
        tipo = _TIPO.get(op.bl_idname)
        if tipo:
            return tipo
    return None


def medir(tipo, base, ahora, local=False):
    """[(eje o None, valor, unidad)] de lo hecho entre dos `matrix_world`.

    `local`: con «Flechas de la pieza» los ejes son los de la pieza, como el gizmo.
    La escala siempre va en los ejes de la pieza (así la guarda Blender)."""
    minimo = _MIN[tipo]
    giro = base.to_quaternion()
    if tipo == 'MOVER':
        d = ahora.translation - base.translation
        if local:
            d = giro.inverted() @ d
        return [(e, v, " mm") for e, v in zip("XYZ", d) if abs(v) >= minimo]
    if tipo == 'ROTAR':
        eje, ang = (ahora.to_quaternion() @ giro.inverted()).to_axis_angle()
        if ang > math.pi:  # el mismo giro por el lado corto
            ang, eje = 2 * math.pi - ang, -eje
        grados = math.degrees(ang)
        if grados < minimo:
            return []
        if local:
            eje = giro.inverted() @ eje
        i = max(range(3), key=lambda k: abs(eje[k]))
        if abs(eje[i]) > 0.999:  # en torno a X, Y o Z: con signo, como el gizmo
            return [("XYZ"[i], math.copysign(grados, eje[i]), "°")]
        return [(None, grados, "°")]  # giro libre (trackball)
    s0, s1 = base.to_scale(), ahora.to_scale()
    return [(e, b / a, "×") for e, a, b in zip("XYZ", s0, s1) if a and abs(b / a - 1.0) >= minimo]


def _texto(valor, unidad, solo):
    """«= 12.30 mm» si es un solo eje; varios van cortos («12.30») para caber"""
    if unidad == "×":
        num = f"×{valor:.3f}"
    else:
        num = f"{valor:.2f}" + (unidad if solo else "")
    return f"= {num}" if solo else num


def dibujar_lectura(layout, context, icono, local):
    """La lectura en el header de Colocar. `icono(eje)` da la letra de color"""
    obj = context.active_object
    if obj is None:
        return
    tipo = en_curso(context.window)
    misma = _estado["obj"] == obj.name and _estado["base"] is not None
    if tipo is None:
        if _estado["tipo"] is not None and misma:
            # recién terminó: la final, contra la base de antes (vacía si se canceló)
            _estado["partes"] = medir(_estado["tipo"], _estado["base"], obj.matrix_world, local)
        elif not misma:
            _estado["partes"] = ()
        _estado.update(obj=obj.name, base=obj.matrix_world.copy(), tipo=None)
    elif misma:
        _estado["tipo"] = tipo
        _estado["partes"] = medir(tipo, _estado["base"], obj.matrix_world, local)
    partes = _estado["partes"]
    if not partes:
        return
    fila = layout.row(align=True)
    fila.active = tipo is not None  # la de recién terminada, apagada
    for eje, valor, unidad in partes:
        texto = _texto(valor, unidad, len(partes) == 1)
        letra = icono(eje) if eje else 0
        if letra:  # la letra de color del eje (Blender no tiñe texto)
            fila.label(text=texto, icon_value=letra)
        elif eje:  # sin iconos cargados: la letra en blanco
            fila.label(text=f"{eje} {texto}")
        else:
            fila.label(text=texto, icon='DRIVER_ROTATIONAL_DIFFERENCE')
