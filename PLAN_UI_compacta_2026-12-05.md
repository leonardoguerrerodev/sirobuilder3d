# Plan: UI compacta e intuitiva de SiroBuilder (v0.32.0)

## Objetivo
Que la barra lateral quepa en la pantalla de Leo (1111 px de alto, escala 1,0) con cualquier pieza en edición, mostrando primero lo que se está editando y dejando plegado lo que se toca poco, sin cambiar ninguna función ni dato guardado.

## Alcance
**Incluye:** `sirobuilder/ui/panels.py` (todos los paneles), `sirobuilder/__init__.py` (orden y lista de clases), `sirobuilder/operators/texto.py` (solo: perilla virtual `donde` y la etiqueta corta del contorno), versión del manifiesto, README, nota del vault y memoria.
**No incluye:** operadores y su comportamiento, menú circular (`ui/pie.py`), geometría, datos guardados, atajos, íconos propios nuevos, tooltips fuera de los listados.

## Entorno
- Blender 5.2.2 LTS en `/usr/bin/blender` — VERIFICADO (`blender --version`, 5-dic-2026). Manifiesto: `blender_version_min = "4.2.0"`.
- `UILayout.panel(idname, default_closed)` → (cabecera, cuerpo o None) — VERIFICADO (RNA de 5.2: parámetros `idname`, `default_closed`, salidas `layout_header`, `layout_body`).
- `Panel.bl_options` admite `HIDE_HEADER`; existe `Panel.draw_header_preset` — VERIFICADO (RNA de 5.2).
- Íconos usados: `IPO_LINEAR MESH_CIRCLE MESH_CAPSULE CURVE_BEZCURVE MOD_OUTLINE MESH_TORUS MESH_CYLINDER MOD_MIRROR FILE_REFRESH LOCKED FONT_DATA MESH_ICOSPHERE IMAGE_DATA MOD_SHRINKWRAP DRIVER_DISTANCE` — VERIFICADO (enum de íconos de `UILayout.prop` en 5.2).
- `EnumProperty` con `get`/`set` + `update`: el `update` corre después del `set` y los separadores `None` con números explícitos funcionan — VERIFICADO (experimento headless en 5.2, 5-dic-2026).
- El orden de registro de los paneles es el orden en que se dibujan — VERIFICADO (comentario en `sirobuilder/__init__.py`, sobre los paneles de `_classes`).
- La barra lateral de Leo mide 1111 px de alto a escala 1,0 — VERIFICADO (lectura en vivo por MCP, 5-dic-2026).

## Invariantes
1. Ningún `bl_idname` de operador cambia; `ui/pie.py` no se toca; `_boton`, `poner`, `_aceptar`, `_cancelar`, `_aviso` conservan su firma → paso 15 (suites).
2. Ninguna propiedad guardada se borra ni se renombra: los .blend abren igual. `donde` no se guarda (get/set) → paso 1 y 15.
3. `panels.PRIMITIVAS` queda igual (lo usa `tests/test_ring_texto.py:564`) → paso 15.
4. `texto._Contorno.describir()` devuelve lo mismo (lo comprueba `tests/test_texto_borde.py`) → paso 15.
5. Ningún `draw`, `draw_header` ni `draw_header_preset` escribe datos (bucle de redibujado, ver `panels.poner`). Solo se permite `poner(op, …)` sobre botones, como hoy → revisión en cada paso y paso 15.
6. Los mensajes de error y de flujo se quedan: `aviso_huella`, avisos del texto (`texto._info[...]["avisos"]`), SVG faltante, malla abierta en Peso, y las guías de Cortar → paso 15 (medidor sin «draw de»).

