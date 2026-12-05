"""Ahusar: achica (o agranda) la base de una pieza dejando la cara de arriba igual,
como un tronco de pirámide o un embudo. Toda la pieza, no una cara: cada altura
se escala en proporción a dónde está entre arriba y abajo, así que una pieza con
muchas caras intermedias no se rompe (escalar solo la cara de abajo, sí).

A mano como la S de Blender: mover el mouse cambia el tamaño en vivo, clic
confirma, Esc deja todo como estaba. Los números exactos, en el panel de ajuste
del operador (F9), porque `execute` sabe rehacerlo desde la malla original.
"""

import bpy
import numpy as np

from . import vivo
from .boolean_ops import _apply_pending_modifiers, _make_single_user


def ahusar(co, arriba, abajo):
    """Coordenadas locales (n, 3) ahusadas en Z: la altura más alta se escala por
    `arriba` y la más baja por `abajo`, alrededor del eje central de la pieza"""
    z = co[:, 2]
    z0, z1 = z.min(), z.max()
    t = (z - z0) / max(z1 - z0, 1e-9)
    s = abajo + (arriba - abajo) * t
    cx = (co[:, 0].min() + co[:, 0].max()) / 2.0
    cy = (co[:, 1].min() + co[:, 1].max()) / 2.0
    out = co.copy()
    out[:, 0] = cx + (co[:, 0] - cx) * s
    out[:, 1] = cy + (co[:, 1] - cy) * s
    return out


def _leer(me):
    co = np.empty(len(me.vertices) * 3, np.float64)
    me.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def _escribir(me, co):
    me.vertices.foreach_set("co", co.ravel())
    me.update()


class SIRO_OT_ahusar(bpy.types.Operator):
    """Ahusar (embudo): mueve el mouse para achicar la base y deja la cara de arriba igual. Tab cambia entre abajo y arriba, Shift da precisión, clic confirma, Esc cancela"""
    bl_idname = "siro.ahusar"
    bl_label = "Ahusar"
    bl_options = {'REGISTER', 'UNDO'}

    arriba: bpy.props.FloatProperty(name="Arriba ×", description="Tamaño de la parte de arriba (1 = igual)",
                                    default=1.0, min=0.01, soft_max=3.0)
    abajo: bpy.props.FloatProperty(name="Abajo ×", description="Tamaño de la parte de abajo (1 = igual)",
                                   default=1.0, min=0.01, soft_max=3.0)

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH' and obj.mode == 'OBJECT'

    def _preparar(self, context):
        obj = context.active_object
        _make_single_user(obj)
        _apply_pending_modifiers(context, obj)
        vivo.congelar(obj)  # deja de ser anillo/texto vivo: si no, se rehace y pierde el ahusado
        return obj

    def execute(self, context):
        obj = self._preparar(context)
        _escribir(obj.data, ahusar(_leer(obj.data), self.arriba, self.abajo))
        return {'FINISHED'}

    def invoke(self, context, event):
        obj = self._preparar(context)
        self._obj = obj
        self._orig = _leer(obj.data)
        self.arriba, self.abajo = 1.0, 1.0
        self._cual = "abajo"
        self._x0, self._base = event.mouse_x, 1.0
        self._mostrar(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _mostrar(self, context):
        marca = {"abajo": "", "arriba": ""}
        marca[self._cual] = "▸"
        context.area.header_text_set(
            f"Ahusar  {marca['arriba']}Arriba ×{self.arriba:.2f}   {marca['abajo']}Abajo ×{self.abajo:.2f}"
            "   ·  mouse: tamaño  ·  Tab: arriba/abajo  ·  Shift: fino  ·  clic: listo  ·  Esc: cancelar")

    def _terminar(self, context):
        context.area.header_text_set(None)

    def modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            paso = 0.0008 if event.shift else 0.004  # por píxel
            valor = max(0.01, self._base + (event.mouse_x - self._x0) * paso)
            setattr(self, self._cual, valor)
            _escribir(self._obj.data, ahusar(self._orig, self.arriba, self.abajo))
            self._mostrar(context)
        elif event.type == 'TAB' and event.value == 'PRESS':
            self._cual = "arriba" if self._cual == "abajo" else "abajo"
            self._x0, self._base = event.mouse_x, getattr(self, self._cual)
            self._mostrar(context)
        elif event.type in {'LEFTMOUSE', 'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            self._terminar(context)
            return {'FINISHED'}
        elif event.type in {'RIGHTMOUSE', 'ESC'} and event.value == 'PRESS':
            _escribir(self._obj.data, self._orig)
            self._terminar(context)
            return {'CANCELLED'}
        elif event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE'}:
            return {'PASS_THROUGH'}  # girar la vista mientras se ahúsa
        return {'RUNNING_MODAL'}
