"""Intérprete tree-walking de HolyPy.

Recorre el AST generado por `parser.py` y ejecuta las sentencias y
expresiones manteniendo entornos léxicos (closures, variables locales y
recursión), tipos dinámicos y mensajes de error amables con número de línea.
"""

from collections.abc import Callable
from dataclasses import dataclass
import io
import sys
from typing import TextIO

from lexer import LexerError, Palette, enable_ansi_colors
from parser import (
    AssignStmt,
    BinaryExpr,
    CallExpr,
    Expr,
    ExprStmt,
    ForStmt,
    FuncDef,
    IdentifierExpr,
    IfStmt,
    IndexExpr,
    ListExpr,
    LiteralExpr,
    ParserError,
    Program,
    ReturnStmt,
    Stmt,
    UnaryExpr,
    VarDecl,
    WhileStmt,
    parse,
)


class HolyPyRuntimeError(Exception):
    """Error en tiempo de ejecución con ubicación exacta y colores HolyPy."""

    def __init__(
        self,
        message: str,
        line: int,
        column: int,
        source_line: str = "",
    ) -> None:
        self.message = message
        self.line = line
        self.column = column
        self.source_line = source_line
        super().__init__(self.format_message(use_color=False))

    def format_message(self, use_color: bool = True) -> str:
        if use_color:
            p = Palette
            header = (
                f"{p.DARK_BLUE_BG}{p.WHITE}{p.BOLD} HolyPy · Error de Ejecución {p.RESET} "
                f"{p.GOLD}Línea {self.line}, Columna {self.column}{p.RESET}"
            )
            body = f"{p.WHITE}{self.message}{p.RESET}"
            if self.source_line:
                pointer = " " * max(self.column - 1, 0) + f"{p.GOLD}^{p.RESET}"
                snippet = (
                    f"  {p.DARK_BLUE}{self.line:>3} │{p.RESET} {p.WHITE}{self.source_line}{p.RESET}\n"
                    f"  {p.DARK_BLUE}    │{p.RESET} {pointer}"
                )
                return f"{header}\n{body}\n{snippet}"
            return f"{header}\n{body}"

        header = f"[Error de Ejecución en línea {self.line}, columna {self.column}]"
        if self.source_line:
            pointer = " " * max(self.column - 1, 0) + "^"
            return f"{header} {self.message}\n  {self.line:>3} | {self.source_line}\n      | {pointer}"
        return f"{header} {self.message}"


class _ReturnSignal(Exception):
    """Señal interna para propagar `return` hasta la función llamante."""

    def __init__(self, value: object, line: int, column: int) -> None:
        self.value = value
        self.line = line
        self.column = column


class Environment:
    """Entorno de variables encadenado para implementar alcance léxico."""

    def __init__(self, parent: "Environment | None" = None) -> None:
        self.parent = parent
        self.values: dict[str, object] = {}

    def define(self, name: str, value: object) -> None:
        """Declara o inicializa una variable en el ámbito actual."""
        self.values[name] = value

    def get(self, name: str, line: int, column: int) -> object:
        """Busca una variable subiendo por los entornos padres."""
        env: Environment | None = self
        while env is not None:
            if name in env.values:
                return env.values[name]
            env = env.parent
        raise HolyPyRuntimeError(
            f"La variable '{name}' no está definida.",
            line,
            column,
        )

    def assign(self, name: str, value: object, line: int, column: int) -> None:
        """Modifica la variable existente más cercana; falla si no existe."""
        env: Environment | None = self
        while env is not None:
            if name in env.values:
                env.values[name] = value
                return
            env = env.parent
        raise HolyPyRuntimeError(
            f"No se puede asignar a '{name}' porque no ha sido declarada con 'var'.",
            line,
            column,
        )


@dataclass
class HolyPyFunction:
    """Función definida por el usuario junto con el entorno donde nació (closure)."""

    declaration: FuncDef
    closure: Environment

    def __repr__(self) -> str:
        return f"<func {self.declaration.name}>"


@dataclass
class BuiltinFunction:
    """Función nativa provista por el intérprete."""

    name: str
    fn: Callable[..., object]

    def __repr__(self) -> str:
        return f"<builtin {self.name}>"


