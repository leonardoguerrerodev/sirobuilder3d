"""blender -b --factory-startup -P tests/test_suavizar.py"""
import os
import sys

import bmesh
import bpy
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sirobuilder

sirobuilder.register()


def estado(me):
    bm = bmesh.new()
    bm.from_mesh(me)
    abiertas = sum(not e.is_manifold for e in bm.edges)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.faces.ensure_lookup_table()
    arbol = BVHTree.FromBMesh(bm, epsilon=0.0)
    cruces = sum(1 for i, j in arbol.overlap(arbol) if i < j and not set(bm.faces[i].verts) & set(bm.faces[j].verts))
    vol = bm.calc_volume()
    bm.free()
    return abiertas, cruces, vol


curva = bpy.data.curves.new("t", 'FONT')
curva.body, curva.size, curva.extrude = "ODONTOLOGA Gs&8", 4.0, 0.5
tmp = bpy.data.objects.new("t", curva)
bpy.context.collection.objects.link(tmp)
me = bpy.data.meshes.new_from_object(tmp.evaluated_get(bpy.context.evaluated_depsgraph_get()))
bm = bmesh.new()
bm.from_mesh(me)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
bm.to_mesh(me)
bm.free()
bpy.data.objects.remove(tmp)
obj = bpy.data.objects.new("letras", me)
bpy.context.collection.objects.link(obj)
bpy.context.view_layer.objects.active = obj
obj.select_set(True)

original = estado(obj.data)
assert original[:2] == (0, 0), original
assert bpy.ops.siro.forma(modo='SUAVIZAR') == {'FINISHED'}
for lado in ('POS_Z', 'NEG_Z'):
    for radio in (0.1, 0.2, 0.4):
        obj.siro_forma_lado, obj.siro_forma_radio = lado, radio
        abiertas, cruces, vol = estado(obj.data)
        print("suavizar", lado, radio, abiertas, cruces, round(vol, 2))
        assert (abiertas, cruces) == (0, 0) and 0.7 * original[2] < vol < 1.05 * original[2]
bpy.ops.siro.forma_cancelar()
assert abs(estado(obj.data)[2] - original[2]) < 1e-3

# texto de SiroBuilder sobre una placa, en «Solo malla»: trae los lados partidos
bpy.data.objects.remove(obj)
bpy.ops.mesh.primitive_cube_add(size=1)
bpy.context.object.scale = (30, 10, 2)
bpy.ops.object.transform_apply(scale=True)
bpy.ops.siro.texto_add()
bpy.ops.siro.texto_malla()
txt = bpy.context.object
bpy.ops.siro.forma(modo='SUAVIZAR')
for radio in (0.05, 0.1):
    txt.siro_forma_radio = radio
    print("suavizar texto", radio, estado(txt.data)[:2])
    abiertas, cruces = estado(txt.data)[:2]
    assert abiertas == 0 and cruces <= 2

# forma cualquiera: una cúpula cortada, con la cara plana hacia -Y y el resto curvo
bpy.data.objects.remove(txt)
bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=5)
bola = bpy.context.object
bm = bmesh.new()
bm.from_mesh(bola.data)
corte = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, -2, 0),
                               plane_no=(0, -1, 0), clear_outer=True)
bmesh.ops.holes_fill(bm, edges=bm.edges[:])
bm.to_mesh(bola.data)
bm.free()
antes = estado(bola.data)
bpy.ops.siro.forma(modo='SUAVIZAR')
bola.siro_forma_lado, bola.siro_forma_radio = 'NEG_Y', 0.5
despues = estado(bola.data)
print("suavizar cupula", despues, bola["siro_forma_cantos"])
assert despues[:2] == (0, 0) and bola["siro_forma_cantos"] > 0 and 0.95 * antes[2] < despues[2] < antes[2]
bola.siro_forma_lado = 'POS_X'
assert bola["siro_forma_cantos"] == 0 and abs(estado(bola.data)[2] - antes[2]) < 1e-3
print("OK")
