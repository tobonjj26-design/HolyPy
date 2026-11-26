"""Pruebas unitarias para la Etapa 2: Parser de HolyPy."""

from pathlib import Path
import unittest

from parser import (
    AssignStmt,
    BinaryExpr,
    CallExpr,
    ExprStmt,
    ForStmt,
    FuncDef,
    IdentifierExpr,
    IfStmt,
    IndexExpr,
    ListExpr,
    LiteralExpr,
    ParserError,
    ReturnStmt,
    UnaryExpr,
    VarDecl,
    WhileStmt,
    parse,
    parse_file,
)


class TestParser(unittest.TestCase):
    def test_operator_precedence(self) -> None:
        prog = parse("var r = 1 + 2 * 3\n")
        decl = prog.statements[0]
        self.assertIsInstance(decl, VarDecl)
        self.assertIsInstance(decl.initializer, BinaryExpr)
        self.assertEqual(decl.initializer.op, "+")
        self.assertEqual(decl.initializer.left, LiteralExpr(1, 1, 9))
        self.assertIsInstance(decl.initializer.right, BinaryExpr)
        self.assertEqual(decl.initializer.right.op, "*")

    def test_unary_and_logical_precedence(self) -> None:
        prog = parse("var ok = not a == 5 and -3 * 2 < 0 or false\n")
        decl = prog.statements[0]
        self.assertIsInstance(decl, VarDecl)
        or_expr = decl.initializer
        self.assertIsInstance(or_expr, BinaryExpr)
        self.assertEqual(or_expr.op, "or")

        and_expr = or_expr.left
        self.assertIsInstance(and_expr, BinaryExpr)
        self.assertEqual(and_expr.op, "and")

        # 'not a == 5' debe ser 'not (a == 5)'
        not_expr = and_expr.left
        self.assertIsInstance(not_expr, UnaryExpr)
        self.assertEqual(not_expr.op, "not")
        self.assertIsInstance(not_expr.operand, BinaryExpr)
        self.assertEqual(not_expr.operand.op, "==")

        # '-3 * 2 < 0' debe ser '((-3) * 2) < 0'
        cmp_expr = and_expr.right
        self.assertIsInstance(cmp_expr, BinaryExpr)
        self.assertEqual(cmp_expr.op, "<")
        mul_expr = cmp_expr.left
        self.assertIsInstance(mul_expr, BinaryExpr)
        self.assertEqual(mul_expr.op, "*")
        self.assertIsInstance(mul_expr.left, UnaryExpr)
        self.assertEqual(mul_expr.left.op, "-")

    def test_chained_comparison_raises_syntax_error(self) -> None:
        with self.assertRaises(ParserError) as ctx:
            parse("if 1 < x < 10:\n    print(x)\n")
        self.assertEqual(ctx.exception.line, 1)
        self.assertIn("encadenar", ctx.exception.message)

        with self.assertRaises(ParserError):
            parse("var ok = a == b != c\n")

    def test_var_decl_and_assignments(self) -> None:
        source = (
            "var vacia\n"
            "var lista = [1, 2, 3]\n"
            "vacia = 10\n"
            "lista[0] = 99\n"
        )
        prog = parse(source)
        self.assertEqual(len(prog.statements), 4)
        self.assertIsInstance(prog.statements[0], VarDecl)
        self.assertIsNone(prog.statements[0].initializer)

        self.assertIsInstance(prog.statements[1], VarDecl)
        self.assertIsInstance(prog.statements[1].initializer, ListExpr)

        assign_var = prog.statements[2]
        self.assertIsInstance(assign_var, AssignStmt)
        self.assertIsInstance(assign_var.target, IdentifierExpr)

        assign_idx = prog.statements[3]
        self.assertIsInstance(assign_idx, AssignStmt)
        self.assertIsInstance(assign_idx.target, IndexExpr)

    def test_invalid_assignment_target_fails(self) -> None:
        with self.assertRaises(ParserError) as ctx1:
            parse("1 + 2 = 3\n")
        self.assertEqual(ctx1.exception.line, 1)

        with self.assertRaises(ParserError) as ctx2:
            parse("f() = 10\n")
        self.assertEqual(ctx2.exception.line, 1)

    def test_control_flow_and_functions(self) -> None:
        source = (
            "func sumar(a, b):\n"
            "    if a > 0:\n"
            "        return a + b\n"
            "    elif a == 0:\n"
            "        return b\n"
            "    else:\n"
            "        return\n"
            "\n"
            "while true:\n"
            "    for x in [1, 2]:\n"
            "        sumar(x, 1)\n"
        )
        prog = parse(source)
        self.assertEqual(len(prog.statements), 2)

        fn = prog.statements[0]
        self.assertIsInstance(fn, FuncDef)
        self.assertEqual(fn.name, "sumar")
        self.assertEqual(fn.params, ["a", "b"])
        self.assertEqual(len(fn.body), 1)

        if_stmt = fn.body[0]
        self.assertIsInstance(if_stmt, IfStmt)
        self.assertEqual(len(if_stmt.branches), 2)
        self.assertIsNotNone(if_stmt.else_body)
        self.assertIsInstance(if_stmt.else_body[0], ReturnStmt)
        self.assertIsNone(if_stmt.else_body[0].value)

        while_stmt = prog.statements[1]
        self.assertIsInstance(while_stmt, WhileStmt)
        for_stmt = while_stmt.body[0]
        self.assertIsInstance(for_stmt, ForStmt)
        self.assertEqual(for_stmt.var_name, "x")
        self.assertIsInstance(for_stmt.body[0], ExprStmt)
        self.assertIsInstance(for_stmt.body[0].expr, CallExpr)

    def test_postfix_chaining(self) -> None:
        prog = parse("matriz[0][1](a, b)[2]\n")
        expr_stmt = prog.statements[0]
        self.assertIsInstance(expr_stmt, ExprStmt)
        outer_idx = expr_stmt.expr
        self.assertIsInstance(outer_idx, IndexExpr)
        call = outer_idx.target
        self.assertIsInstance(call, CallExpr)
        self.assertEqual(len(call.args), 2)
        inner_idx = call.callee
        self.assertIsInstance(inner_idx, IndexExpr)

    def test_syntax_errors_report_accurate_line(self) -> None:
        with self.assertRaises(ParserError) as ctx_colon:
            parse("if true\n    print(1)\n")
        self.assertEqual(ctx_colon.exception.line, 1)

        with self.assertRaises(ParserError) as ctx_indent:
            parse("if true:\nprint(1)\n")
        self.assertEqual(ctx_indent.exception.line, 2)

        with self.assertRaises(ParserError) as ctx_unexpected_indent:
            parse("    var x = 1\n")
        self.assertEqual(ctx_unexpected_indent.exception.line, 1)

        with self.assertRaises(ParserError) as ctx_elif:
            parse("elif true:\n    print(1)\n")
        self.assertEqual(ctx_elif.exception.line, 1)

        with self.assertRaises(ParserError) as ctx_dup_param:
            parse("func f(x, x):\n    return x\n")
        self.assertEqual(ctx_dup_param.exception.line, 1)

    def test_parse_all_examples(self) -> None:
        examples_dir = Path(__file__).resolve().parent.parent / "ejemplos"
        for filename in ("01_hola_temple.hpy", "02_recursion.hpy", "03_criba_listas.hpy"):
            prog = parse_file(str(examples_dir / filename))
            self.assertGreater(len(prog.statements), 0)


if __name__ == "__main__":
    unittest.main()
