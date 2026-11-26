"""Pruebas unitarias para la Etapa 1: Lexer de HolyPy."""

from pathlib import Path
import unittest

from lexer import LexerError, TokenType, tokenize, tokenize_file


class TestLexer(unittest.TestCase):
    def test_empty_and_comments_only(self) -> None:
        source = "# Comentario inicial\n\n   # Otro comentario\n   \n"
        tokens = tokenize(source)
        self.assertEqual([t.type for t in tokens], [TokenType.EOF])

    def test_blank_lines_and_comments_do_not_break_indent(self) -> None:
        source = (
            "if true:\n"
            "\n"
            "  # comentario menos indentado\n"
            "    var x = 10\n"
            "        # comentario mas indentado\n"
            "\n"
            "    print(x)\n"
            "var y = 20\n"
        )
        types = [t.type for t in tokenize(source)]
        self.assertEqual(
            types,
            [
                TokenType.IF,
                TokenType.TRUE,
                TokenType.COLON,
                TokenType.NEWLINE,
                TokenType.INDENT,
                TokenType.VAR,
                TokenType.IDENT,
                TokenType.ASSIGN,
                TokenType.NUMBER,
                TokenType.NEWLINE,
                TokenType.IDENT,
                TokenType.LPAREN,
                TokenType.IDENT,
                TokenType.RPAREN,
                TokenType.NEWLINE,
                TokenType.DEDENT,
                TokenType.VAR,
                TokenType.IDENT,
                TokenType.ASSIGN,
                TokenType.NUMBER,
                TokenType.NEWLINE,
                TokenType.EOF,
            ],
        )

    def test_nested_indent_and_multiple_dedent_at_eof(self) -> None:
        source = (
            "func f():\n"
            "    if true:\n"
            "        return 1"  # Sin salto de línea final
        )
        types = [t.type for t in tokenize(source)]
        self.assertEqual(
            types,
            [
                TokenType.FUNC,
                TokenType.IDENT,
                TokenType.LPAREN,
                TokenType.RPAREN,
                TokenType.COLON,
                TokenType.NEWLINE,
                TokenType.INDENT,
                TokenType.IF,
                TokenType.TRUE,
                TokenType.COLON,
                TokenType.NEWLINE,
                TokenType.INDENT,
                TokenType.RETURN,
                TokenType.NUMBER,
                TokenType.NEWLINE,
                TokenType.DEDENT,
                TokenType.DEDENT,
                TokenType.EOF,
            ],
        )

    def test_keywords_vs_identifiers(self) -> None:
        source = (
            "var func if elif else while for in return and or not true false null "
            "variable funcion formato notif"
        )
        tokens = tokenize(source)
        expected = [
            (TokenType.VAR, "var"),
            (TokenType.FUNC, "func"),
            (TokenType.IF, "if"),
            (TokenType.ELIF, "elif"),
            (TokenType.ELSE, "else"),
            (TokenType.WHILE, "while"),
            (TokenType.FOR, "for"),
            (TokenType.IN, "in"),
            (TokenType.RETURN, "return"),
            (TokenType.AND, "and"),
            (TokenType.OR, "or"),
            (TokenType.NOT, "not"),
            (TokenType.TRUE, "true"),
            (TokenType.FALSE, "false"),
            (TokenType.NULL, "null"),
            (TokenType.IDENT, "variable"),
            (TokenType.IDENT, "funcion"),
            (TokenType.IDENT, "formato"),
            (TokenType.IDENT, "notif"),
            (TokenType.NEWLINE, "\n"),
            (TokenType.EOF, ""),
        ]
        self.assertEqual([(t.type, t.value) for t in tokens], expected)

    def test_numbers_and_strings_utf8(self) -> None:
        source = 'var pi = 3.14\nvar edad = 42\nvar msg = "Hola\\n\\"HolyPy\\" áéíóú"\nvar simple = \'ok\'\n'
        tokens = tokenize(source)
        literals = [(t.type, t.value) for t in tokens if t.type in (TokenType.NUMBER, TokenType.STRING)]
        self.assertEqual(
            literals,
            [
                (TokenType.NUMBER, 3.14),
                (TokenType.NUMBER, 42),
                (TokenType.STRING, 'Hola\n"HolyPy" áéíóú'),
                (TokenType.STRING, "ok"),
            ],
        )

    def test_operators_and_punctuation(self) -> None:
        source = "a + b - c * d / e % f == g != h < i <= j > k >= l = [1, 2]\n"
        types = [t.type for t in tokenize(source)]
        self.assertEqual(
            types,
            [
                TokenType.IDENT, TokenType.PLUS,
                TokenType.IDENT, TokenType.MINUS,
                TokenType.IDENT, TokenType.STAR,
                TokenType.IDENT, TokenType.SLASH,
                TokenType.IDENT, TokenType.PERCENT,
                TokenType.IDENT, TokenType.EQ,
                TokenType.IDENT, TokenType.NEQ,
                TokenType.IDENT, TokenType.LT,
                TokenType.IDENT, TokenType.LTE,
                TokenType.IDENT, TokenType.GT,
                TokenType.IDENT, TokenType.GTE,
                TokenType.IDENT, TokenType.ASSIGN,
                TokenType.LBRACKET, TokenType.NUMBER, TokenType.COMMA, TokenType.NUMBER, TokenType.RBRACKET,
                TokenType.NEWLINE, TokenType.EOF,
            ],
        )

    def test_tokenize_example_files_utf8(self) -> None:
        examples_dir = Path(__file__).resolve().parent.parent / "ejemplos"
        for filename in ("01_hola_temple.hpy", "02_recursion.hpy", "03_criba_listas.hpy"):
            tokens = tokenize_file(str(examples_dir / filename))
            self.assertGreater(len(tokens), 5)
            self.assertEqual(tokens[-1].type, TokenType.EOF)

    def test_errors_report_accurate_line(self) -> None:
        with self.assertRaises(LexerError) as ctx_str:
            tokenize('var x = 1\nvar s = "sin cerrar\n')
        self.assertEqual(ctx_str.exception.line, 2)

        with self.assertRaises(LexerError) as ctx_dedent:
            tokenize("if true:\n    var x = 1\n  var y = 2\n")
        self.assertEqual(ctx_dedent.exception.line, 3)

        with self.assertRaises(LexerError) as ctx_tab:
            tokenize("if true:\n\tvar x = 1\n")
        self.assertEqual(ctx_tab.exception.line, 2)

        with self.assertRaises(LexerError) as ctx_bang:
            tokenize("var ok = !true\n")
        self.assertEqual(ctx_bang.exception.line, 1)
        self.assertIn("not", ctx_bang.exception.message)

        with self.assertRaises(LexerError) as ctx_num:
            tokenize("var x = 1.2.3\n")
        self.assertEqual(ctx_num.exception.line, 1)


if __name__ == "__main__":
    unittest.main()