## Decisiones tomadas
- **Orden de secciones:** Vista y ayudas → Pieza en edición (con sus subpaneles) → Crear → Colocar → Cortar y rellenar → Malla → Peso. (Antes Crear iba antes que la edición. Motivo: lo que se está editando, arriba.)
- **Vista y ayudas sin cabecera** (`HIDE_HEADER`): queda solo la fila de íconos. Motivo: 26 px menos, y es una barra de interruptores.
- **Botones a 1,5× (`BOTON`) solo en acciones principales:** las filas de `_aceptar`/`_cancelar`, la fila de íconos de Vista y los botones de entrada de Cortar (`siro.add_cut_plane`, `siro.extrude_plane`). Todo lo demás queda a 1,0 (sin `scale_y`). Motivo: el tamaño grande marca qué es lo importante.
- **Pliegues con `layout.panel`** (cerrados por defecto, Blender recuerda el estado) para lo fino: `siro_crear_formas`, `siro_texto_mas`, `siro_talla_mas`, `siro_cabeza_mas`. Motivo: es lo nativo de Blender desde 4.1.
- **Perillas hermanas de a dos por fila** con el helper `_par` (fila sin split, el nombre dentro del campo). Pares: Largo|Ancho del óvalo; Margen|Posición; Altura|Posición del canto; Ancho|Grosor de la banda; Largo|Ancho del top; Marco|Pared; Garras|Grosor; Sobre|Bajo del engaste; Despeje|Holgura del asiento. El resto, una por fila con split. Alternativa: todo apilado. Motivo: compacto sin cortar nombres; si a Leo no le resulta claro, se cambia solo `_par` (paso 17).
- **Un solo «Dónde» en el texto:** perilla virtual `donde` (get/set sobre `lugar` + `trayectoria`) con 8 opciones, íconos y separadores. Motivo: un concepto en vez de dos. Sin migración.
- **Avisos que pasan a tooltip o desaparecen:** «Anillo · escala bloqueada», «Texto · escala bloqueada», «Relieve sin aplicar», «Pieza viva: mide en…» (Colocar), «Medida de la piedra…» (la descripción de `largo`/`ancho` ya lo dice: VERIFICADO en `gema.py`), «La pieza activa recibe el resultado» (el docstring de `SIRO_OT_boolean` ya lo dice: VERIFICADO), la etiqueta «Generadores» y los cinco títulos de Malla. El bloqueo de escala se ve como candado en el título «Medida» de Colocar. El «⌀ interior» de la talla pasa de caja a etiqueta.
- **Texto:** los tres subpaneles (Texto, Ubicación, Relieve o grabado) quedan en uno: «Texto». Lo fino va en el pliegue «Más opciones»: Espaciado o Repartir/Abarca, Fundido, Cara (solo Borde) y Detalle.
- **Anillo:** se borra el subpanel «Calidad» (`segmentos` va al pliegue de Talla). «Cabeza» deja de nacer cerrado. Lo fino de cada uno va a su pliegue «Más».
- **Gema:** «Medida» se une a «Piedra»; el campo `pieza` pasa de Engaste a Asiento (Engastar lo llena solo); «Asiento en la pieza» nace cerrado (su casilla queda en la cabecera).
- **Relieve:** «Profundidad» va antes que «Mapa de alturas», y este nace cerrado.
- **Peso:** nace cerrado y la lectura (gramos) va a la derecha de su cabecera (`draw_header_preset`), siempre visible. Adentro queda el metal y el detalle.
- **Crear:** «Formas» es un pliegue cerrado con las 7 formas y «Lados de las curvas». Siempre visibles: fila [Anillo][Texto][Gema] y fila «Relieve» [Imagen][Pieza 3D].
- **Versión:** 0.31.0 → 0.32.0.

## Preguntas abiertas
Ninguna que bloquee: las decisiones son las recomendadas que Leo aprobó el 5-dic-2026 («uso tus recomendaciones», «compactar lo innecesario», «lo intuitivo»). El juicio visual final es el paso 17 (HUMANO).

## Supuestos globales
S1–S4 son visuales: solo se comprueban mirando la barra real (paso 17). Por eso los pasos 3, 6 y 13 corren antes de confirmarlos; cada uno es reversible y su alternativa ya está escrita.
- SUPUESTO S1: un panel con `HIDE_HEADER` que Leo tenía plegado no queda plegado e inaccesible → se verifica en el paso 17. Si queda oculto: renombrar la clase `SIRO_PT_main` → `SIRO_PT_vista` en `panels.py` y en `__init__.py` (el estado guardado va por nombre de clase) y repetir el paso 15.
- SUPUESTO S2: los pliegues `layout.panel` recuerdan si se dejaron abiertos → paso 17. Si no, no hay consecuencia funcional.
- SUPUESTO S3: los pares de `_par` se leen sin cortar el nombre al ancho de barra de Leo → paso 17. Si se cortan: `_par` dibuja las dos perillas apiladas en una columna con split (solo cambia el helper).
- SUPUESTO S4: `draw_header_preset` dibuja a la derecha de la cabecera → paso 17. Si no se ve: la lectura vuelve como primera fila del cuerpo de Peso y Peso deja de nacer cerrado.

