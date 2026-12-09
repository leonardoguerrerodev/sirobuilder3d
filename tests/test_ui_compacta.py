"""SiroBuilder: alto de la barra lateral en cada situación real, con tope.

Dibuja cada panel con un layout FALSO que suma alturas con las medidas de Blender
a escala 1 (fila 20 px, cabecera de panel 26, caja +10, botón grande = fila × su
scale_y) y comprueba, además, que cada perilla que un panel dibuja exista de verdad
en su dato (un nombre mal escrito en Blender solo deja un aviso en la consola).

    blender -b --factory-startup --python tests/test_ui_compacta.py
    SIRO_UI_TODO_ABIERTO=1 ...   # además mide con todos los paneles y pliegues abiertos (solo informa)

Sale con 1 si un panel falla al dibujarse, dibuja una perilla que no existe o una
situación pasa su tope (TOPES). La barra de Leo mide 1111 px de alto (5-dic-2026).
"""

import os
import sys
import traceback
import types

import bpy

RAIZ = os.environ.get("SIRO_REPO", os.getcwd())
sys.path.insert(0, RAIZ)

FILA, CAJA, SEP, CABECERA = 20, 10, 8, 26

# Tope de alto (px) con los paneles y pliegues como vienen por defecto.
TOPES = {  # revisión de UX v0.36.0 (6-dic-2026): lo medido + ~20 px
    "Nada seleccionado": 160,
    "Pieza común": 340,
    "Cortar por forma abierto": 430,
    "Anillo con sello": 716,  # v0.37.0: +26 de la fila «Punzón» (cerrado, interruptor en la cabecera)
    "Texto recto": 540,
    "Texto en el borde de una pieza": 600,
    "Texto en la banda del anillo": 560,
    "Texto en el canto": 580,
    "Gema con garras": 710,
    "Gema con bisel": 670,
    "Relieve sin aplicar": 440,
}

FALLOS = []


class _Op:
    """Lo que devuelve `operator()`: acepta cualquier propiedad"""
    def __setattr__(self, k, v):
        pass


class L:
    """Layout falso: guarda la estructura y calcula su alto."""

    abrir_todo = False

    def __init__(self, kind="col", cols=1):
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "cols", cols)
        object.__setattr__(self, "hijos", [])
        object.__setattr__(self, "scale_y", 1.0)

    def __setattr__(self, k, v):
        object.__setattr__(self, k, v)

    def _hijo(self, kind, cols=1):
        h = L(kind, cols)
        self.hijos.append(h)
        return h

    def column(self, **k):
        return self._hijo("col")

    def row(self, **k):
        return self._hijo("row")

    def box(self):
        return self._hijo("box")

    def split(self, **k):
        return self._hijo("row")

    def grid_flow(self, columns=1, **k):
        return self._hijo("grid", max(1, columns))

    def panel(self, idname, default_closed=False):
        """Pliegue de Blender 4.1+: (cabecera, cuerpo o None si está plegado)"""
        cab = self._hijo("row")
        cuerpo = self._hijo("col") if (L.abrir_todo or not default_closed) else None
        return cab, cuerpo

    def _hoja(self):
        self.hijos.append(("hoja",))
        return _Op()

    def prop(self, data, prop, text=None, expand=False, **k):
        rna = data.bl_rna.properties.get(prop)
        if rna is None:
            FALLOS.append(f"perilla inexistente: {type(data).__name__}.{prop}")
            return self._hoja()
        if expand and self.kind == "col" and rna.type == 'ENUM':
            for _ in rna.enum_items:
                self._hoja()
            return None
        return self._hoja()

    def template_ID(self, data, prop, **k):
        return self.prop(data, prop)

    def operator(self, idname, **k):
        grupo, op = idname.split(".")
        if not hasattr(getattr(bpy.ops, grupo), op):
            FALLOS.append(f"operador inexistente: {idname}")
        return self._hoja()

    def operator_menu_enum(self, idname, prop, **k):
        """Lista que actúa al elegir: el operador y su enum tienen que existir"""
        self.operator(idname)
        grupo, op = idname.split(".")
        f = getattr(getattr(bpy.ops, grupo), op, None)
        if f is not None and prop not in f.get_rna_type().properties:
            FALLOS.append(f"enum inexistente: {idname}.{prop}")
        return None

    def menu(self, idname, **k):
        if not hasattr(bpy.types, idname):
            FALLOS.append(f"menú inexistente: {idname}")
        self._hoja()

    def label(self, **k):
        return self._hoja()

    def separator(self, **k):
        self.hijos.append(("sep",))

    def context_pointer_set(self, *a):
        pass

    def alto(self):
        hs = []
        for h in self.hijos:
            if isinstance(h, L):
                hs.append(h.alto())
            else:
                hs.append(SEP if h[0] == "sep" else FILA)
        if self.kind == "row":
            a = max(hs, default=0)
        elif self.kind == "grid":
            a = sum(hs[i] for i in range(0, len(hs), self.cols))
        else:
            a = sum(hs)
        if self.kind == "box":
            a += CAJA
        return a * self.scale_y