def is_number(value: object) -> bool:
    """Devuelve True para int/float excluyendo bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_int(value: object) -> bool:
    """Devuelve True para int excluyendo bool."""
    return isinstance(value, int) and not isinstance(value, bool)


def type_name(value: object) -> str:
    """Nombre legible de un tipo de HolyPy para mensajes de error."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if is_number(value):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "list"
    if isinstance(value, (HolyPyFunction, BuiltinFunction)):
        return "func"
    return type(value).__name__


def is_truthy(value: object) -> bool:
    """Regla de verdad de HolyPy: false, null, 0, "" y [] son falsos."""
    if value is None or value is False:
        return False
    if is_number(value):
        return value != 0
    if isinstance(value, (str, list)):
        return len(value) > 0
    return True


def values_equal(left: object, right: object) -> bool:
    """Igualdad estricta entre tipos (sin confundir bool con número)."""
    if type(left) is bool or type(right) is bool:
        return type(left) is bool and type(right) is bool and left is right
    if is_number(left) and is_number(right):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            values_equal(a, b) for a, b in zip(left, right)
        )
    return left == right


def format_value(value: object, *, quote_strings: bool = False) -> str:
    """Convierte un valor de HolyPy a texto legible."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return repr(value) if quote_strings else value
    if isinstance(value, list):
        items = ", ".join(format_value(v, quote_strings=True) for v in value)
        return f"[{items}]"
    return str(value)


class Interpreter:
    """Ejecuta programas de HolyPy a partir de su AST."""

    def __init__(
        self,
        stdout: TextIO | None = None,
        input_fn: Callable[[str], str] | None = None,
    ) -> None:
        self.stdout = stdout if stdout is not None else sys.stdout
        self.input_fn = input_fn if input_fn is not None else input
        self.globals = Environment()
        self.source_lines: list[str] = []
        self._register_builtins()

    def _register_builtins(self) -> None:
        def builtin_print(*args: object) -> None:
            rendered = " ".join(format_value(arg) for arg in args)
            self.stdout.write(rendered + "\n")
            return None

        def builtin_len(arg: object) -> int:
            if isinstance(arg, (str, list)):
                return len(arg)
            raise ValueError(
                f"len() espera texto o lista, pero recibió '{type_name(arg)}'."
            )

        def builtin_append(target: object, item: object) -> None:
            if not isinstance(target, list):
                raise ValueError(
                    f"append() espera una lista como primer argumento, pero recibió '{type_name(target)}'."
                )
            target.append(item)
            return None

        def builtin_range(*args: object) -> list[int]:
            if not (1 <= len(args) <= 3):
                raise ValueError(
                    f"range() espera entre 1 y 3 argumentos, pero recibió {len(args)}."
                )
            for a in args:
                if not is_int(a):
                    raise ValueError(
                        f"range() solo acepta números enteros, pero recibió '{type_name(a)}'."
                    )
            int_args = [int(a) for a in args]  # type: ignore[arg-type]
            if len(int_args) == 3 and int_args[2] == 0:
                raise ValueError("El paso de range() no puede ser 0.")
            return list(range(*int_args))

        def builtin_str(arg: object) -> str:
            return format_value(arg)

        def builtin_int(arg: object) -> int:
            if is_int(arg):
                return int(arg)  # type: ignore[arg-type]
            if isinstance(arg, float):
                return int(arg)
            if isinstance(arg, bool):
                return 1 if arg else 0
            if isinstance(arg, str):
                try:
                    return int(arg.strip())
                except ValueError as exc:
                    raise ValueError(
                        f"No se puede convertir el texto {arg!r} a entero."
                    ) from exc
            raise ValueError(
                f"No se puede convertir '{type_name(arg)}' a entero."
            )

        def builtin_input(*args: object) -> str:
            if len(args) > 1:
                raise ValueError(
                    f"input() espera como máximo 1 argumento, pero recibió {len(args)}."
                )
            prompt = format_value(args[0]) if args else ""
            return self.input_fn(prompt)

        builtins: dict[str, tuple[Callable[..., object], int | None]] = {
            "print": (builtin_print, None),
            "len": (builtin_len, 1),
            "append": (builtin_append, 2),
            "range": (builtin_range, None),
            "str": (builtin_str, 1),
            "int": (builtin_int, 1),
            "input": (builtin_input, None),
        }
        for name, (impl, expected_arity) in builtins.items():
            self.globals.define(
                name,
                BuiltinFunction(name, self._wrap_builtin(name, impl, expected_arity)),
            )

    def _wrap_builtin(
        self,
        name: str,
        impl: Callable[..., object],
        expected_arity: int | None,
    ) -> Callable[[list[object], int, int], object]:
        def wrapper(args: list[object], line: int, column: int) -> object:
            if expected_arity is not None and len(args) != expected_arity:
                raise self._runtime_error(
                    f"La función '{name}' esperaba {expected_arity} argumento(s), "
                    f"pero recibió {len(args)}.",
                    line,
                    column,
                )
            try:
                return impl(*args)
            except ValueError as err:
                raise self._runtime_error(str(err), line, column) from err

        return wrapper

    def execute_program(self, program: Program, source: str = "") -> object:
        """Ejecuta un AST completo y devuelve el valor de la última expresión (útil para REPL)."""
        if source:
            self.source_lines = source.splitlines()
        last_value: object = None
        try:
            for stmt in program.statements:
                last_value = self._exec_stmt(stmt, self.globals)
        except _ReturnSignal as sig:
            raise self._runtime_error(
                "'return' solo puede usarse dentro de una función.",
                sig.line,
                sig.column,
            ) from sig
        return last_value

    # --- Ejecución de sentencias ---

    def _exec_stmt(self, stmt: Stmt, env: Environment) -> object:
        if isinstance(stmt, VarDecl):
            value = (
                self._eval_expr(stmt.initializer, env)
                if stmt.initializer is not None
                else None
            )
            env.define(stmt.name, value)
            return None

        if isinstance(stmt, AssignStmt):
            value = self._eval_expr(stmt.value, env)
            self._assign_target(stmt.target, value, env, stmt.line, stmt.column)
            return None

        if isinstance(stmt, ExprStmt):
            return self._eval_expr(stmt.expr, env)

        if isinstance(stmt, ReturnStmt):
            value = (
                self._eval_expr(stmt.value, env)
                if stmt.value is not None
                else None
            )
            raise _ReturnSignal(value, stmt.line, stmt.column)

        if isinstance(stmt, FuncDef):
            fn = HolyPyFunction(stmt, env)
            env.define(stmt.name, fn)
            return None

        if isinstance(stmt, IfStmt):
            for condition, body in stmt.branches:
                if is_truthy(self._eval_expr(condition, env)):
                    self._exec_block(body, Environment(parent=env))
                    return None
            if stmt.else_body is not None:
                self._exec_block(stmt.else_body, Environment(parent=env))
            return None

        if isinstance(stmt, WhileStmt):
            while is_truthy(self._eval_expr(stmt.condition, env)):
                self._exec_block(stmt.body, Environment(parent=env))
            return None

        if isinstance(stmt, ForStmt):
            iterable = self._eval_expr(stmt.iterable, env)
            if not isinstance(iterable, (list, str)):
                raise self._runtime_error(
                    f"El bucle 'for' solo puede recorrer listas o textos, "
                    f"no '{type_name(iterable)}'.",
                    stmt.line,
                    stmt.column,
                )
            for item in iterable:
                loop_env = Environment(parent=env)
                loop_env.define(stmt.var_name, item)
                self._exec_block(stmt.body, loop_env)
            return None

        raise self._runtime_error(
            f"Sentencia no soportada: {type(stmt).__name__}.",
            getattr(stmt, "line", 1),
            getattr(stmt, "column", 1),
        )

    def _exec_block(self, statements: list[Stmt], env: Environment) -> None:
        for stmt in statements:
            self._exec_stmt(stmt, env)

    def _assign_target(
        self,
        target: IdentifierExpr | IndexExpr,
        value: object,
        env: Environment,
        line: int,
        column: int,
    ) -> None:
        if isinstance(target, IdentifierExpr):
            try:
                env.assign(target.name, value, line, column)
            except HolyPyRuntimeError as err:
                raise self._attach_source(err) from err
            return

        if isinstance(target, IndexExpr):
            container = self._eval_expr(target.target, env)
            index = self._eval_expr(target.index, env)
            if isinstance(container, str):
                raise self._runtime_error(
                    "Los textos son inmutables; no puedes modificar un carácter por índice.",
                    target.line,
                    target.column,
                )
            if not isinstance(container, list):
                raise self._runtime_error(
                    f"No se puede asignar por índice a un valor de tipo '{type_name(container)}'.",
                    target.line,
                    target.column,
                )
            idx = self._validate_index(index, len(container), target.line, target.column)
            container[idx] = value
            return

        raise self._runtime_error("Destino de asignación inválido.", line, column)

    # --- Evaluación de expresiones ---

    def _eval_expr(self, expr: Expr, env: Environment) -> object:
        if isinstance(expr, LiteralExpr):
            return expr.value

        if isinstance(expr, IdentifierExpr):
            try:
                return env.get(expr.name, expr.line, expr.column)
            except HolyPyRuntimeError as err:
                raise self._attach_source(err) from err

        if isinstance(expr, ListExpr):
            return [self._eval_expr(elem, env) for elem in expr.elements]

        if isinstance(expr, UnaryExpr):
            operand = self._eval_expr(expr.operand, env)
            if expr.op == "not":
                return not is_truthy(operand)
            if expr.op == "-":
                if not is_number(operand):
                    raise self._runtime_error(
                        f"El operador '-' requiere un número, pero recibió '{type_name(operand)}'.",
                        expr.line,
                        expr.column,
                    )
                return -operand  # type: ignore[operator]
            raise self._runtime_error(f"Operador unario desconocido '{expr.op}'.", expr.line, expr.column)

        if isinstance(expr, BinaryExpr):
            return self._eval_binary(expr, env)

        if isinstance(expr, CallExpr):
            return self._eval_call(expr, env)

        if isinstance(expr, IndexExpr):
            container = self._eval_expr(expr.target, env)
            index = self._eval_expr(expr.index, env)
            if not isinstance(container, (list, str)):
                raise self._runtime_error(
                    f"No se puede indexar un valor de tipo '{type_name(container)}'.",
                    expr.line,
                    expr.column,
                )
            idx = self._validate_index(index, len(container), expr.line, expr.column)
            return container[idx]

        raise self._runtime_error(
            f"Expresión no soportada: {type(expr).__name__}.",
            getattr(expr, "line", 1),
            getattr(expr, "column", 1),
        )

    def _eval_binary(self, expr: BinaryExpr, env: Environment) -> object:
        if expr.op == "and":
            left = self._eval_expr(expr.left, env)
            if not is_truthy(left):
                return left
            return self._eval_expr(expr.right, env)

        if expr.op == "or":
            left = self._eval_expr(expr.left, env)
            if is_truthy(left):
                return left
            return self._eval_expr(expr.right, env)

        left = self._eval_expr(expr.left, env)
        right = self._eval_expr(expr.right, env)
        op = expr.op

        if op == "==":
            return values_equal(left, right)
        if op == "!=":
            return not values_equal(left, right)

        if op in ("<", "<=", ">", ">="):
            if (is_number(left) and is_number(right)) or (
                isinstance(left, str) and isinstance(right, str)
            ):
                if op == "<":
                    return left < right  # type: ignore[operator]
                if op == "<=":
                    return left <= right  # type: ignore[operator]
                if op == ">":
                    return left > right  # type: ignore[operator]
                return left >= right  # type: ignore[operator]
            raise self._runtime_error(
                f"No se pueden comparar '{type_name(left)}' y '{type_name(right)}' con '{op}'.",
                expr.line,
                expr.column,
            )

        if op == "+":
            if is_number(left) and is_number(right):
                return left + right  # type: ignore[operator]
            if isinstance(left, str) and isinstance(right, str):
                return left + right
            if isinstance(left, list) and isinstance(right, list):
                return left + right
            raise self._runtime_error(
                f"No se pueden sumar '{type_name(left)}' y '{type_name(right)}'. "
                "Si quieres unir texto y números, usa str(...).",
                expr.line,
                expr.column,
            )

        if op in ("-", "*", "/", "%"):
            if not (is_number(left) and is_number(right)):
                raise self._runtime_error(
                    f"El operador '{op}' requiere dos números, pero recibió "
                    f"'{type_name(left)}' y '{type_name(right)}'.",
                    expr.line,
                    expr.column,
                )
            if op == "-":
                return left - right  # type: ignore[operator]
            if op == "*":
                return left * right  # type: ignore[operator]
            if right == 0:
                raise self._runtime_error("División por cero.", expr.line, expr.column)
            if op == "/":
                return left / right  # type: ignore[operator]
            return left % right  # type: ignore[operator]

        raise self._runtime_error(f"Operador desconocido '{op}'.", expr.line, expr.column)

    def _eval_call(self, expr: CallExpr, env: Environment) -> object:
        callee = self._eval_expr(expr.callee, env)
        args = [self._eval_expr(arg, env) for arg in expr.args]

        if isinstance(callee, BuiltinFunction):
            return callee.fn(args, expr.line, expr.column)

        if isinstance(callee, HolyPyFunction):
            params = callee.declaration.params
            if len(args) != len(params):
                raise self._runtime_error(
                    f"La función '{callee.declaration.name}' esperaba {len(params)} argumento(s), "
                    f"pero recibió {len(args)}.",
                    expr.line,
                    expr.column,
                )
            call_env = Environment(parent=callee.closure)
            for param_name, arg_value in zip(params, args):
                call_env.define(param_name, arg_value)
            try:
                self._exec_block(callee.declaration.body, call_env)
            except _ReturnSignal as sig:
                return sig.value
            except RecursionError as exc:
                raise self._runtime_error(
                    f"Se superó el límite máximo de recursión al llamar a '{callee.declaration.name}'.",
                    expr.line,
                    expr.column,
                ) from exc
            return None

        raise self._runtime_error(
            f"El valor de tipo '{type_name(callee)}' no es una función invocable.",
            expr.line,
            expr.column,
        )

    def _validate_index(
        self, index: object, length: int, line: int, column: int
    ) -> int:
        if not is_int(index):
            raise self._runtime_error(
                f"El índice debe ser un número entero, no '{type_name(index)}'.",
                line,
                column,
            )
        idx = int(index)  # type: ignore[arg-type]
        if idx < -length or idx >= length:
            raise self._runtime_error(
                f"Índice {idx} fuera de rango (longitud: {length}).",
                line,
                column,
            )
        return idx

    def _runtime_error(self, message: str, line: int, column: int) -> HolyPyRuntimeError:
        source_line = ""
        if 1 <= line <= len(self.source_lines):
            source_line = self.source_lines[line - 1]
        return HolyPyRuntimeError(message, line, column, source_line)

    def _attach_source(self, err: HolyPyRuntimeError) -> HolyPyRuntimeError:
        if not err.source_line and 1 <= err.line <= len(self.source_lines):
            err.source_line = self.source_lines[err.line - 1]
        return err


def run_source(
    source: str,
    interpreter: Interpreter | None = None,
) -> tuple[object, str]:
    """Ejecuta código HolyPy y devuelve `(ultimo_valor, salida_capturada)`."""
    buffer = io.StringIO()
    interp = interpreter if interpreter is not None else Interpreter(stdout=buffer)
    program = parse(source)
    result = interp.execute_program(program, source=source)
    return result, buffer.getvalue()


def run_file(path: str, interpreter: Interpreter | None = None) -> object:
    """Lee un archivo `.hpy` en UTF-8 y lo ejecuta."""
    with open(path, "r", encoding="utf-8") as file:
        source = file.read()
    interp = interpreter if interpreter is not None else Interpreter()
    program = parse(source)
    return interp.execute_program(program, source=source)


if __name__ == "__main__":
    enable_ansi_colors()
    if len(sys.argv) < 2:
        print(
            f"{Palette.GOLD}Uso:{Palette.RESET} {Palette.WHITE}python interpreter.py archivo.hpy{Palette.RESET}"
        )
        sys.exit(1)

    target_path = sys.argv[1]
    try:
        run_file(target_path)
    except (LexerError, ParserError, HolyPyRuntimeError) as err:
        print(err.format_message(use_color=True), file=sys.stderr)
        sys.exit(1)
