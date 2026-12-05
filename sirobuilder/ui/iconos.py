"""Letras X / Y / Z en los colores de eje, como iconos propios.

Blender **no deja colorear el texto** de una etiqueta desde Python:
`UILayout.label()` solo acepta `text/icon/icon_value`, y lo único de `UILayout`
que tiñe es `alert`, que además es rojo y nada más. Lo que sí se puede es
registrar iconos propios pintando sus píxeles (`ImagePreview.icon_pixels_float`
es escribible), así que las letras van dibujadas a mano acá.

Los colores salen del **tema del usuario**, no de constantes: así concuerdan
exactamente con el gizmo de rotación del viewport, que es contra lo que Leo los
va a comparar, y siguen su tema si lo cambia.
"""

import bpy
import bpy.utils.previews

# 16×16, una fila por línea. Se escalan ×2 al cargarlas: a 16 píxeles las letras
# quedan borrosas en pantallas con factor de escala.
_GLIFOS = {
    'X': (
        "................",
        "................",
        "................",
        "...#..........#.",
        "...##........##.",
        "....##......##..",
        ".....##....##...",
        "......##..##....",
        ".......####.....",
        ".......####.....",
        "......##..##....",
        ".....##....##...",
        "....##......##..",
        "...##........##.",
        "...#..........#.",
        "................",
    ),
    'Y': (
        "................",
        "................",
        "................",
        "...#..........#.",
        "...##........##.",
        "....##......##..",
        ".....##....##...",
        "......##..##....",
        ".......####.....",
        "........##......",
        "........##......",
        "........##......",
        "........##......",
        "........##......",
        "........##......",
        "................",
    ),
    'Z': (
        "................",
        "................",
        "................",
        "...###########..",
        "...###########..",
        "...........##...",
        "..........##....",
        ".........##.....",
        "........##......",
        ".......##.......",
        "......##........",
        ".....##.........",
        "....##..........",
        "...###########..",
        "...###########..",
        "................",
    ),
}

# Símbolos propios de las secciones del panel y de las formas que Blender no trae.
# Blender no deja teñir paneles ni textos desde Python: lo único que lleva color
# propio es un icono pintado a mano, así que cada etapa del trabajo tiene el suyo.
_GLIFOS.update({
    'CREAR': (
        "................",
        "................",
        "......####......",
        "......####......",
        "......####......",
        "......####......",
        "..############..",
        "..############..",
        "..############..",
        "..############..",
        "......####......",
        "......####......",
        "......####......",
        "......####......",
        "................",
        "................",
    ),
    'EDICION': (
        "................",
        "............##..",
        "...........####.",
        "..........####..",
        ".........####...",
        "........####....",
        ".......####.....",
        "......####......",
        ".....####.......",
        "....####........",
        "...####.........",
        "...###..........",
        "..####..........",
        "..###...........",
        "..#.............",
        "................",
    ),
    'COLOCAR': (
        "................",
        ".......##.......",
        "......####......",
        ".....######.....",
        ".......##.......",
        "..#....##....#..",
        ".##....##....##.",
        "################",
        "################",
        ".##....##....##.",
        "..#....##....#..",
        ".......##.......",
        ".....######.....",
        "......####......",
        ".......##.......",
        "................",
    ),
    'CORTAR': (
        "................",
        "..##........##..",
        "...##......##...",
        "....##....##....",
        ".....##..##.....",
        "......####......",
        ".......##.......",
        "......####......",
        ".....##..##.....",
        "..###......###..",
        ".#..#......#..#.",
        ".#..#......#..#.",
        "..###......###..",
        "................",
        "................",
        "................",
    ),
    'MALLA': (
        "................",
        "................",
        "..############..",
        "..############..",
        "..##...##...##..",
        "..##...##...##..",
        "..##...##...##..",
        "..############..",
        "..############..",
        "..##...##...##..",
        "..##...##...##..",
        "..##...##...##..",
        "..############..",
        "..############..",
        "................",
        "................",
    ),
    'VISTA': (
        "................",
        "................",
        "................",
        "....########....",
        "..###......###..",
        ".##..######..##.",
        "##..########..##",
        "##..########..##",
        ".##..######..##.",
        "..###......###..",
        "....########....",
        "................",
        "................",
        "................",
        "................",
        "................",
    ),
    'PRISMA': (
        "................",
        ".......##.......",
        ".......##.......",
        "......####......",
        "......####......",
        "......####......",
        ".....#####......",
        ".....#####......",
        "....######.#....",
        "....######.#....",
        "...#######.##...",
        "...#######.##...",
        "..########.###..",
        "..########.###..",
        ".#########.####.",
        "................",
    ),
    'ACEPTAR': (
        "................",
        "................",
        "................",
        "..............#.",
        ".............##.",
        "............###.",
        "...........###..",
        "..#.......###...",
        "..##.....###....",
        "..###...###.....",
        "...###.###......",
        "....#####.......",
        ".....###........",
        "......#.........",
        "................",
        "................",
    ),
    'CANCELAR': (
        "................",
        "................",
        "................",
        "...##.......##..",
        "...###.....###..",
        "....###...###...",
        ".....###.###....",
        "......#####.....",
        ".......###......",
        "......#####.....",
        ".....###.###....",
        "....###...###...",
        "...###.....###..",
        "...##.......##..",
        "................",
        "................",
    ),
})

