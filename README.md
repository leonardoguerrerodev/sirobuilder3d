# SiroBuilder

**Addon de Blender para diseñar joyería y preparar piezas para imprimir o fundir.** Reúne en un solo panel, con botones grandes y medidas en milímetros, lo que normalmente está repartido por los menús de Blender: anillos por talla, gemas con engaste, texto en relieve, cortes con vista previa, booleanos que cierran bien, reparación de mallas y peso en metal en vivo. Inspirado en 3D Builder y Nomad Sculpt.

*English: a Blender add-on for jewelry design and print/casting prep — parametric rings by size, gems with settings, relief and engraved text, previewed cuts, robust booleans, mesh repair and live metal weight. The interface is in Spanish.*

## Compatibilidad

| | |
|---|---|
| **Programa** | Blender (es una extensión de Blender; no funciona por separado) |
| **Versión del addon** | 0.41.0 |
| **Probado en** | **Blender 5.2.2 LTS en Linux** (Nobara 44), con las pruebas automáticas de este repositorio |
| **Usado durante el desarrollo** | Blender 5.2.0 y, en versiones anteriores del addon, 5.1.2 |
| **Mínimo declarado** | Blender 4.2, el primero con extensiones. Las versiones 4.x **no se han probado** |
| **Windows y macOS** | Sin probar. Es Python puro, sin dependencias externas |

## Instalar

1. Descarga el repositorio (**Code → Download ZIP**, y descomprímelo) o clónalo.
2. En una terminal, dentro de esa carpeta, arma la extensión:

   ```bash
   blender --command extension build --source-dir sirobuilder
   ```

   Se crea `sirobuilder-0.41.0.zip`. El ZIP que baja GitHub no se puede instalar directo.
3. En Blender: **Editar → Preferencias → Obtener extensiones → ⌄ → Instalar desde el disco**, y elige ese archivo.
4. En la vista 3D, presiona **N** y abre la pestaña **SiroBuilder**.

Conviene pulsar **Escena en mm** antes de empezar: todas las medidas son en milímetros.

## Qué hace

### Crear
- **Anillo** por talla o diámetro, con perfil, ancho, bisel e interior de confort. Puede llevar cabeza (sello) y **punzón**, una forma que empuja la banda desde adentro.
- **Gema con engaste:** redonda brillante, oval, pera, marquesa, corazón, princesa, cojín, esmeralda o el contorno propio desde un SVG o una imagen. Con garras (también una por una), bisel o solo el asiento, y los quilates según la piedra.
- **Texto** en relieve o grabado: recto, en curva, dentro o fuera de un anillo, siguiendo el borde de una pieza, un agujero o una gema, o en el canto. Usa las fuentes del sistema.
- **Relieve** desde una imagen (mapa de alturas) o desde otra pieza 3D.
- **Formas** básicas con curvas lisas.

Anillo, gema y texto siguen siendo editables hasta que los aplicas.

### Colocar
- Mover, rotar y escalar mostrando la medida en vivo.
- Espejo por eje, apoyar en la base y acople de cara a cara.
- Regla a tamaño real y dimensiones en pantalla.

### Cortar y rellenar
- **Plano de corte** con vista previa: lo sólido se conserva y lo transparente se descarta. Puede dejar las dos mitades, ya cerradas.
- **Corte por forma** dibujada sobre la pieza.
- **Relleno hacia abajo** hasta la altura que elijas.

### Malla
- **Fusionar** y **Restar**, que se detienen si el resultado estropearía la pieza.
- **Reparar**, con dos métodos: tapa agujeros, corrige normales, une cruces e informa si quedó imprimible.
- **Detalle** para reducir o aumentar caras, **Ahusar, fundir o suavizar**, **Separar** y **Agrupar**.

### Peso
Peso en vivo de lo seleccionado en plata 950 y 925, oro de 10k a 24k, cobre, bronce o latón. Avisa si la malla está abierta, porque ahí el peso no es confiable.

### Atajo
**Q**, en modo Objeto, abre un menú circular. Las ocho acciones y la tecla se cambian en las preferencias del addon.

## Límites conocidos

- Fusionar un texto con **Fundido** puede dejar cruces en la malla: pasa **Reparar** después.
- El peso es el del modelo; no descuenta la contracción ni la terminación.
- Guarda una copia del archivo antes de aplicar operaciones grandes.

## Pruebas

Se corren sin abrir la ventana de Blender, desde la raíz del repositorio:

```bash
for t in tests/test_*.py; do blender -b --factory-startup --python-exit-code 1 -P "$t" || echo "FALLÓ $t"; done
```

`test_reparar.py` demora varios minutos.

## Carpetas

- `sirobuilder/` — el addon.
- `tests/` — pruebas automáticas.
- `docs/` — [historial por versión](docs/HISTORIAL.md), planes y auditorías del desarrollo.

## Licencia

[GPL-3.0 o posterior](LICENSE).
