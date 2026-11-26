"""Punto de entrada de HolyPy: ejecución de archivos `.hpy` y REPL interactivo."""

import io
import os
import sys
from typing import TextIO

from interpreter import (
    HolyPyRuntimeError,
    Interpreter,
    format_value,
)
from lexer import (
    Lexer,
    LexerError,
    Palette,
    TokenType,
    enable_ansi_colors,
)
from parser import ExprStmt, Parser, ParserError


REPL_HELP = """Comandos del REPL de HolyPy:
  ayuda / help   Muestra esta guía rápida.
  salir / exit   Sale del intérprete interactivo.

Consejos:
  - Escribe instrucciones sueltas como en Python o HolyC (ej. var x = 10).
  - Si una línea termina en ':', escribe el bloque indentado y pulsa
    Enter en una línea vacía para ejecutarlo.
  - Pulsa Ctrl+C para cancelar un bloque sin salir del REPL."""


def _ends_with_colon(line: str) -> bool:
    """Indica si una línea válida termina abriendo un bloque con ':'."""
    tokens = Lexer(line).tokenize()
    meaningful = [
        tok
        for tok in tokens
        if tok.type not in (TokenType.NEWLINE, TokenType.EOF, TokenType.INDENT, TokenType.DEDENT)
    ]
    return bool(meaningful) and meaningful[-1].type == TokenType.COLON


def _banner(use_color: bool) -> str:
    if use_color:
        p = Palette
        return (
            f"{p.DARK_BLUE_BG}{p.GOLD}{p.BOLD}  HolyPy 1.0  {p.RESET}"
            f"{p.DARK_BLUE_BG}{p.WHITE}  Sencillo como Python, directo como HolyC  {p.RESET}\n"
            f"{p.WHITE}Escribe {p.GOLD}ayuda{p.WHITE} para ver comandos o "
            f"{p.GOLD}salir{p.WHITE} para terminar.{p.RESET}"
        )
    return (
        "HolyPy 1.0 - Sencillo como Python, directo como HolyC\n"
        "Escribe 'ayuda' para ver comandos o 'salir' para terminar."
    )


def _prompt_text(continuation: bool, use_color: bool) -> str:
    if use_color:
        p = Palette
        if continuation:
            return f"{p.DARK_BLUE}...     {p.RESET}"
        return f"{p.GOLD}{p.BOLD}holypy>{p.RESET} "
    return "...     " if continuation else "holypy> "


class ReplSession:
    """Sesión interactiva del REPL de HolyPy."""

    def __init__(
        self,
        stdin: TextIO | None = None,
        stdout: TextIO | None = None,
        stderr: TextIO | None = None,
        use_color: bool = True,
    ) -> None:
        self.stdin = stdin if stdin is not None else sys.stdin
        self.stdout = stdout if stdout is not None else sys.stdout
        self.stderr = stderr if stderr is not None else sys.stderr
        self.use_color = use_color
        self.interpreter = Interpreter(stdout=self.stdout, input_fn=self._repl_input)

    def _repl_input(self, prompt: str) -> str:
        if prompt:
            self.stdout.write(prompt)
            self.stdout.flush()
        line = self.stdin.readline()
        if line == "":
            raise EOFError
        return line.rstrip("\r\n")

    def _write_out(self, text: str) -> None:
        self.stdout.write(text + "\n")
        self.stdout.flush()

    def _write_err(self, text: str) -> None:
        self.stderr.write(text + "\n")
        self.stderr.flush()

    def _read_line(self, continuation: bool) -> str | None:
        prompt = _prompt_text(continuation, self.use_color)
        if self.stdin is sys.stdin:
            try:
                return input(prompt)
            except EOFError:
                return None

        self.stdout.write(prompt)
        self.stdout.flush()
        raw = self.stdin.readline()
        if raw == "":
            return None
        return raw.rstrip("\r\n")

    def _execute_chunk(self, source: str) -> None:
        try:
            tokens = Lexer(source).tokenize()
            program = Parser(tokens, source=source).parse()
            result = self.interpreter.execute_program(program, source=source)
        except (LexerError, ParserError, HolyPyRuntimeError) as err:
            self._write_err(err.format_message(use_color=self.use_color))
            return

        if (
            program.statements
            and isinstance(program.statements[-1], ExprStmt)
            and result is not None
        ):
            rendered = format_value(result, quote_strings=True)
            if self.use_color:
                self._write_out(f"{Palette.GOLD}{rendered}{Palette.RESET}")
            else:
                self._write_out(rendered)

    def run(self) -> int:
        self._write_out(_banner(self.use_color))
        buffer: list[str] = []

        while True:
            try:
                line = self._read_line(continuation=bool(buffer))
            except KeyboardInterrupt:
                buffer.clear()
                self._write_out("")
                msg = "Bloque cancelado. Sigamos."
                self._write_out(
                    f"{Palette.GOLD}{msg}{Palette.RESET}" if self.use_color else msg
                )
                continue

            if line is None:
                if buffer:
                    self._write_out("")
                    self._execute_chunk("\n".join(buffer) + "\n")
                    buffer.clear()
                else:
                    self._write_out("")
                self._farewell()
                return 0

            if not buffer:
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                lowered = stripped.lower()
                if lowered in ("salir", "exit", "quit"):
                    self._farewell()
                    return 0
                if lowered in ("ayuda", "help"):
                    if self.use_color:
                        self._write_out(f"{Palette.WHITE}{REPL_HELP}{Palette.RESET}")
                    else:
                        self._write_out(REPL_HELP)
                    continue

                try:
                    opens_block = _ends_with_colon(line)
                except LexerError as err:
                    self._write_err(err.format_message(use_color=self.use_color))
                    continue

                if opens_block:
                    buffer.append(line)
                else:
                    self._execute_chunk(line + "\n")
            else:
                if line.strip() == "":
                    source = "\n".join(buffer) + "\n"
                    buffer.clear()
                    self._execute_chunk(source)
                else:
                    buffer.append(line)

    def _farewell(self) -> None:
        msg = "¡Que tu código camine en la luz! Hasta pronto."
        if self.use_color:
            self._write_out(f"{Palette.GOLD}{msg}{Palette.RESET}")
        else:
            self._write_out(msg)