# un color por etapa (los ejes X/Y/Z salen del tema, ver `_color_eje`)
_PALETA = {
    'VISTA': (0.62, 0.68, 0.76),
    'CREAR': (0.45, 0.82, 0.42),
    'EDICION': (0.96, 0.72, 0.26),
    'COLOCAR': (0.38, 0.62, 0.96),
    'CORTAR': (0.94, 0.40, 0.40),
    'MALLA': (0.72, 0.52, 0.92),
    'PRISMA': (0.82, 0.85, 0.90),
    # confirmar / cancelar: el fondo del botón no se puede teñir, el ícono sí
    'ACEPTAR': (0.30, 0.86, 0.42),
    'CANCELAR': (0.96, 0.32, 0.32),
}

_ESCALA = 2
_LADO = 16 * _ESCALA

# por si un tema no expone los colores de eje
_RESPALDO = {'X': (0.94, 0.30, 0.36), 'Y': (0.55, 0.87, 0.16), 'Z': (0.16, 0.45, 0.87)}

_coleccion = None


def _color_eje(letra):
    ui = bpy.context.preferences.themes[0].user_interface
    color = getattr(ui, f"axis_{letra.lower()}", None)
    return tuple(color[:3]) if color is not None else _RESPALDO[letra]


def _color(clave):
    """Color del glifo: los ejes siguen el tema del usuario, el resto la paleta"""
    return _PALETA[clave] if clave in _PALETA else _color_eje(clave)


def _pixeles(letra):
    """RGBA de abajo hacia arriba, que es como los espera el preview"""
    r, g, b = _color(letra)
    filas = _GLIFOS[letra]
    datos = []
    for y in range(_LADO):
        fila = filas[len(filas) - 1 - y // _ESCALA]  # invertido: origen abajo
        for x in range(_LADO):
            if fila[x // _ESCALA] == '#':
                datos += [r, g, b, 1.0]
            else:
                datos += [0.0, 0.0, 0.0, 0.0]
    return datos


def es_glifo(clave):
    """True si `clave` es un glifo propio (va por icon_value) y no un icono de Blender"""
    return clave in _GLIFOS


def icono(letra):
    """`icon_value` de la letra pedida, o 0 (sin icono) si no se cargaron"""
    if _coleccion is None:
        return 0
    return _coleccion[letra].icon_id


def register():
    global _coleccion
    if _coleccion is not None:
        unregister()
    _coleccion = bpy.utils.previews.new()
    for letra in _GLIFOS:
        prev = _coleccion.new(letra)
        prev.icon_size = (_LADO, _LADO)
        prev.icon_pixels_float = _pixeles(letra)


def unregister():
    global _coleccion
    if _coleccion is not None:
        bpy.utils.previews.remove(_coleccion)
        _coleccion = None