## Pasos

**Comando de verificación por paso (V):**
```
cd '/run/media/xaski/7c0ba586-7758-4419-b3de-f524b9c9a1fb/!GitHub/!Obsedium/!SiroBuilder(Blender)'
python3 -m py_compile sirobuilder/ui/panels.py sirobuilder/operators/texto.py sirobuilder/__init__.py && \
timeout 300 blender -b --factory-startup --python tests/test_ui_compacta.py 2>&1 | grep -E "inexistente|draw de|poll de|header|excepción|Traceback"
```
Esperado: `py_compile` sin salida y el `grep` **sin salida** (los topes de alto pueden fallar hasta el paso 15).

### Paso 0 — Línea base y respaldo
- Depende de: nada.
- Cambio: copiar `sirobuilder/ui/panels.py`, `sirobuilder/operators/texto.py` y `sirobuilder/__init__.py` a `respaldo_siro_2026-12-05_ui/` (nuevo, en la raíz del repo). `texto.py` no está en git: este respaldo es el rollback.
- Verificación: `ls respaldo_siro_2026-12-05_ui/` lista los 3 archivos. Además: `tests/test_ring_texto.py` y `tests/test_texto_borde.py` dan `RESULTADO: TODO OK`, y `tests/test_ui_compacta.py` da `10 FALLAS`, todas «px > tope» (línea base medida el 5-dic: 498, 672, 1036, 1086, 1266, 1106, 1206, 1252, 1186, 940).
- Si algo de eso no se cumple: detener y reportar (el árbol no es el que este plan supone).

### Paso 1 — `texto.py`: perilla `donde` y etiqueta corta del contorno
- Depende de: 0.
- Archivo: `sirobuilder/operators/texto.py`.
- Cambio exacto:
  1. Después de la tupla `CARAS`, agregar:
     ```python
     # «Dónde» en UNA lista para la interfaz: une `lugar` y `trayectoria` con get/set,
     # no se guarda. El número de cada opción es el que devuelve `_get_donde`.
     DONDE = (
         ('RECTA', "Recta", "Una línea recta sobre la cara", 'IPO_LINEAR', 0),
         ('CIRCULO', "Círculo", "Sobre un círculo de Radio", 'MESH_CIRCLE', 1),
         ('OVALO', "Óvalo", "Sobre un óvalo de Largo × Ancho", 'MESH_CAPSULE', 2),
         ('CURVA', "Curva propia", "Sobre una curva que dibujes. El texto se cuelga de ella", 'CURVE_BEZCURVE', 3),
         ('BORDE', "Borde de la pieza", TRAYECTORIAS[4][2], 'MOD_OUTLINE', 4),
         None,
         ('FUERA', "Banda por fuera", LUGARES[1][2], 'MESH_TORUS', 5),
         ('DENTRO', "Banda por dentro", LUGARES[2][2], 'MESH_TORUS', 6),
         None,
         ('CANTO', "Canto de la pieza", LUGARES[3][2], 'MESH_CYLINDER', 7),
     )


     def _get_donde(self):
         if self.lugar == 'PLANO':
             return _num(TRAYECTORIAS, self.trayectoria)
         return {'FUERA': 5, 'DENTRO': 6, 'CANTO': 7}[self.lugar]


     def _set_donde(self, valor):
         # por clave: el update= de `donde` reconstruye una sola vez
         if valor <= 4:
             self["lugar"] = _num(LUGARES, 'PLANO')
             self["trayectoria"] = valor
         else:
             self["lugar"] = _num(LUGARES, {5: 'FUERA', 6: 'DENTRO', 7: 'CANTO'}[valor])
     ```
     VERIFICADO (`texto.py`): `TRAYECTORIAS` = RECTA, CIRCULO, OVALO, CURVA, BORDE (índices 0–4); `LUGARES` = PLANO, FUERA, DENTRO, CANTO; `_num(items, ident)` existe a nivel de módulo (antes de `SIRO_OT_texto_add`) y se llama en tiempo de ejecución, así que el orden en el archivo no importa.
  2. En `SIRO_PG_texto`, tras `lugar:`, agregar:
     `donde: bpy.props.EnumProperty(name="Dónde", items=DONDE, get=_get_donde, set=_set_donde, update=_reconstruir)`
  3. En `_Contorno`, tras `describir`, agregar:
     ```python
     def corto(self):
         """«Exterior 1/2», «Agujero 2/2»: la etiqueta del campo Contorno"""
         if not self.describir():
             return ""
         tipo = "Agujero" if self.agujero else ("Exterior" if self.indice == 1 else "Otra isla")
         return f"{tipo} {self.indice}/{self.n}"
     ```
  4. En `construir`, el dict inicial pasa a `{"avisos": avisos, "contorno": "", "corto": ""}`, y donde se asigna `info["contorno"] = contorno.describir()` se agrega en la línea siguiente `info["corto"] = contorno.corto()`.
