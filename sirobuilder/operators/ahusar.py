"""Ahusar: un lado de la pieza queda igual y el opuesto se achica (o agranda),
como un tronco de pirámide o un embudo. Toda la pieza, no una cara: cada altura
se escala en proporción a dónde está entre los dos extremos, así que una pieza con
muchas caras intermedias no se rompe (escalar solo una cara, sí).

El lado que queda igual es uno de seis: ±X, ±Y, ±Z. Los ejes son los de la escena,
o los de la pieza si «Flechas de la pieza» está encendido (orientación Local de
Blender): lo que muestra el gizmo es lo que usa Ahusar. Pedido de Leo (8-dic-2026):
con el eje Z propio de la pieza, al girarla o cortarla ahusaba un costado.

A mano como la S de Blender: el mouse cambia el tamaño en vivo, X/Y/Z eligen el
lado (otra vez: el opuesto), clic confirma, Esc deja todo como estaba. Los números
exactos, en el panel de ajuste del operador (F9).
"""

import bpy
import numpy as np

from . import vivo
from .boolean_ops import _apply_pending_modifiers, _make_single_user

LADOS = [
    ('POS_Z', "+Z", "Queda igual el lado +Z (arriba); se achica hacia −Z"),
    ('NEG_Z', "−Z", "Queda igual el lado −Z (abajo); se achica hacia +Z"),
    ('POS_X', "+X", "Queda igual el lado +X; se achica hacia −X"),
    ('NEG_X', "−X", "Queda igual el lado −X; se achica hacia +X"),
    ('POS_Y', "+Y", "Queda igual el lado +Y; se achica hacia −Y"),
    ('NEG_Y', "−Y", "Queda igual el lado −Y; se achica hacia +Y"),
]
_NOMBRE = {i: n for i, n, _d in LADOS}
_EJE = {"X": 0, "Y": 1, "Z": 2}


def ahusar(co, punta):
    """Coordenadas (n, 3) ahusadas a lo largo de su tercera columna: lo más alto
    queda igual y lo más bajo se escala por `punta`, alrededor del eje central"""
    z = co[:, 2]
    z0, z1 = z.min(), z.max()
    t = (z - z0) / max(z1 - z0, 1e-9)
    s = punta + (1.0 - punta) * t
    cx = (co[:, 0].min() + co[:, 0].max()) / 2.0
    cy = (co[:, 1].min() + co[:, 1].max()) / 2.0
    out = co.copy()
    out[:, 0] = cx + (co[:, 0] - cx) * s
    out[:, 1] = cy + (co[:, 1] - cy) * s
    return out


def ejes_de_la_pieza(context):
    """«Flechas de la pieza» = orientación Local nativa. Cualquier otra (Global,
    Normal, Vista, Cursor) cuenta como la escena."""
    return context.scene.transform_orientation_slots[0].type == 'LOCAL'


def _base(lado, giro):
    """Matriz 3×3 cuyas columnas son (u, v, d): d apunta al lado que queda igual.
    `giro` = rotación de la pieza (ejes de la pieza) o identidad (escena)."""
    signo = -1.0 if lado.startswith("NEG") else 1.0
    k = _EJE[lado[-1]]
    otros = [i for i in range(3) if i != k]
    R = np.empty((3, 3))
    R[:, 0], R[:, 1], R[:, 2] = giro[:, otros[0]], giro[:, otros[1]], signo * giro[:, k]
    return R


def ahusar_pieza(obj, co, lado, punta, local):
    """`co`: coordenadas locales de la malla. Se ahúsa en mundo, a lo largo del
    lado elegido, y se devuelve en local."""
    M = np.array(obj.matrix_world)
    giro = np.array(obj.matrix_world.to_quaternion().to_matrix()) if local else np.eye(3)
    R = _base(lado, giro)
    W = co @ M[:3, :3].T + M[:3, 3]
    W = ahusar(W @ R, punta) @ R.T
    return (W - M[:3, 3]) @ np.linalg.inv(M[:3, :3]).T


