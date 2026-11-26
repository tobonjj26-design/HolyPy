"""Lexer (analizador léxico) de HolyPy.

Convierte código fuente `.hpy` en una secuencia de tokens, incluyendo
manejo de indentación significativa (INDENT / DEDENT / NEWLINE) e
ignorando líneas en blanco y comentarios.
"""

from dataclasses import dataclass
from enum import Enum, auto
import os
import sys


def enable_ansi_colors() -> None:
    """Activa el soporte de códigos ANSI en terminales de Windows."""
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        enable_vt = 0x0004
        for handle_id in (-11, -12):  # STD_OUTPUT_HANDLE, STD_ERROR_HANDLE
            handle = kernel32.GetStdHandle(handle_id)
            if handle and handle != -1:
                mode = ctypes.c_uint32()
                if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                    kernel32.SetConsoleMode(handle, mode.value | enable_vt)
    except Exception:
        # Si la terminal no soporta ConsoleMode (por ejemplo, salida redirigida),
        # continuamos sin fallar.
        pass


class Palette:
    """Paleta oficial de HolyPy: dorado, blanco y azul oscuro."""

    GOLD = "\033[93m"
    WHITE = "\033[97m"
    DARK_BLUE = "\033[34m"
    DARK_BLUE_BG = "\033[44m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RESET = "\033[0m"


class TokenType(Enum):
    # Palabras clave
    VAR = auto()
    FUNC = auto()
    IF = auto()
    ELIF = auto()
    ELSE = auto()
    WHILE = auto()
    FOR = auto()
    IN = auto()
    RETURN = auto()
    AND = auto()
    OR = auto()
    NOT = auto()
    TRUE = auto()
    FALSE = auto()
    NULL = auto()

    # Literales e identificadores
    NUMBER = auto()
    STRING = auto()
    IDENT = auto()

    # Operadores y puntuación
    PLUS = auto()
    MINUS = auto()
    STAR = auto()
    SLASH = auto()
    PERCENT = auto()
    ASSIGN = auto()
    EQ = auto()
    NEQ = auto()
    LT = auto()
    LTE = auto()
    GT = auto()
    GTE = auto()
    LPAREN = auto()
    RPAREN = auto()
    LBRACKET = auto()
    RBRACKET = auto()
    COLON = auto()
    COMMA = auto()

    # Estructura e indentación
    NEWLINE = auto()
    INDENT = auto()
    DEDENT = auto()
    EOF = auto()


KEYWORDS: dict[str, TokenType] = {
    "var": TokenType.VAR,
    "func": TokenType.FUNC,
    "if": TokenType.IF,
    "elif": TokenType.ELIF,
    "else": TokenType.ELSE,
    "while": TokenType.WHILE,
    "for": TokenType.FOR,
    "in": TokenType.IN,
    "return": TokenType.RETURN,
    "and": TokenType.AND,
    "or": TokenType.OR,
    "not": TokenType.NOT,
    "true": TokenType.TRUE,
    "false": TokenType.FALSE,
    "null": TokenType.NULL,
}

TWO_CHAR_OPERATORS: dict[str, TokenType] = {
    "==": TokenType.EQ,
    "!=": TokenType.NEQ,
    "<=": TokenType.LTE,
    ">=": TokenType.GTE,
}

ONE_CHAR_TOKENS: dict[str, TokenType] = {
    "+": TokenType.PLUS,
    "-": TokenType.MINUS,
    "*": TokenType.STAR,
    "/": TokenType.SLASH,
    "%": TokenType.PERCENT,
    "=": TokenType.ASSIGN,
    "<": TokenType.LT,
    ">": TokenType.GT,
    "(": TokenType.LPAREN,
    ")": TokenType.RPAREN,
    "[": TokenType.LBRACKET,
    "]": TokenType.RBRACKET,
    ":": TokenType.COLON,
    ",": TokenType.COMMA,
}

STRING_ESCAPES: dict[str, str] = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "\\": "\\",
    '"': '"',
    "'": "'",
}


@dataclass(frozen=True)
class Token:
    type: TokenType
    value: object
    line: int
    column: int

    def __repr__(self) -> str:
        return f"Token({self.type.name}, {self.value!r}, L{self.line}:C{self.column})"