- Verificación: V, más este snippet headless (`blender -b --factory-startup --python <archivo>` con `sys.path` en la raíz del repo, `sirobuilder.register()`, `bpy.ops.siro.texto_add()` sin selección):
  `p.donde == 'RECTA'`; tras `p.donde = 'BORDE'`: `p.lugar == 'PLANO' and p.trayectoria == 'BORDE'`; tras `p.donde = 'CANTO'`: `p.lugar == 'CANTO'`; tras `p.donde = 'FUERA'`: `p.lugar == 'FUERA'`; tras `p.donde = 'OVALO'`: `p.lugar == 'PLANO' and p.trayectoria == 'OVALO' and p.donde == 'OVALO'`. Además `tests/test_texto_borde.py` → `TODO OK`.
- Riesgo: el `set` dispara `_reconstruir` dos veces → señal: nada visible. Aceptable, no se corrige.

### Paso 2 — `panels.py`: helpers `_par` y candado en `_tabla_ejes`
- Depende de: 0.
- Cambio: tras `_aviso`, agregar:
  ```python
  def _par(layout, data, a, b, texto_a=None, texto_b=None):
      """Dos perillas hermanas en una fila, con el nombre dentro del campo"""
      fila = layout.row(align=True)
      fila.use_property_split = False
      for prop, t in ((a, texto_a), (b, texto_b)):
          fila.prop(data, prop, **({} if t is None else {"text": t}))
  ```
  En `_tabla_ejes`, cambiar `col.label(text=titulo)` por `col.label(text=titulo, icon='NONE' if editable else 'LOCKED')`.
- Verificación: V.

### Paso 3 — Vista y ayudas sin cabecera
- Depende de: 2.
- Cambio: en `SIRO_PT_main` agregar `bl_options = {'HIDE_HEADER'}`. El resto queda igual.
- Verificación: V. En la salida de `test_ui_compacta.py`, la línea de «Vista y ayudas» mide 26 px menos que en la línea base (86 → 60).

### Paso 4 — Crear compacto
- Depende de: 2.
- Cambio: reemplazar el cuerpo de `SIRO_PT_add.draw` por:
  ```python
  layout = self.layout
  cab, cuerpo = layout.panel("siro_crear_formas", default_closed=True)
  cab.label(text="Formas", icon='MESH_CUBE')
  if cuerpo is not None:
      grid = cuerpo.grid_flow(columns=3, align=True)
      for _idname, nombre, icono, _props in PRIMITIVAS:
          kw = {"icon_value": iconos.icono(icono)} if iconos.es_glifo(icono) else {"icon": icono}
          poner(_boton(grid, "siro.primitiva", text=nombre, **kw), "cual", nombre)
      cuerpo.prop(context.scene, "siro_lados", text="Lados de las curvas")
  fila = layout.row(align=True)
  _boton(fila, "siro.ring_add", text="Anillo", icon='MESH_TORUS')
  _boton(fila, "siro.texto_add", text="Texto", icon='FONT_DATA')
  _boton(fila, "siro.gema_add", text="Gema", icon='MESH_ICOSPHERE')
  fila = layout.row(align=True)
  fila.label(text="Relieve")
  _boton(fila, "siro.depthmap_relief", text="Imagen", icon='IMAGE_DATA')
  _boton(fila, "siro.bake_depthmap", text="Pieza 3D", icon='MOD_SHRINKWRAP')
  if context.active_object is None:
      _aviso(layout, "Selecciona una pieza para colocarla, cortarla o arreglarla")
  ```
