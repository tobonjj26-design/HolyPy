# HolyPy (`.hpy`)

Un lenguaje de programación minimalista e intérprete *tree-walking* escrito desde cero en **Python 3**, sin librerías externas.

Inspirado en la ejecución directa de **HolyC** (TempleOS) y en la legibilidad de **Python / GDScript**: pocas reglas claras, indentación significativa, sin llaves `{}` ni `;`, y un REPL con paleta **dorado, blanco y azul oscuro**.

---

## Características principales

- **Ejecución directa sin `main()`**: escribe instrucciones sueltas o combínalas con funciones en un archivo `.hpy`.
- **Indentación significativa**: bloques delimitados por `:` y espacios (`INDENT` / `DEDENT`), ignorando líneas en blanco y comentarios (`#`).
- **Tipos integrados**: números (`int` y `float`), texto (`string`), booleanos (`true`, `false`), listas (`[1, 2, 3]`) y `null`.
- **Regla de verdad clara**: solo `false`, `null`, `0`, `""` y `[]` son falsos; todo lo demás es verdadero.
- **Alcance léxico y recursión**:
  - `var x = 10` declara en el ámbito actual.
  - `x = 20` modifica la variable existente más cercana (si no existe, lanza error).
  - Las funciones capturan el entorno donde fueron definidas (*closures*).
- **Errores amables con número de línea**: mensajes claros en UTF-8 con colores ANSI (habilitados automáticamente en Windows).
- **REPL interactivo**: soporte para bloques multilínea, historial de estado en sesión y comandos `ayuda` / `salir`.

---

## Cómo ejecutarlo

> No requiere instalar dependencias; solo **Python 3.10+**.

### Ejecutar un archivo `.hpy`
```bash
python main.py ejemplos/01_hola_temple.hpy
python main.py ejemplos/02_recursion.hpy
python main.py ejemplos/03_criba_listas.hpy
```
*(En sistemas donde el binario tenga versión en el nombre, usa `python3.15 main.py ...` o `python3 main.py ...`).*

### Iniciar el REPL interactivo
```bash
python main.py
```

### Inspeccionar tokens o AST (opcional)
```bash
python lexer.py ejemplos/01_hola_temple.hpy
python parser.py ejemplos/01_hola_temple.hpy
```

---

## Sintaxis rápida

```python
# Variables y tipos
var nombre = "Viajero"
var nivel = 7
var activo = true
var items = [10, 20, 30]

# Funciones y recursión
func factorial(n):
    if n <= 1:
        return 1
    return n * factorial(n - 1)

# Control de flujo
if activo and nivel >= 5:
    print("Hola,", nombre, "-> 5! =", factorial(5))
elif nivel > 0:
    print("Vas por buen camino")
else:
    print("Inicio")

# Bucles
for x in items:
    print(x)
```

### Funciones nativas disponibles
`print(...)`, `len(x)`, `append(lista, valor)`, `range(...)`, `str(x)`, `int(x)`, `input(texto)`.

---

## Estructura del proyecto

```text
HolyPy/
├── lexer.py                  # Tokenizador + INDENT/DEDENT + paleta ANSI
├── parser.py                 # Parser por descenso recursivo y nodos del AST
├── interpreter.py            # Intérprete tree-walking, entornos léxicos y built-ins
├── main.py                   # CLI para archivos .hpy y REPL interactivo
├── ejemplos/
│   ├── 01_hola_temple.hpy    # Instrucciones sueltas, tipos y condicionales
│   ├── 02_recursion.hpy      # Factorial y Fibonacci recursivos
│   └── 03_criba_listas.hpy   # Listas dinámicas, índices y bucles
├── tests/
│   ├── test_lexer.py
│   ├── test_parser.py
│   ├── test_interpreter.py
│   └── test_main.py
└── .github/workflows/
    └── tests.yml             # Pruebas automáticas en GitHub Actions
```

---

## Pruebas automáticas

Ejecuta las 33 pruebas unitarias de todas las etapas con:

```bash
python -m unittest discover -s tests -v
```

---

## Ideas futuras para ampliar HolyPy

1. **Diccionarios / Structs ligeros** (`{clave: valor}` o `struct`) para agrupar datos.
2. **Módulos e `import`** (`import "archivo.hpy"`) para reutilizar código entre archivos.
3. **Señales estilo GDScript** (`signal` / `connect` / `emit`) para programación orientada a eventos.
