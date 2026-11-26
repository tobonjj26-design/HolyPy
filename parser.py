"""Parser (analizador sintáctico) de HolyPy.

Convierte una secuencia de tokens en un Árbol de Sintaxis Abstracta (AST)
mediante descenso recursivo, siguiendo las reglas de precedencia y
estructura de bloques de HolyPy.
"""

from dataclasses import dataclass
import sys

from lexer import (
    Lexer,
    LexerError,
    Palette,
    Token,
    TokenType,
    enable_ansi_colors,
)


# ---------------------------------------------------------------------------
# Nodos del AST
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Expr:
    """Clase base para expresiones."""


@dataclass(frozen=True)
class Stmt:
    """Clase base para sentencias."""


@dataclass(frozen=True)
class Program:
    statements: list[Stmt]


@dataclass(frozen=True)
class LiteralExpr(Expr):
    value: int | float | str | bool | None
    line: int
    column: int


@dataclass(frozen=True)
class IdentifierExpr(Expr):
    name: str
    line: int
    column: int


@dataclass(frozen=True)
class ListExpr(Expr):
    elements: list[Expr]
    line: int
    column: int


@dataclass(frozen=True)
class UnaryExpr(Expr):
    op: str
    operand: Expr
    line: int
    column: int


@dataclass(frozen=True)
class BinaryExpr(Expr):
    op: str
    left: Expr
    right: Expr
    line: int
    column: int


@dataclass(frozen=True)
class CallExpr(Expr):
    callee: Expr
    args: list[Expr]
    line: int
    column: int


@dataclass(frozen=True)
class IndexExpr(Expr):
    target: Expr
    index: Expr
    line: int
    column: int


@dataclass(frozen=True)
class VarDecl(Stmt):
    name: str
    initializer: Expr | None
    line: int
    column: int


@dataclass(frozen=True)
class AssignStmt(Stmt):
    target: IdentifierExpr | IndexExpr
    value: Expr
    line: int
    column: int


@dataclass(frozen=True)
class ReturnStmt(Stmt):
    value: Expr | None
    line: int
    column: int


@dataclass(frozen=True)
class ExprStmt(Stmt):
    expr: Expr
    line: int
    column: int


@dataclass(frozen=True)
class FuncDef(Stmt):
    name: str
    params: list[str]
    body: list[Stmt]
    line: int
    column: int


@dataclass(frozen=True)
class IfStmt(Stmt):
    branches: list[tuple[Expr, list[Stmt]]]
    else_body: list[Stmt] | None
    line: int
    column: int


@dataclass(frozen=True)
class WhileStmt(Stmt):
    condition: Expr
    body: list[Stmt]
    line: int
    column: int


@dataclass(frozen=True)
class ForStmt(Stmt):
    var_name: str
    iterable: Expr
    body: list[Stmt]
    line: int
    column: int


# ---------------------------------------------------------------------------
# Errores sintácticos
# ---------------------------------------------------------------------------


class ParserError(Exception):
    """Error sintáctico amable con ubicación y paleta de HolyPy."""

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
                f"{p.DARK_BLUE_BG}{p.WHITE}{p.BOLD} HolyPy · Error de Sintaxis {p.RESET} "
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

        header = f"[Error de Sintaxis en línea {self.line}, columna {self.column}]"
        if self.source_line:
            pointer = " " * max(self.column - 1, 0) + "^"
            return f"{header} {self.message}\n  {self.line:>3} | {self.source_line}\n      | {pointer}"
        return f"{header} {self.message}"


# ---------------------------------------------------------------------------
# Parser por descenso recursivo
# ---------------------------------------------------------------------------

COMPARISON_TOKENS = (
    TokenType.EQ,
    TokenType.NEQ,
    TokenType.LT,
    TokenType.LTE,
    TokenType.GT,
    TokenType.GTE,
)