- Verificación: V. «Crear» mide ≤ 120 px en «Pieza común».

### Paso 5 — Pieza en edición: solo el botón de aplicar (y los datos de la gema)
- Depende de: 2.
- Cambio en `SIRO_PT_edit.draw`: borrar las tres líneas `_aviso(...)` («Anillo · escala bloqueada», «Texto · escala bloqueada», «Relieve sin aplicar»). Las ramas quedan solo con su `col` a `BOTON` y su `_aceptar`. La rama `GEMA` no cambia.
- Verificación: V. «Pieza en edición» mide 56 px con anillo o texto.

### Paso 6 — Texto en un solo panel
- Depende de: 1, 2.
- Archivos: `sirobuilder/ui/panels.py`, `sirobuilder/__init__.py`.
- Cambio:
  1. Agregar en `panels.py`, antes de `SIRO_PT_edit_texto`:
     ```python
     def _contorno_texto(col, obj, p):
         """Contorno con lo que es («Exterior 1/2», «Agujero 2/2») y el botón de releer"""
         corto = texto._info.get(obj.name, {}).get("corto") or "Contorno"
         fila = col.row(align=True)
         fila.prop(p, "contorno", text=corto)
         fila.operator("siro.texto_releer", text="", icon='FILE_REFRESH')
     ```
  2. Reemplazar `SIRO_PT_edit_texto.draw`, borrar `_avisos_texto`, y borrar las clases `SIRO_PT_edit_ubicacion` y `SIRO_PT_edit_profundidad`. Nuevo `draw`:
     ```python
     def draw(self, context):
         obj = context.active_object
         p = obj.siro_texto
         layout = self.layout
         layout.prop(p, "texto", text="")
         col = self._col()
         col.template_ID(p, "fuente", open="font.open")
         col.prop(p, "alto")
         col.prop(p, "donde")
         d = p.donde
         if d == 'CIRCULO':
             col.prop(p, "radio")
         elif d == 'OVALO':
             _par(col, p, "ovalo_largo", "ovalo_ancho")
         elif d == 'CURVA':
             col.prop(p, "curva")
         if d in ('CIRCULO', 'OVALO', 'CURVA'):
             col.row(align=True).prop(p, "lado", expand=True)
         if d in ('CIRCULO', 'OVALO'):
             col.prop(p, "posicion")
         if d in ('RECTA', 'CIRCULO', 'OVALO', 'CURVA'):
             col.prop(p, "anillo")
         elif d == 'BORDE':
             col.prop(p, "anillo")
             col.prop(p, "borde")
             _contorno_texto(col, obj, p)
             _par(col, p, "margen", "posicion")
             col.prop(p, "girar")
         elif d == 'CANTO':
             col.prop(p, "anillo")
             _contorno_texto(col, obj, p)
             _par(col, p, "desplazamiento", "posicion", "Altura")
             col.prop(p, "girar")
         else:  # banda por fuera o por dentro
             col.prop(p, "anillo")
             if p.anillo is None:
                 col.prop(p, "radio")
             col.prop(p, "angulo")
             col.prop(p, "desplazamiento")
         for a in texto._info.get(obj.name, {}).get("avisos", ()):
             _aviso(layout, a, 'ERROR')
         col = self._col()
         col.row(align=True).prop(p, "operacion", expand=True)
         col.prop(p, "profundidad")
         cab, cuerpo = layout.panel("siro_texto_mas", default_closed=True)
         cab.label(text="Más opciones")
         if cuerpo is None:
             return
         c = cuerpo.column()
         c.use_property_split = True
         c.use_property_decorate = False
         if d in ('CIRCULO', 'OVALO', 'CURVA', 'BORDE', 'CANTO'):
             c.prop(p, "repartir")
             if p.repartir:
                 c.prop(p, "abarca")
         if not p.repartir or d in ('RECTA', 'FUERA', 'DENTRO'):
             c.prop(p, "espaciado")
         c.prop(p, "fundido")
         if d == 'BORDE':
             c.prop(p, "cara")
         c.prop(p, "detalle")
     ```
  3. En `sirobuilder/__init__.py`, quitar de `_classes` las líneas `panels.SIRO_PT_edit_ubicacion,` y `panels.SIRO_PT_edit_profundidad,`.