def run_script_file(
    path: str,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    use_color: bool = True,
) -> int:
    """Lee y ejecuta un archivo `.hpy` en UTF-8."""
    out = stdout if stdout is not None else sys.stdout
    err_stream = stderr if stderr is not None else sys.stderr

    if not os.path.isfile(path):
        msg = f"No encontré el archivo '{path}'. Verifica la ruta e inténtalo de nuevo."
        if use_color:
            err_stream.write(
                f"{Palette.DARK_BLUE_BG}{Palette.WHITE}{Palette.BOLD} HolyPy · Archivo no encontrado {Palette.RESET}\n"
                f"{Palette.WHITE}{msg}{Palette.RESET}\n"
            )
        else:
            err_stream.write(f"[Error] {msg}\n")
        return 1

    try:
        with open(path, "r", encoding="utf-8") as file:
            source = file.read()
        tokens = Lexer(source).tokenize()
        program = Parser(tokens, source=source).parse()
        Interpreter(stdout=out).execute_program(program, source=source)
    except OSError as exc:
        err_stream.write(f"No se pudo leer '{path}': {exc}\n")
        return 1
    except (LexerError, ParserError, HolyPyRuntimeError) as exc:
        err_stream.write(exc.format_message(use_color=use_color) + "\n")
        return 1

    return 0


def main(
    argv: list[str] | None = None,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    use_color: bool | None = None,
) -> int:
    """Punto de entrada CLI de HolyPy."""
    enable_ansi_colors()
    args = argv if argv is not None else sys.argv
    out = stdout if stdout is not None else sys.stdout
    err = stderr if stderr is not None else sys.stderr
    color = True if use_color is None else use_color

    if len(args) == 1:
        return ReplSession(
            stdin=stdin,
            stdout=out,
            stderr=err,
            use_color=color,
        ).run()

    if len(args) == 2:
        arg = args[1]
        if arg in ("-h", "--help"):
            usage = (
                "Uso:\n"
                "  python main.py               Inicia el REPL interactivo de HolyPy\n"
                "  python main.py programa.hpy  Ejecuta un archivo HolyPy (.hpy)"
            )
            out.write(
                f"{Palette.WHITE}{usage}{Palette.RESET}\n" if color else usage + "\n"
            )
            return 0
        return run_script_file(arg, stdout=out, stderr=err, use_color=color)

    msg = "Demasiados argumentos. Usa: python main.py [programa.hpy]"
    err.write(f"{Palette.GOLD}{msg}{Palette.RESET}\n" if color else msg + "\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
