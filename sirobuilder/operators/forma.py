"""Ahusar y Fundir: dos deformaciones de la pieza entera que se ajustan en vivo en
el panel Malla (lado ±X/±Y/±Z, un número, Aplicar o Cancelar).

- **Ahusar:** un lado queda igual y el opuesto se achica (o agranda), como un
  tronco de pirámide. Cada altura se escala en proporción a dónde está entre los
  dos extremos, así una pieza con muchas caras intermedias no se rompe.
- **Fundir:** el lado elegido se ensancha en un cuarto de círculo, igual que el
  pie de las letras (`texto._extruir`): la pared baja curvándose hasta quedar
  tangente a la pieza donde se apoya.

Los ejes son los de la escena, o los de la pieza si «Flechas de la pieza» está
encendido (orientación Local de Blender): lo que muestra el gizmo es lo que usan.

La malla original queda guardada en `Object.siro_forma_orig` hasta Aplicar o
Cancelar; cada cambio se calcula desde ella, nunca sobre lo ya deformado.
"""

import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import vivo
from .boolean_ops import _apply_pending_modifiers, _hornear_escala, _make_single_user

LADOS = [
    ('NEG_X', "−X", "El lado −X"), ('POS_X', "+X", "El lado +X"),
    ('NEG_Y', "−Y", "El lado −Y"), ('POS_Y', "+Y", "El lado +Y"),
    ('NEG_Z', "−Z", "El lado −Z (abajo)"), ('POS_Z', "+Z", "El lado +Z (arriba)"),
]
MODOS = [('NO', "Ninguno", ""), ('AHUSAR', "Ahusar", ""), ('FUNDIR', "Fundir", "")]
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


def fundir(bm, radio, pasos=6):
    """Ensancha el lado de menor Z de `bm` en un cuarto de círculo de radio `radio`.

    A la altura `h` sobre ese lado la pared se corre `f - √(f² - (f - h)²)` por su
    normal en planta: `f` abajo y 0 en `h = f`. Se corta la pared en anillos y se
    corre cada vértice, con inglete topado al doble para que una punta aguda no
    salga disparada (lo mismo que las letras, `texto._normales_borde`). En un
    agujero la normal apunta hacia él: el fundido lo achica, como el metal."""
    zs = [v.co.z for v in bm.verts]
    z0, alto = min(zs), max(zs) - min(zs)
    f = min(radio, alto)
    if f <= 0.0:
        return
    for k in range(1, pasos + 1):
        h = f * k / pasos
        if h >= alto - 1e-6:
            break
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
                               plane_co=(0.0, 0.0, z0 + h), plane_no=(0.0, 0.0, 1.0))
    bm.normal_update()
    corridos = []
    for v in bm.verts:
        h = v.co.z - z0
        if h >= f - 1e-6:
            continue
        normales = {}
        for cara in v.link_faces:
            n = cara.normal.xy
            if n.length > 0.3:  # las tapas (de cara al eje) no dicen hacia dónde ensanchar
                n = n.normalized()
                normales[(round(n.x, 3), round(n.y, 3))] = n
        if not normales:
            continue
        suma = sum(normales.values(), Vector((0.0, 0.0)))
        if suma.length < 1e-6:
            continue
        m = suma.normalized()
        d = f - math.sqrt(max(0.0, f * f - (f - h) * (f - h)))
        corridos.append((v, m * (d / max(0.5, min(n.dot(m) for n in normales.values())))))
    for v, delta in corridos:
        v.co.x += delta.x
        v.co.y += delta.y


def ejes_de_la_pieza(context):
    """«Flechas de la pieza» = orientación Local nativa. Cualquier otra (Global,
    Normal, Vista, Cursor) cuenta como la escena."""
    return context.scene.transform_orientation_slots[0].type == 'LOCAL'


def _base(lado, giro):
    """Rotación 3×3 cuyas columnas son (u, v, d), con d apuntando hacia `lado`.
    `giro` = rotación de la pieza (ejes de la pieza) o identidad (escena)."""
    signo = -1.0 if lado.startswith("NEG") else 1.0
    k = _EJE[lado[-1]]
    a, b = [i for i in range(3) if i != k]
    R = np.empty((3, 3))
    R[:, 0], R[:, 1], R[:, 2] = giro[:, a], giro[:, b], signo * giro[:, k]
    if np.linalg.det(R) < 0:  # un espejo daría vuelta las normales
        R[:, [0, 1]] = R[:, [1, 0]]
    return R


def _leer(me):
    co = np.empty(len(me.vertices) * 3, np.float64)
    me.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def _firma(me):
    """Para saber si otra herramienta tocó la malla a mitad de un ajuste"""
    co = _leer(me)
    return f"{len(co)}:{np.abs(co).sum():.3f}"


