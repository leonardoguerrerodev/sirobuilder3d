import bpy
from bpy.app.handlers import persistent

GROUP_KEY = "siro_group"


@persistent
def _sync_selection(scene, depsgraph=None):
    """Si se selecciona una pieza agrupada, selecciona el resto de su grupo"""
    selected = bpy.context.selected_objects
    gids = {o[GROUP_KEY] for o in selected if GROUP_KEY in o.keys()}
    if not gids:
        return
    for obj in scene.objects:
        if obj.name.startswith("Siro"):
            continue
        if obj.get(GROUP_KEY) in gids and not obj.select_get():
            try:
                obj.select_set(True)
            except RuntimeError:
                pass  # objeto fuera del view layer


def register_handler():
    if _sync_selection not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_sync_selection)


def unregister_handler():
    if _sync_selection in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_sync_selection)


class SIRO_OT_group(bpy.types.Operator):
    """Agrupa las piezas seleccionadas: se seleccionan y transforman como una sola, sin fusionar las mallas"""
    bl_idname = "siro.group"
    bl_label = "Agrupar"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return len(context.selected_objects) >= 2

    def execute(self, context):
        gid = max((o.get(GROUP_KEY, 0) for o in bpy.data.objects), default=0) + 1
        for obj in context.selected_objects:
            obj[GROUP_KEY] = gid
        self.report({'INFO'}, f"Grupo de {len(context.selected_objects)} piezas")
        return {'FINISHED'}


class SIRO_OT_ungroup(bpy.types.Operator):
    """Deshace el grupo de las piezas seleccionadas"""
    bl_idname = "siro.ungroup"
    bl_label = "Desagrupar"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return any(GROUP_KEY in o.keys() for o in context.selected_objects)

    def execute(self, context):
        gids = {o[GROUP_KEY] for o in context.selected_objects if GROUP_KEY in o.keys()}
        count = 0
        for obj in bpy.data.objects:
            if obj.get(GROUP_KEY) in gids:
                del obj[GROUP_KEY]
                count += 1
        self.report({'INFO'}, f"{count} piezas desagrupadas")
        return {'FINISHED'}


class SIRO_OT_separar(bpy.types.Operator):
    """Separa en piezas sueltas lo que no se toca: cada letra de un texto cortado, cada isla tras Cortar (como Separar de 3D Builder)"""
    bl_idname = "siro.separar"
    bl_label = "Separar"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and any(o.type == 'MESH' for o in context.selected_objects)

    def execute(self, context):
        from . import vivo
        mallas = [o for o in context.selected_objects if o.type == 'MESH']
        for o in context.selected_objects:
            if o.type != 'MESH':
                o.select_set(False)
        for o in mallas:
            vivo.congelar(o)  # un texto o anillo vivo se reconstruiría entero
            if o.data.users > 1:
                o.data = o.data.copy()  # copia enlazada: separarla tocaría las demás
        if context.active_object not in mallas:
            context.view_layer.objects.active = mallas[0]
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.separate(type='LOOSE')
        bpy.ops.object.mode_set(mode='OBJECT')
        piezas = list(context.selected_objects)
        if len(piezas) == len(mallas):
            self.report({'INFO'}, "Ya era una sola pieza: no hay partes que no se toquen")
            return {'FINISHED'}
        for p in piezas:
            if GROUP_KEY in p.keys():
                del p[GROUP_KEY]  # heredado, haría que un clic en una letra las tome todas
        # cada pieza con su origen al centro: Colocar mide y mueve cada una por separado
        bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')
        self.report({'INFO'}, f"{len(piezas)} piezas separadas")
        return {'FINISHED'}