class LexerError(Exception):
    """Error léxico amable con ubicación exacta y colores de HolyPy."""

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
                f"{p.DARK_BLUE_BG}{p.WHITE}{p.BOLD} HolyPy · Error Léxico {p.RESET} "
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

        header = f"[Error Léxico en línea {self.line}, columna {self.column}]"
        if self.source_line:
            pointer = " " * max(self.column - 1, 0) + "^"
            return f"{header} {self.message}\n  {self.line:>3} | {self.source_line}\n      | {pointer}"
        return f"{header} {self.message}"


class Lexer:
    """Transforma código fuente HolyPy en una lista de Tokens."""

    def __init__(self, source: str) -> None:
        self.source = source
        self.lines = source.splitlines()
        self.indent_stack: list[int] = [0]
        self.tokens: list[Token] = []

    def tokenize(self) -> list[Token]:
        """Analiza todo el código fuente y devuelve la lista de tokens."""
        self.indent_stack = [0]
        self.tokens = []

        for line_num, raw_line in enumerate(self.lines, start=1):
            self._tokenize_line(raw_line, line_num)

        eof_line = len(self.lines) + 1
        while len(self.indent_stack) > 1:
            self.indent_stack.pop()
            self.tokens.append(Token(TokenType.DEDENT, "", eof_line, 1))

        self.tokens.append(Token(TokenType.EOF, "", eof_line, 1))
        return self.tokens

    def _tokenize_line(self, line: str, line_num: int) -> None:
        indent, pos = self._measure_indent(line, line_num)

        # Ignora líneas en blanco y líneas que solo tienen comentarios.
        if pos >= len(line) or line[pos] == "#":
            return

        self._emit_indentation_tokens(indent, line_num, line)

        while pos < len(line):
            ch = line[pos]

            if ch == " ":
                pos += 1
                continue

            if ch == "\t":
                raise LexerError(
                    "Tabulación inesperada en medio de la línea; usa espacios.",
                    line_num,
                    pos + 1,
                    line,
                )

            if ch == "#":
                break

            if ch in ('"', "'"):
                token, pos = self._read_string(line, line_num, pos)
                self.tokens.append(token)
                continue

            if ch.isdigit():
                token, pos = self._read_number(line, line_num, pos)
                self.tokens.append(token)
                continue

            if ch.isalpha() or ch == "_":
                token, pos = self._read_identifier(line, line_num, pos)
                self.tokens.append(token)
                continue

            two_char = line[pos : pos + 2]
            if two_char in TWO_CHAR_OPERATORS:
                self.tokens.append(
                    Token(TWO_CHAR_OPERATORS[two_char], two_char, line_num, pos + 1)
                )
                pos += 2
                continue

            if ch in ONE_CHAR_TOKENS:
                self.tokens.append(
                    Token(ONE_CHAR_TOKENS[ch], ch, line_num, pos + 1)
                )
                pos += 1
                continue

            raise self._unexpected_char_error(ch, line_num, pos + 1, line)

        self.tokens.append(Token(TokenType.NEWLINE, "\n", line_num, len(line) + 1))

    def _measure_indent(self, line: str, line_num: int) -> tuple[int, int]:
        pos = 0
        while pos < len(line):
            if line[pos] == " ":
                pos += 1
            elif line[pos] == "\t":
                # Solo rechazamos tabulaciones si la línea contiene código real.
                stripped = line.lstrip(" \t")
                if stripped and not stripped.startswith("#"):
                    raise LexerError(
                        "Usa espacios en lugar de tabulaciones para la sangría.",
                        line_num,
                        pos + 1,
                        line,
                    )
                return 0, len(line)
            else:
                break
        return pos, pos

    def _emit_indentation_tokens(self, indent: int, line_num: int, line: str) -> None:
        current = self.indent_stack[-1]
        if indent > current:
            self.indent_stack.append(indent)
            self.tokens.append(Token(TokenType.INDENT, "", line_num, 1))
        elif indent < current:
            while indent < self.indent_stack[-1]:
                self.indent_stack.pop()
                self.tokens.append(Token(TokenType.DEDENT, "", line_num, 1))
            if indent != self.indent_stack[-1]:
                raise LexerError(
                    f"Sangría inconsistente ({indent} espacios); no coincide con ningún bloque anterior.",
                    line_num,
                    1,
                    line,
                )

    def _read_string(self, line: str, line_num: int, start: int) -> tuple[Token, int]:
        quote = line[start]
        pos = start + 1
        chars: list[str] = []

        while pos < len(line):
            ch = line[pos]
            if ch == quote:
                return Token(TokenType.STRING, "".join(chars), line_num, start + 1), pos + 1

            if ch == "\\":
                pos += 1
                if pos >= len(line):
                    break
                esc = line[pos]
                if esc in STRING_ESCAPES:
                    chars.append(STRING_ESCAPES[esc])
                else:
                    chars.append("\\" + esc)
                pos += 1
                continue

            chars.append(ch)
            pos += 1

        raise LexerError(
            f"Texto sin cerrar: falta la comilla de cierre ({quote}).",
            line_num,
            start + 1,
            line,
        )

    def _read_number(self, line: str, line_num: int, start: int) -> tuple[Token, int]:
        pos = start
        has_dot = False

        while pos < len(line):
            ch = line[pos]
            if ch.isdigit():
                pos += 1
            elif ch == ".":
                if has_dot:
                    raise LexerError(
                        "Número mal formado: tiene más de un punto decimal.",
                        line_num,
                        pos + 1,
                        line,
                    )
                if pos + 1 >= len(line) or not line[pos + 1].isdigit():
                    raise LexerError(
                        "Número decimal incompleto después del punto.",
                        line_num,
                        pos + 1,
                        line,
                    )
                has_dot = True
                pos += 1
            else:
                break

        if pos < len(line) and (line[pos].isalpha() or line[pos] == "_"):
            raise LexerError(
                "Número inválido: no puede ir pegado a letras o guiones bajos.",
                line_num,
                pos + 1,
                line,
            )

        raw = line[start:pos]
        value: int | float = float(raw) if has_dot else int(raw)
        return Token(TokenType.NUMBER, value, line_num, start + 1), pos

    def _read_identifier(self, line: str, line_num: int, start: int) -> tuple[Token, int]:
        pos = start
        while pos < len(line) and (line[pos].isalnum() or line[pos] == "_"):
            pos += 1
        word = line[start:pos]
        token_type = KEYWORDS.get(word, TokenType.IDENT)
        return Token(token_type, word, line_num, start + 1), pos

    def _unexpected_char_error(
        self, ch: str, line_num: int, column: int, line: str
    ) -> LexerError:
        hints = {
            "!": "Carácter inesperado '!'. En HolyPy usa 'not' para negar o '!=' para comparar.",
            "{": "HolyPy no usa llaves '{'; inicia bloques con ':' y sangría.",
            "}": "HolyPy no usa llaves '}'; cierra bloques reduciendo la sangría.",
            ";": "HolyPy no usa ';'; cada instrucción termina con un salto de línea.",
        }
        message = hints.get(ch, f"Carácter inesperado '{ch}'.")
        return LexerError(message, line_num, column, line)