def _leer(me):
    co = np.empty(len(me.vertices) * 3, np.float64)
    me.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def _escribir(me, co):
    me.vertices.foreach_set("co", co.ravel())
    me.update()


class SIRO_OT_ahusar(bpy.types.Operator):
    """Ahusar (embudo): un lado queda igual y el opuesto se achica con el mouse. X/Y/Z eligen el lado (otra vez: el opuesto); ejes de la escena, o de la pieza con «Flechas de la pieza». Shift: fino · clic: listo · Esc: cancelar"""
    bl_idname = "siro.ahusar"
    bl_label = "Ahusar"
    bl_options = {'REGISTER', 'UNDO'}

    # SKIP_SAVE: el botón empieza siempre en +Z y ×1, no en lo de la última vez
    lado: bpy.props.EnumProperty(name="Queda igual", items=LADOS, default='POS_Z', options={'SKIP_SAVE'})
    punta: bpy.props.FloatProperty(name="Punta ×", description="Tamaño del lado opuesto (1 = igual, menos achica, más agranda)",
                                   default=1.0, min=0.01, soft_max=3.0, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH' and obj.mode == 'OBJECT'

    def draw(self, context):
        layout = self.layout
        layout.row().prop(self, "lado", expand=True)
        layout.prop(self, "punta")
        layout.label(text="Ejes de la pieza" if ejes_de_la_pieza(context) else "Ejes de la escena",
                     icon='ORIENTATION_LOCAL' if ejes_de_la_pieza(context) else 'ORIENTATION_GLOBAL')

    def _preparar(self, context):
        obj = context.active_object
        _make_single_user(obj)
        _apply_pending_modifiers(context, obj)
        vivo.congelar(obj)  # deja de ser anillo/texto vivo: si no, se rehace y pierde el ahusado
        return obj

    def execute(self, context):
        obj = self._preparar(context)
        _escribir(obj.data, ahusar_pieza(obj, _leer(obj.data), self.lado, self.punta, ejes_de_la_pieza(context)))
        return {'FINISHED'}

    def invoke(self, context, event):
        obj = self._preparar(context)
        self._obj = obj
        self._orig = _leer(obj.data)
        self._local = ejes_de_la_pieza(context)
        self._x0, self._base = event.mouse_x, self.punta
        self._aplicar(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _aplicar(self, context):
        _escribir(self._obj.data, ahusar_pieza(self._obj, self._orig, self.lado, self.punta, self._local))
        ejes = "de la pieza" if self._local else "de la escena"
        context.area.header_text_set(
            f"Ahusar  ·  Queda igual: {_NOMBRE[self.lado]} ({ejes})   Punta ×{self.punta:.2f}"
            "   ·  mouse: tamaño  ·  X Y Z: lado (otra vez: el opuesto)  ·  Shift: fino  ·  clic: listo  ·  Esc: cancelar")

    def modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            paso = 0.0008 if event.shift else 0.004  # por píxel
            self.punta = max(0.01, self._base + (event.mouse_x - self._x0) * paso)
            self._aplicar(context)
        elif event.type in _EJE and event.value == 'PRESS':
            mismo = self.lado[-1] == event.type
            self.lado = (("NEG_" if self.lado.startswith("POS") else "POS_") if mismo else "POS_") + event.type
            self._aplicar(context)
        elif event.type in {'LEFTMOUSE', 'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            context.area.header_text_set(None)
            return {'FINISHED'}
        elif event.type in {'RIGHTMOUSE', 'ESC'} and event.value == 'PRESS':
            _escribir(self._obj.data, self._orig)
            context.area.header_text_set(None)
            return {'CANCELLED'}
        elif event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE'}:
            return {'PASS_THROUGH'}  # girar la vista mientras se ahúsa
        return {'RUNNING_MODAL'}
