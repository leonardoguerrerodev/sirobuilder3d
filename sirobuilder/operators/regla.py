"""Regla a tamaño real, para no perder la noción de cuánto mide una pieza.

En pantalla todo se ve del mismo tamaño: un anillo de 2 mm de ancho y uno de 8
se ven iguales con el zoom adecuado. La regla queda al lado de la pieza como
referencia, igual que la regla de acero del banco. 1 unidad = 1 mm.

Marcas cada milímetro, más largas cada 5 y con número cada centímetro. Las marcas
son líneas de 1 píxel (aristas sueltas) y los números un segundo material negro
sobre la cara de arriba. No pesa: `weight` la ignora por su rol.
"""

import bmesh
import bpy

from .gema import ROL
from .texto import _curva_a_bmesh

MARGEN = 1.5  # mm de regla antes del 0 y después de la última marca

# (nombre, color) del cuerpo y de las marcas
_MATERIALES = (
    ("Siro Regla", (0.92, 0.86, 0.62, 1.0)),
    ("Siro Regla marcas", (0.03, 0.03, 0.03, 1.0)),
)


def _material(nombre, color):
    mat = bpy.data.materials.get(nombre)
    if mat is None:
        mat = bpy.data.materials.new(nombre)
        mat.diffuse_color = color  # color en Solid
        mat.use_nodes = True
        bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if bsdf is not None:
            bsdf.inputs["Base Color"].default_value = color
            bsdf.inputs["Roughness"].default_value = 0.6
    return mat


def _caja(bm, x0, y0, z0, x1, y1, z1, mat):
    vs = [bm.verts.new((x, y, z)) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
    for idx in ((0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)):
        bm.faces.new([vs[i] for i in idx]).material_index = mat


def construir(largo, ancho, grosor):
    """bmesh de la regla: el 0 en x = 0, las marcas nacen del canto y = 0."""
    bm = bmesh.new()
    _caja(bm, -MARGEN, 0.0, 0.0, largo + MARGEN, ancho, grosor, 0)
    # Las marcas son aristas sueltas: Blender las dibuja con 1 píxel a cualquier
    # zoom, como las líneas de un gizmo, justo en su milímetro. Con caja de 0,1 mm
    # de ancho se veían gruesas de cerca y se perdían de lejos (Leo, 5-dic-2026).
    # ponytail: solo se ven en el viewport (el render no dibuja aristas); ahí es
    # donde se compara.
    z1 = grosor
    for mm in range(int(largo + 1e-6) + 1):
        cm, medio = mm % 10 == 0, mm % 5 == 0
        alto = ancho * (0.45 if cm else 0.3 if medio else 0.2)
        bm.edges.new((bm.verts.new((mm, 0.0, z1)), bm.verts.new((mm, alto, z1))))
        if cm:
            letra = _curva_a_bmesh(str(mm // 10), None, 1.0)
            if letra.verts:
                k = ancho * 0.22 / 0.7  # alto de una cifra ≈ 0,7 del cuerpo de la fuente
                xs = [v.co.x for v in letra.verts]
                cx = (min(xs) + max(xs)) / 2.0
                mapa = {v: bm.verts.new(((v.co.x - cx) * k + mm, v.co.y * k + ancho * 0.52, z1 + 0.01))
                        for v in letra.verts}
                for f in letra.faces:
                    bm.faces.new([mapa[v] for v in f.verts]).material_index = 1
            letra.free()
    return bm


class SIRO_OT_regla_add(bpy.types.Operator):
    """Agrega una regla a tamaño real (marcas cada mm, número cada cm) para comparar tamaños. Largo, ancho y grosor se cambian en el panel de abajo a la izquierda (F9)"""
    bl_idname = "siro.regla_add"
    bl_label = "Regla"
    bl_options = {'REGISTER', 'UNDO'}

    largo: bpy.props.FloatProperty(name="Largo", description="Largo con marcas, en mm",
                                   default=50.0, min=5.0, max=300.0, unit='LENGTH')
    ancho: bpy.props.FloatProperty(name="Ancho", default=10.0, min=3.0, max=50.0, unit='LENGTH')
    grosor: bpy.props.FloatProperty(name="Grosor", default=0.6, min=0.1, max=5.0, unit='LENGTH')

    def execute(self, context):
        bm = construir(self.largo, self.ancho, self.grosor)
        me = bpy.data.meshes.new("Regla")
        bm.to_mesh(me)
        bm.free()
        for nombre, color in _MATERIALES:
            me.materials.append(_material(nombre, color))
        obj = bpy.data.objects.new("Regla", me)
        obj[ROL] = 'REGLA'
        obj.location = context.scene.cursor.location
        context.collection.objects.link(obj)
        for o in context.selected_objects:
            o.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return {'FINISHED'}