- Verificación: V; `grep -n "SIRO_PT_edit_ubicacion\|SIRO_PT_edit_profundidad\|_avisos_texto" sirobuilder -r` sin salida (fuera de `__pycache__`). «Texto en el borde de una pieza» ≤ 720 px (o lo que falte por los pasos 7–14; el tope se exige en el 15).
- Riesgo: `col.row(align=True).prop(..., expand=True)` dentro de una columna con split → señal: en el paso 17 Leo ve los botones sin etiqueta o mal alineados → fallback: `fila = col.row(align=True); fila.use_property_split = False; fila.prop(p, "lado", expand=True)` (lo mismo para `operacion`).

### Paso 7 — Anillo
- Depende de: 2.
- Cambio:
  1. `SIRO_PT_edit_talla.draw`: los `_aviso(col, …)` del ⌀ pasan a `col.label(text=…, icon='DRIVER_DISTANCE')` con el mismo texto. Reemplazar `col.prop(p, "ancho")` y `col.prop(p, "grosor")` por `_par(col, p, "ancho", "grosor")`. Sacar `refuerzo` y `afinado` y agregar al final:
     ```python
     cab, cuerpo = self.layout.panel("siro_talla_mas", default_closed=True)
     cab.label(text="Más")
     if cuerpo is not None:
         c = cuerpo.column()
         c.use_property_split = True
         c.use_property_decorate = False
         c.prop(p, "refuerzo")
         c.prop(p, "afinado")
         c.prop(p, "segmentos")
     ```
  2. `SIRO_PT_edit_cabeza`: quitar `bl_options = {'DEFAULT_CLOSED'}`. En `draw`: `top_largo`/`top_ancho` (rama no CIRCULO) → `_par(col, p, "top_largo", "top_ancho", "Largo", "Ancho")`; la rama CIRCULO queda igual. `marco` y `pared` → `_par(col, p, "marco", "pared")`. Quedan visibles `top`, `top_alto` y `cabeza`. `redondeo` (con su condición), `giro`, el aviso de huella, `masa` y `cintura` pasan al pliegue `self.layout.panel("siro_cabeza_mas", default_closed=True)` con `cab.label(text="Más")`, misma columna con split. **Excepción:** el `_aviso` de `aviso_huella` se dibuja FUERA del pliegue, en `self.layout`, justo después de `cabeza`, para que el error se vea aunque esté plegado.
  3. Borrar la clase `SIRO_PT_edit_calidad` y su línea `panels.SIRO_PT_edit_calidad,` en `__init__._classes`.
- Verificación: V; «Anillo con sello» sin «Calidad» en la salida.

### Paso 8 — Gema
- Depende de: 2.
- Cambio:
  1. `SIRO_PT_edit_gema.draw` («Piedra»): tras `col.prop(p, "piedra")`, agregar las líneas de medida que hoy tiene `SIRO_PT_edit_medida.draw`, **sin** el `_aviso` («Medida de la piedra…»): rama REDONDO con `largo` como «Diámetro»; si no, `largo` y la fila `ancho` + candado. Borrar la clase `SIRO_PT_edit_medida` y su línea en `_classes`.
  2. `SIRO_PT_edit_engaste.draw`: quitar `fila.scale_y = BOTON`; quitar `col.prop(p, "pieza")`; `n_garras` + `grosor` → `_par(col, p, "n_garras", "grosor")`; `sobre` + `bajo` → `_par(col, p, "sobre", "bajo", "Sobre", "Bajo")`.
  3. `SIRO_PT_edit_asiento`: agregar `bl_options = {'DEFAULT_CLOSED'}`. En `draw`: primera línea `col.prop(p, "pieza")` (fuera de `col.active`: crear `col` para la pieza y otro `col2 = self._col(); col2.active = p.asiento` para el resto); `sobre_asiento` + `holgura` → `_par(col2, p, "sobre_asiento", "holgura", "Despeje", "Holgura")`; quedan `agujero` y `profundidad`.
- Verificación: V; «Gema con garras» ≤ 760 en el paso 15.

### Paso 9 — Relieve
- Depende de: 2.
- Cambio: `SIRO_PT_edit_mapa` agrega `bl_options = {'DEFAULT_CLOSED'}` y su botón deja de usar `col.scale_y = BOTON`. En `__init__._classes`, `panels.SIRO_PT_edit_relieve,` pasa antes que `panels.SIRO_PT_edit_mapa,`.
- Verificación: V.