def main():
    import sirobuilder
    sirobuilder.register()
    from sirobuilder.operators import depthmap_relief
    from sirobuilder.ui import panels as P

    # Los botones reales tocan el RNA de los operadores, que el layout falso no tiene.
    P._boton = lambda layout, idname, **kw: layout.operator(idname, **kw)
    P.poner = lambda *a, **k: None

    paneles = [c for c in sirobuilder._classes if isinstance(c, type) and issubclass(c, bpy.types.Panel)]

    def falso(c):
        """Instancia de mentira: los métodos y atributos de clase del panel (tipo,
        bl_glifo, helpers `_col`…) sobre un layout falso."""
        f = types.SimpleNamespace()
        for k in reversed(c.__mro__):
            if k.__module__.startswith("bpy"):
                continue
            for n, v in vars(k).items():
                if n.startswith("__"):
                    continue
                if isinstance(v, classmethod):
                    setattr(f, n, types.MethodType(v.__func__, c))
                elif isinstance(v, types.FunctionType):
                    setattr(f, n, types.MethodType(v, f))
                else:
                    setattr(f, n, v)
        f.layout = L()
        return f

    def medir(nombre, con_tope=True, abrir=()):
        ctx = bpy.context
        print(f"\n=== {nombre} ===")
        estado, total = {}, 0
        for c in paneles:
            try:
                if hasattr(c, "poll") and not c.poll(ctx):
                    continue
            except Exception:
                FALLOS.append(f"{nombre}: poll de {c.__name__}")
                traceback.print_exc()
                continue
            padre = getattr(c, "bl_parent_id", None)
            if padre and estado.get(padre, "oculto") != "abierto":
                continue
            opciones = getattr(c, "bl_options", set())
            cerrado = "DEFAULT_CLOSED" in opciones and not L.abrir_todo and c.__name__ not in abrir
            estado[c.__name__] = "cerrado" if cerrado else "abierto"
            alto = 0 if "HIDE_HEADER" in opciones else CABECERA
            for cabecera in ("draw_header", "draw_header_preset"):
                if hasattr(c, cabecera):
                    try:
                        getattr(c, cabecera)(falso(c), ctx)
                    except Exception:
                        FALLOS.append(f"{nombre}: {cabecera} de {c.__name__}")
                        traceback.print_exc()
            if not cerrado:
                f = falso(c)
                try:
                    c.draw(f, ctx)
                except Exception:
                    FALLOS.append(f"{nombre}: draw de {c.__name__}")
                    traceback.print_exc()
                    continue
                alto += f.layout.alto()
            total += alto
            sangria = "    " if padre else "  "
            print(f"{sangria}{c.bl_label:<26} {'(cerrado)' if cerrado else '':<10} {alto:>5.0f} px")
        tope = TOPES.get(nombre)
        ok = not con_tope or tope is None or total <= tope
        print(f"  TOTAL {total:.0f} px" + (f"  (tope {tope}) {'OK' if ok else 'PASA EL TOPE'}" if con_tope and tope else ""))
        if not ok:
            FALLOS.append(f"{nombre}: {total:.0f} px > {tope}")

    def sel(*objs, activo=None):
        for o in list(bpy.context.selected_objects):
            o.select_set(False)
        for o in objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = activo or (objs[0] if objs else None)

    def escenarios(con_tope):
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        sel()
        medir("Nada seleccionado", con_tope)
        bpy.ops.mesh.primitive_cube_add(size=10)
        cubo = bpy.context.active_object
        sel(cubo)
        medir("Pieza común", con_tope)
        bpy.context.scene.siro_cut_modo = 'FORMA'
        medir("Cortar por forma abierto", con_tope, abrir={"SIRO_PT_cut"})
        bpy.context.scene.siro_cut_modo = 'PLANO'
        for modo in ('AHUSAR', 'FUNDIR'):  # el panel Malla con un ajuste abierto
            bpy.ops.siro.forma(modo=modo)
            medir(f"Malla: {modo.lower()} en curso", con_tope, abrir={"SIRO_PT_mesh"})
            bpy.ops.siro.forma_cancelar()
        sel()
        bpy.ops.siro.ring_add()
        anillo = bpy.context.active_object
        anillo.siro_ring.top = 'OVALO'
        medir("Anillo con sello", con_tope)
        sel()
        bpy.ops.siro.texto_add()
        medir("Texto recto", con_tope)
        sel(cubo)
        bpy.ops.siro.texto_add()
        medir("Texto en el borde de una pieza", con_tope)
        sel(anillo)
        bpy.ops.siro.texto_add()
        medir("Texto en la banda del anillo", con_tope)
        sel(cubo)
        bpy.ops.siro.texto_add()
        bpy.context.active_object.siro_texto.lugar = 'CANTO'
        medir("Texto en el canto", con_tope)
        sel()
        bpy.ops.siro.gema_add()
        g = bpy.context.active_object
        medir("Gema con garras", con_tope)
        g.siro_gema.engaste = 'BISEL'
        medir("Gema con bisel", con_tope)
        bpy.ops.mesh.primitive_cube_add(size=10)
        relieve = bpy.context.active_object
        relieve.modifiers.new(depthmap_relief.DISP_MOD, 'DISPLACE')
        sel(relieve)
        medir("Relieve sin aplicar", con_tope)

    escenarios(con_tope=True)
    if os.environ.get("SIRO_UI_TODO_ABIERTO"):
        print("\n\n######## Con todos los paneles y pliegues abiertos (solo informa)")
        L.abrir_todo = True
        escenarios(con_tope=False)


try:
    main()
except Exception:
    traceback.print_exc()
    FALLOS.append("excepción")

print("\nRESULTADO:", "TODO OK" if not FALLOS else f"{len(FALLOS)} FALLAS: {FALLOS}")
sys.exit(1 if FALLOS else 0)