def tokenize(source: str) -> list[Token]:
    """Atajo para convertir un string de código HolyPy en tokens."""
    return Lexer(source).tokenize()


def tokenize_file(path: str) -> list[Token]:
    """Lee un archivo `.hpy` en UTF-8 y devuelve sus tokens."""
    with open(path, "r", encoding="utf-8") as file:
        return tokenize(file.read())


if __name__ == "__main__":
    enable_ansi_colors()
    if len(sys.argv) < 2:
        print(
            f"{Palette.GOLD}Uso:{Palette.RESET} {Palette.WHITE}python lexer.py archivo.hpy{Palette.RESET}"
        )
        sys.exit(1)

    target_path = sys.argv[1]
    try:
        result_tokens = tokenize_file(target_path)
    except LexerError as err:
        print(err.format_message(use_color=True), file=sys.stderr)
        sys.exit(1)

    print(
        f"{Palette.DARK_BLUE_BG}{Palette.WHITE}{Palette.BOLD} Tokens de {target_path} {Palette.RESET}"
    )
    for tok in result_tokens:
        print(
            f"  {Palette.DARK_BLUE}L{tok.line:<3} C{tok.column:<3}{Palette.RESET} "
            f"{Palette.GOLD}{tok.type.name:<10}{Palette.RESET} "
            f"{Palette.WHITE}{tok.value!r}{Palette.RESET}"
        )