### Paso 10 — Colocar
- Depende de: 2.
- Cambio en `SIRO_PT_place.draw`: borrar el `if viva: _aviso(…)`. Reemplazar las filas «A la base» y «Espejo» por:
  ```python
  fila = layout.row(align=True)
  _boton(fila, "siro.align_base", text="A la base", icon='TRIA_DOWN_BAR')
  fila.separator()
  fila.label(text="", icon='MOD_MIRROR')
  for eje in EJES:
      _boton(fila, "siro.mirror", text=eje, icon_value=iconos.icono(eje)).axis = eje
  if not viva and any(obj.lock_scale):
      _boton(layout, "siro.unlock_scale", text="Desbloquear escala", icon='UNLOCKED')
  ```
- Verificación: V; «Colocar» ≤ 130 px.

### Paso 11 — Cortar y rellenar
- Depende de: 2.
- Cambio: quitar `row.scale_y = BOTON` de la fila del selector de modo (`siro_cut_modo`), de la fila `siro_action` y del `grid` de formas en `_forma`. No cambia nada más.
- Verificación: V.

### Paso 12 — Malla
- Depende de: 2.
- Cambio: reemplazar `SIRO_PT_mesh.draw` hasta antes de `obj = context.active_object` por:
  ```python
  layout = self.layout
  fila = layout.row(align=True)
  _boton(fila, "siro.boolean", text="Fusionar", icon='SELECT_EXTEND').operation = 'UNION'
  _boton(fila, "siro.boolean", text="Restar", icon='SELECT_SUBTRACT').operation = 'DIFFERENCE'
  fila = layout.row(align=True)
  fila.operator("siro.group", icon='GROUP')
  fila.operator("siro.ungroup", icon='LIBRARY_DATA_BROKEN')
  fila = layout.row(align=True)
  _boton(fila, "siro.repair", icon='MODIFIER_ON')
  _boton(fila, "siro.ahusar", text="Ahusar", icon='MESH_CONE')
  ```
  En el bloque de Detalle: borrar `layout.label(text="Detalle de la malla")` y quitar `fila.scale_y = BOTON` de la fila del slider. Las filas Aplicar/Cancelar quedan a `BOTON`.
- Verificación: V; «Malla» ≤ 140 px con `SIRO_UI_TODO_ABIERTO=1`.

### Paso 13 — Peso en la cabecera
- Depende de: 2.
- Cambio en `SIRO_PT_peso`: agregar `bl_options = {'DEFAULT_CLOSED'}` y:
  ```python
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
  ```
  El `draw` no cambia. VERIFICADO (`panels.py`, `SIRO_PT_peso.draw`): `weight.lectura(context)` devuelve `(piezas, vol, abiertas, pendientes)` y `weight.metal(scene)` devuelve `(nombre, densidad)`.
- Verificación: V (el medidor llama `draw_header_preset`: sin «header» en la salida).

### Paso 14 — Orden de secciones y versión
- Depende de: 6, 7, 8, 9.
- Cambio: en `sirobuilder/__init__.py`, dentro de `_classes`, mover el bloque desde `panels.SIRO_PT_edit,` hasta `panels.SIRO_PT_edit_asiento,` (con todos sus subpaneles, en su orden actual tras los pasos 6–9) para que quede justo después de `panels.SIRO_PT_main,` y antes de `panels.SIRO_PT_add,`. Actualizar el comentario del orden. En `sirobuilder/blender_manifest.toml`: `version = "0.32.0"`. En el docstring de `panels.py`: «Vista y ayudas (siempre) → Pieza en edición (contextual) → Crear → Colocar → Cortar y rellenar → Malla → Peso».
- Verificación: V; en la salida del medidor, «Pieza en edición» aparece segundo en cada situación de edición.

