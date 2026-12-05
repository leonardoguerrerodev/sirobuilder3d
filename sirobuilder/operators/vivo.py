"""Ciclo de vida del bloqueo de escala: una sola regla.

Un anillo vivo o un texto vivo tienen la escala bloqueada MIENTRAS sean
paramétricos: su talla o el alto de letra es una medida absoluta, y escalar el
objeto la desmiente. Cuando dejan de serlo —Aplicar a malla, booleano, corte,
espejo, reparar, simplificar, rellenar— el bloqueo se suelta.

Nadie más toca `lock_scale`: todo pasa por `bloquear_escala` y `congelar`. Así no
hay camino que se olvide de soltar el bloqueo, que era lo que lo dejaba pegado
en los cortes, las copias y los textos.
"""

import bpy

# Marca en el objeto: "este bloqueo lo puso el addon". Sirve para no soltar nunca
# un bloqueo que puso el usuario a mano sobre una pieza que no es paramétrica.
LOCK_KEY = "siro_lock"


def es_vivo(obj):
    """Anillo o texto paramétrico: lo que hoy se reconstruye al mover una perilla."""
    r = getattr(obj, "siro_ring", None)
    t = getattr(obj, "siro_texto", None)
    g = getattr(obj, "siro_gema", None)
    return bool((r is not None and r.activo) or (t is not None and t.activo)
                or (g is not None and g.activo))


def bloquear_escala(obj):
    """Escala a 1 y bloqueada. Idempotente: no escribe si ya está así, porque esto
    corre en cada reconstrucción (y desde un handler del depsgraph)."""
    if tuple(obj.scale) != (1.0, 1.0, 1.0):
        obj.scale = (1.0, 1.0, 1.0)
    if not all(obj.lock_scale):
        obj.lock_scale = (True, True, True)
    if not obj.get(LOCK_KEY):
        obj[LOCK_KEY] = True


def liberar_escala(obj, forzar=False):
    """Suelta el bloqueo si lo puso el addon (o si se fuerza)."""
    if forzar or obj.get(LOCK_KEY):
        obj.lock_scale = (False, False, False)
    if LOCK_KEY in obj.keys():
        del obj[LOCK_KEY]


def congelar(obj):
    """La pieza deja de ser paramétrica: apaga anillo/texto vivo y suelta la escala.

    Si estaba viva, el bloqueo era nuestro seguro (también en .blend viejos, que
    no traen la marca): se suelta sí o sí. Si no lo estaba, solo se suelta lo que
    el addon marcó, y el bloqueo manual del usuario no se toca."""
    if obj is None:
        return
    estaba_viva = False
    r = getattr(obj, "siro_ring", None)
    if r is not None and r.activo:
        r.activo = False
        estaba_viva = True
    t = getattr(obj, "siro_texto", None)
    if t is not None and t.activo:
        t.activo = False
        estaba_viva = True
    g = getattr(obj, "siro_gema", None)
    if g is not None and g.activo:
        g.activo = False
        estaba_viva = True
    liberar_escala(obj, forzar=estaba_viva)


class SIRO_OT_unlock_scale(bpy.types.Operator):
    """Suelta el bloqueo de escala de las piezas seleccionadas que ya no son anillo ni texto vivo (limpia bloqueos que quedaron pegados)"""
    bl_idname = "siro.unlock_scale"
    bl_label = "Soltar bloqueo"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return any(any(o.lock_scale) and not es_vivo(o) for o in context.selected_objects)

    def execute(self, context):
        sueltas, vivas = 0, 0
        for o in context.selected_objects:
            if es_vivo(o):
                vivas += 1
            elif any(o.lock_scale) or LOCK_KEY in o.keys():
                liberar_escala(o, forzar=True)
                sueltas += 1
        msg = f"{sueltas} piezas con la escala libre"
        if vivas:
            msg += f" · {vivas} siguen vivas (anillo/texto): aplícalas a malla para soltarlas"
        self.report({'INFO'} if sueltas else {'WARNING'}, msg)
        return {'FINISHED'}