class Parser:
    """Construye un AST a partir de los tokens producidos por el Lexer."""

    def __init__(self, tokens: list[Token], source: str = "") -> None:
        self.tokens = tokens
        self.source_lines = source.splitlines() if source else []
        self.pos = 0

    def parse(self) -> Program:
        statements: list[Stmt] = []
        while not self._is_at_end():
            if self._match(TokenType.NEWLINE):
                continue
            statements.append(self._parse_statement())
        return Program(statements)

    # --- Sentencias ---

    def _parse_statement(self) -> Stmt:
        tok = self._peek()
        if tok.type == TokenType.FUNC:
            return self._parse_func_def()
        if tok.type == TokenType.IF:
            return self._parse_if_stmt()
        if tok.type == TokenType.WHILE:
            return self._parse_while_stmt()
        if tok.type == TokenType.FOR:
            return self._parse_for_stmt()
        if tok.type == TokenType.INDENT:
            raise self._error(tok, "Sangría inesperada al inicio de la instrucción.")
        if tok.type == TokenType.ELIF:
            raise self._error(tok, "'elif' debe ir después de un bloque 'if'.")
        if tok.type == TokenType.ELSE:
            raise self._error(tok, "'else' debe ir después de un bloque 'if' o 'elif'.")

        stmt = self._parse_simple_statement()
        self._consume(
            TokenType.NEWLINE,
            "Se esperaba un salto de línea al final de la instrucción.",
        )
        return stmt

    def _parse_simple_statement(self) -> Stmt:
        if self._match(TokenType.VAR):
            return self._parse_var_decl(self._previous())
        if self._match(TokenType.RETURN):
            return self._parse_return_stmt(self._previous())

        expr = self._expression()
        if self._match(TokenType.ASSIGN):
            eq_tok = self._previous()
            if not isinstance(expr, (IdentifierExpr, IndexExpr)):
                raise self._error(
                    eq_tok,
                    "No se puede asignar a esta expresión; usa una variable o un índice como 'lista[0] = valor'.",
                )
            value = self._expression()
            return AssignStmt(expr, value, eq_tok.line, eq_tok.column)

        return ExprStmt(expr, self._expr_line(expr), self._expr_column(expr))

    def _parse_var_decl(self, var_tok: Token) -> VarDecl:
        name_tok = self._consume(
            TokenType.IDENT,
            "Se esperaba el nombre de la variable después de 'var'.",
        )
        initializer: Expr | None = None
        if self._match(TokenType.ASSIGN):
            initializer = self._expression()
        return VarDecl(str(name_tok.value), initializer, var_tok.line, var_tok.column)

    def _parse_return_stmt(self, ret_tok: Token) -> ReturnStmt:
        if self._check(TokenType.NEWLINE) or self._is_at_end():
            return ReturnStmt(None, ret_tok.line, ret_tok.column)
        value = self._expression()
        return ReturnStmt(value, ret_tok.line, ret_tok.column)

    def _parse_func_def(self) -> FuncDef:
        func_tok = self._consume(TokenType.FUNC, "Se esperaba 'func'.")
        name_tok = self._consume(
            TokenType.IDENT,
            "Se esperaba el nombre de la función después de 'func'.",
        )
        self._consume(
            TokenType.LPAREN,
            f"Se esperaba '(' después del nombre de la función '{name_tok.value}'.",
        )

        params: list[str] = []
        if not self._check(TokenType.RPAREN):
            while True:
                param_tok = self._consume(
                    TokenType.IDENT,
                    "Se esperaba el nombre de un parámetro.",
                )
                param_name = str(param_tok.value)
                if param_name in params:
                    raise self._error(
                        param_tok,
                        f"Parámetro duplicado '{param_name}' en la función '{name_tok.value}'.",
                    )
                params.append(param_name)
                if not self._match(TokenType.COMMA):
                    break

        self._consume(TokenType.RPAREN, "Se esperaba ')' después de los parámetros.")
        body = self._parse_suite(f"la función '{name_tok.value}'")
        return FuncDef(str(name_tok.value), params, body, func_tok.line, func_tok.column)

    def _parse_if_stmt(self) -> IfStmt:
        if_tok = self._consume(TokenType.IF, "Se esperaba 'if'.")
        branches: list[tuple[Expr, list[Stmt]]] = []

        condition = self._expression()
        body = self._parse_suite("el bloque 'if'")
        branches.append((condition, body))

        while self._match(TokenType.ELIF):
            elif_cond = self._expression()
            elif_body = self._parse_suite("el bloque 'elif'")
            branches.append((elif_cond, elif_body))

        else_body: list[Stmt] | None = None
        if self._match(TokenType.ELSE):
            else_body = self._parse_suite("el bloque 'else'")

        return IfStmt(branches, else_body, if_tok.line, if_tok.column)

    def _parse_while_stmt(self) -> WhileStmt:
        while_tok = self._consume(TokenType.WHILE, "Se esperaba 'while'.")
        condition = self._expression()
        body = self._parse_suite("el bucle 'while'")
        return WhileStmt(condition, body, while_tok.line, while_tok.column)

    def _parse_for_stmt(self) -> ForStmt:
        for_tok = self._consume(TokenType.FOR, "Se esperaba 'for'.")
        var_tok = self._consume(
            TokenType.IDENT,
            "Se esperaba el nombre de la variable después de 'for'.",
        )
        self._consume(TokenType.IN, "Se esperaba 'in' en el bucle 'for'.")
        iterable = self._expression()
        body = self._parse_suite("el bucle 'for'")
        return ForStmt(str(var_tok.value), iterable, body, for_tok.line, for_tok.column)

    def _parse_suite(self, context: str) -> list[Stmt]:
        self._consume(TokenType.COLON, f"Se esperaba ':' al final de {context}.")
        self._consume(TokenType.NEWLINE, f"Se esperaba un salto de línea después de ':' en {context}.")
        self._consume(TokenType.INDENT, f"Se esperaba un bloque indentado dentro de {context}.")

        statements: list[Stmt] = []
        while not self._check(TokenType.DEDENT) and not self._is_at_end():
            statements.append(self._parse_statement())

        if not statements:
            tok = self._peek()
            raise self._error(tok, f"El bloque de {context} no puede estar vacío.")

        self._consume(TokenType.DEDENT, f"Se esperaba el cierre de sangría de {context}.")
        return statements

    # --- Expresiones por precedencia ---

    def _expression(self) -> Expr:
        return self._logic_or()

    def _logic_or(self) -> Expr:
        expr = self._logic_and()
        while self._match(TokenType.OR):
            op = self._previous()
            right = self._logic_and()
            expr = BinaryExpr("or", expr, right, op.line, op.column)
        return expr

    def _logic_and(self) -> Expr:
        expr = self._logic_not()
        while self._match(TokenType.AND):
            op = self._previous()
            right = self._logic_not()
            expr = BinaryExpr("and", expr, right, op.line, op.column)
        return expr

    def _logic_not(self) -> Expr:
        if self._match(TokenType.NOT):
            op = self._previous()
            operand = self._logic_not()
            return UnaryExpr("not", operand, op.line, op.column)
        return self._comparison()

    def _comparison(self) -> Expr:
        expr = self._addition()
        if self._match(*COMPARISON_TOKENS):
            op = self._previous()
            right = self._addition()
            if self._check(*COMPARISON_TOKENS):
                bad = self._peek()
                raise self._error(
                    bad,
                    "No se pueden encadenar comparaciones como 'a < b < c'. "
                    "Usa 'and', por ejemplo: 'a < b and b < c'.",
                )
            expr = BinaryExpr(str(op.value), expr, right, op.line, op.column)
        return expr

    def _addition(self) -> Expr:
        expr = self._multiplication()
        while self._match(TokenType.PLUS, TokenType.MINUS):
            op = self._previous()
            right = self._multiplication()
            expr = BinaryExpr(str(op.value), expr, right, op.line, op.column)
        return expr

    def _multiplication(self) -> Expr:
        expr = self._unary()
        while self._match(TokenType.STAR, TokenType.SLASH, TokenType.PERCENT):
            op = self._previous()
            right = self._unary()
            expr = BinaryExpr(str(op.value), expr, right, op.line, op.column)
        return expr

    def _unary(self) -> Expr:
        if self._match(TokenType.MINUS):
            op = self._previous()
            operand = self._unary()
            return UnaryExpr("-", operand, op.line, op.column)
        return self._postfix()

    def _postfix(self) -> Expr:
        expr = self._primary()
        while True:
            if self._match(TokenType.LPAREN):
                lparen = self._previous()
                args: list[Expr] = []
                if not self._check(TokenType.RPAREN):
                    while True:
                        args.append(self._expression())
                        if not self._match(TokenType.COMMA):
                            break
                self._consume(TokenType.RPAREN, "Se esperaba ')' después de los argumentos.")
                expr = CallExpr(expr, args, lparen.line, lparen.column)
            elif self._match(TokenType.LBRACKET):
                lbracket = self._previous()
                index = self._expression()
                self._consume(TokenType.RBRACKET, "Se esperaba ']' después del índice.")
                expr = IndexExpr(expr, index, lbracket.line, lbracket.column)
            else:
                break
        return expr

    def _primary(self) -> Expr:
        tok = self._peek()

        if self._match(TokenType.NUMBER, TokenType.STRING):
            return LiteralExpr(tok.value, tok.line, tok.column)  # type: ignore[arg-type]
        if self._match(TokenType.TRUE):
            return LiteralExpr(True, tok.line, tok.column)
        if self._match(TokenType.FALSE):
            return LiteralExpr(False, tok.line, tok.column)
        if self._match(TokenType.NULL):
            return LiteralExpr(None, tok.line, tok.column)
        if self._match(TokenType.IDENT):
            return IdentifierExpr(str(tok.value), tok.line, tok.column)

        if self._match(TokenType.LPAREN):
            expr = self._expression()
            self._consume(TokenType.RPAREN, "Se esperaba ')' para cerrar la expresión.")
            return expr

        if self._match(TokenType.LBRACKET):
            elements: list[Expr] = []
            if not self._check(TokenType.RBRACKET):
                while True:
                    elements.append(self._expression())
                    if not self._match(TokenType.COMMA):
                        break
            self._consume(TokenType.RBRACKET, "Se esperaba ']' para cerrar la lista.")
            return ListExpr(elements, tok.line, tok.column)

        raise self._error(tok, f"Se esperaba una expresión, pero se encontró {self._describe_token(tok)}.")

    # --- Utilidades del flujo de tokens ---

    def _match(self, *types: TokenType) -> bool:
        for token_type in types:
            if self._check(token_type):
                self._advance()
                return True
        return False

    def _consume(self, token_type: TokenType, message: str) -> Token:
        if self._check(token_type):
            return self._advance()
        raise self._error(self._peek(), message)

    def _check(self, *types: TokenType) -> bool:
        return self._peek().type in types

    def _advance(self) -> Token:
        if not self._is_at_end():
            self.pos += 1
        return self._previous()

    def _is_at_end(self) -> bool:
        return self._peek().type == TokenType.EOF

    def _peek(self) -> Token:
        return self.tokens[self.pos]

    def _previous(self) -> Token:
        return self.tokens[self.pos - 1]

    def _error(self, token: Token, message: str) -> ParserError:
        source_line = ""
        if 1 <= token.line <= len(self.source_lines):
            source_line = self.source_lines[token.line - 1]
        return ParserError(message, token.line, token.column, source_line)

    def _describe_token(self, token: Token) -> str:
        if token.type == TokenType.EOF:
            return "el final del archivo"
        if token.type == TokenType.NEWLINE:
            return "un salto de línea"
        if token.type == TokenType.INDENT:
            return "un aumento de sangría"
        if token.type == TokenType.DEDENT:
            return "un cierre de bloque"
        return f"'{token.value}'"

    def _expr_line(self, expr: Expr) -> int:
        return getattr(expr, "line", 1)

    def _expr_column(self, expr: Expr) -> int:
        return getattr(expr, "column", 1)