### Paso 15 — Verificación integral
- Depende de: 1–14.
- Comandos, desde la raíz del repo:
  - `blender -b --factory-startup --python tests/test_ui_compacta.py` → `RESULTADO: TODO OK` (todos los topes cumplidos, cero perillas u operadores inexistentes).
  - `SIRO_UI_TODO_ABIERTO=1 blender -b --factory-startup --python tests/test_ui_compacta.py` → sin «inexistente», «draw de» ni «header» (los totales solo informan).
  - `tests/test_ring_texto.py`, `tests/test_texto_borde.py`, `tests/test_ghost_fase1.py` → `TODO OK` cada uno.
  - Invariante 5: `git diff sirobuilder/ui/panels.py` y el diff de `texto.py` contra `respaldo_siro_2026-12-05_ui/texto.py` (`diff -u`): ningún `draw*` asigna a una propiedad de datos (solo `poner(op, …)` y `.axis`/`.operation` de botones).
- Si falla un tope: detener y reportar qué panel sobra (la salida lo lista por panel). No se tocan los topes.

### Paso 16 — Instalar y recargar en el Blender de Leo
- Depende de: 15.
- Cambio: `rsync -a --delete --exclude __pycache__ --exclude '*.zip' --exclude .backup_pre_lock --exclude respaldos sirobuilder/ ~/.config/blender/5.2/extensions/user_default/sirobuilder/`. Si el MCP de Blender responde, recargar con la receta de la memoria (módulo `bl_ext.user_default.sirobuilder`, `addon_utils.disable/enable` con `default_set=False`, borrando sus `sys.modules`).
- Verificación: `diff -rq` entre ambas carpetas sin diferencias (fuera de lo excluido); tras recargar, en el Blender de Leo, `'donde' in bpy.types.SIRO_PG_texto.bl_rna.properties` → True.
- Si el MCP no responde: avisar a Leo que reinicie Blender.

### Paso 17 — HUMANO: prueba de Leo, todo de una vez
La ejecución se detiene aquí hasta su respuesta. Lista para Leo, cada punto independiente:
1. Con un texto sobre una pieza (Borde): ¿se ve todo sin bajar? ¿«Dónde» muestra las 8 opciones con íconos y separadores?
2. ¿Los pares (Margen | Posición, Largo | Ancho) se leen sin nombres cortados? (S3)
3. ¿La fila de íconos de Vista está siempre a la vista, sin cabecera? (S1)
4. Abre «Formas» y «Más opciones», cambia de pieza y vuelve: ¿siguen abiertos? (S2)
5. ¿Peso muestra los gramos a la derecha de su cabecera plegada? (S4)
6. Anillo con sello: ¿Cabeza abierta y compacta? ¿El aviso de huella aparece con el giro que parte el sello?
7. Gema: ¿Piedra con medida, Engaste corto y Asiento plegado con su casilla?
- Respuesta negativa en 2, 3 o 5 → aplicar el fallback del supuesto correspondiente y repetir 15–16. Otra queja → nuevo pedido, fuera de este plan.

### Paso 18 — Documentar
- Depende de: 17 aprobado.
- Cambio: README (sección Estado, entrada «v0.32.0 — barra compacta» y la línea `blender -b --factory-startup -P tests/test_ui_compacta.py` en la lista de tests); nota del vault `Obsedium/Sistema/SiroBuilder — Addon de Blender para joyería.md`, sección «38. Barra compacta (v0.32.0, …)» con las medidas antes/después que dé el paso 15; memoria `project_sirobuilder_addon.md` y su línea en `MEMORY.md`. En el vault: `python3 revisar-enlaces.py` → 0 huérfanas · 0 rotos.
- Commit: **solo si Leo lo pide** (regla de Leo).

## Checkpoints y rollback
- Checkpoint A = paso 0 (respaldo). Rollback total: copiar los 3 archivos de `respaldo_siro_2026-12-05_ui/` sobre `sirobuilder/` y quitar `tests/test_ui_compacta.py` si se quiere volver del todo.
- Cada paso 1–14 deja el addon registrable (V lo comprueba). Si V falla en el paso N: revertir solo lo del paso N (diff contra el respaldo), detener y reportar paso, salida y último paso en verde.
- Puntos de no retorno: ninguno (no hay datos guardados que cambien; `donde` no se guarda).

## Fuera de alcance
- «Modo enfocado» (esconder Crear mientras se edita).
- Revisar las acciones del menú circular Q.
- Reescribir tooltips en general, traducir, íconos propios nuevos.
- Cambios de flujo en Cortar más allá del tamaño de botones.
- Medir la barra real en pantalla (captura) en vez del layout falso.