def _calcular(obj, context):
    """Rehace la malla de `obj` desde la original, con lo que diga el panel"""
    giro = (np.array(obj.matrix_world.to_quaternion().to_matrix()) if ejes_de_la_pieza(context)
            else np.eye(3))
    M = obj.matrix_world.copy()
    bm = bmesh.new()
    bm.from_mesh(obj.siro_forma_orig)
    if obj.siro_forma_modo == 'FUNDIR':
        # a la base (u, v, h) con h creciendo DESDE el lado elegido hacia adentro
        opuesto = ("POS_" if obj.siro_forma_lado.startswith("NEG") else "NEG_") + obj.siro_forma_lado[-1]
        R = Matrix(_base(opuesto, giro).tolist()).to_4x4()
        bm.transform(R.transposed() @ M)
        fundir(bm, obj.siro_forma_radio)
        bm.transform(M.inverted() @ R)
    bm.to_mesh(obj.data)
    bm.free()
    if obj.siro_forma_modo == 'AHUSAR':
        R = _base(obj.siro_forma_lado, giro)
        mundo = np.array(M)
        W = _leer(obj.data) @ mundo[:3, :3].T + mundo[:3, 3]
        W = ahusar(W @ R, obj.siro_forma_punta) @ R.T
        co = (W - mundo[:3, 3]) @ np.linalg.inv(mundo[:3, :3]).T
        obj.data.vertices.foreach_set("co", co.ravel())
    obj.data.update()
    obj.siro_forma_firma = _firma(obj.data)


def _soltar(obj):
    """Termina el ajuste dejando la malla como está"""
    orig = obj.siro_forma_orig
    obj.siro_forma_modo = 'NO'
    obj.siro_forma_orig = None
    if orig is not None and not orig.users:
        bpy.data.meshes.remove(orig)


def _vigente(obj):
    """Hay un ajuste en curso y nadie más tocó la malla. Si la tocaron (un Restar,
    una receta viva), recalcular desde la original borraría ese trabajo."""
    if obj is None or obj.type != 'MESH' or obj.siro_forma_modo == 'NO' or obj.mode != 'OBJECT':
        return False
    if obj.siro_forma_orig is None or _firma(obj.data) != obj.siro_forma_firma:
        _soltar(obj)
        return False
    return True


def rehacer(obj, context):
    if _vigente(obj):
        _calcular(obj, context)


class SIRO_OT_forma(bpy.types.Operator):
    """Deforma la pieza entera, ajustando en vivo en el panel Malla"""
    bl_idname = "siro.forma"
    bl_label = "Ahusar o fundir"
    bl_options = {'UNDO'}  # sin REGISTER: los ajustes van en el panel, no en F9

    modo: bpy.props.EnumProperty(items=MODOS[1:], default='AHUSAR')

    @classmethod
    def description(cls, context, properties):
        if properties.modo == 'FUNDIR':
            return ("Fundir: el lado elegido se ensancha en curva, como el pie de las letras, para que la pieza "
                    "se funda con la que tiene debajo en vez de chocar a 90°")
        return "Ahusar (embudo): el lado elegido queda igual y el opuesto se achica o agranda"

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH' and obj.mode == 'OBJECT'

    def execute(self, context):
        obj = context.active_object
        if _vigente(obj):
            if obj.siro_forma_modo == self.modo:
                return {'CANCELLED'}
            _soltar(obj)  # pasar a la otra herramienta conserva lo que se ve
        _make_single_user(obj)
        _apply_pending_modifiers(context, obj)
        _hornear_escala(obj)
        context.view_layer.update()
        # con modo NO los update de las perillas no calculan nada
        obj.siro_forma_lado = 'POS_Z' if self.modo == 'AHUSAR' else 'NEG_Z'
        obj.siro_forma_punta = 0.7  # algo visible de entrada: se ve qué lado cambia
        obj.siro_forma_radio = 0.5
        obj.siro_forma_orig = obj.data.copy()
        obj.siro_forma_modo = self.modo
        _calcular(obj, context)
        if context.space_data is not None and context.space_data.type == 'VIEW_3D':
            context.space_data.show_region_ui = True  # desde el menú circular la barra puede estar oculta
        self.report({'INFO'}, "Ajusta en el panel Malla y confirma con Aplicar")
        return {'FINISHED'}


class SIRO_OT_forma_aplicar(bpy.types.Operator):
    """Deja la pieza como se ve"""
    bl_idname = "siro.forma_aplicar"
    bl_label = "Aplicar"
    bl_options = {'UNDO'}

    def execute(self, context):
        obj = context.active_object
        if _vigente(obj):
            _soltar(obj)
            vivo.congelar(obj)  # deja de ser anillo/texto vivo: si no, se rehace y lo pierde
        return {'FINISHED'}


class SIRO_OT_forma_cancelar(bpy.types.Operator):
    """Vuelve a la pieza como estaba"""
    bl_idname = "siro.forma_cancelar"
    bl_label = "Cancelar"
    bl_options = {'UNDO'}

    def execute(self, context):
        obj = context.active_object
        if _vigente(obj):
            bm = bmesh.new()
            bm.from_mesh(obj.siro_forma_orig)
            bm.to_mesh(obj.data)
            bm.free()
            obj.data.update()
            _soltar(obj)
        return {'FINISHED'}