def parse(source: str) -> Program:
    """Analiza texto de código HolyPy y devuelve su AST."""
    tokens = Lexer(source).tokenize()
    return Parser(tokens, source=source).parse()


def parse_file(path: str) -> Program:
    """Lee un archivo `.hpy` en UTF-8 y devuelve su AST."""
    with open(path, "r", encoding="utf-8") as file:
        return parse(file.read())


def format_ast(node: object, indent: int = 0) -> str:
    """Representación legible del AST para inspección en terminal."""
    pad = "  " * indent
    if isinstance(node, Program):
        lines = [f"{pad}Program"]
        for stmt in node.statements:
            lines.append(format_ast(stmt, indent + 1))
        return "\n".join(lines)
    if isinstance(node, list):
        if not node:
            return f"{pad}[]"
        return "\n".join(format_ast(item, indent) for item in node)
    if isinstance(node, tuple):
        cond, body = node
        return f"{pad}Branch\n{format_ast(cond, indent + 1)}\n{format_ast(body, indent + 1)}"
    if hasattr(node, "__dataclass_fields__"):
        name = type(node).__name__
        fields = [
            f for f in node.__dataclass_fields__ if f not in ("line", "column")
        ]
        simple_parts = []
        nested_parts = []
        for field_name in fields:
            val = getattr(node, field_name)
            if isinstance(val, (Expr, Stmt, list, tuple)):
                nested_parts.append((field_name, val))
            else:
                simple_parts.append(f"{field_name}={val!r}")
        header = f"{pad}{name}({', '.join(simple_parts)})"
        if not nested_parts:
            return header
        lines = [header]
        for field_name, val in nested_parts:
            lines.append(f"{pad}  .{field_name}:")
            lines.append(format_ast(val, indent + 2))
        return "\n".join(lines)
    return f"{pad}{node!r}"


if __name__ == "__main__":
    enable_ansi_colors()
    if len(sys.argv) < 2:
        print(
            f"{Palette.GOLD}Uso:{Palette.RESET} {Palette.WHITE}python parser.py archivo.hpy{Palette.RESET}"
        )
        sys.exit(1)

    target_path = sys.argv[1]
    try:
        ast = parse_file(target_path)
    except (LexerError, ParserError) as err:
        print(err.format_message(use_color=True), file=sys.stderr)
        sys.exit(1)

    print(
        f"{Palette.DARK_BLUE_BG}{Palette.WHITE}{Palette.BOLD} AST de {target_path} {Palette.RESET}"
    )
    print(f"{Palette.WHITE}{format_ast(ast)}{Palette.RESET}")
