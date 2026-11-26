"""Pruebas unitarias para la Etapa 3: Intérprete de HolyPy."""

import io
from pathlib import Path
import unittest

from interpreter import HolyPyRuntimeError, Interpreter, run_file, run_source


class TestInterpreter(unittest.TestCase):
    def test_truthiness_rules(self) -> None:
        source = (
            "var falsos = [false, null, 0, 0.0, \"\", []]\n"
            "for v in falsos:\n"
            "    if v:\n"
            "        print(\"ERROR_FALSY\", v)\n"
            "    else:\n"
            "        print(\"OK_FALSY\")\n"
            "\n"
            "var verdaderos = [true, 1, -5, \"0\", [false], [0]]\n"
            "for v in verdaderos:\n"
            "    if v:\n"
            "        print(\"OK_TRUTHY\")\n"
            "    else:\n"
            "        print(\"ERROR_TRUTHY\", v)\n"
        )
        _, out = run_source(source)
        lines = out.strip().splitlines()
        self.assertEqual(lines, ["OK_FALSY"] * 6 + ["OK_TRUTHY"] * 6)

    def test_lexical_scoping_and_closures(self) -> None:
        source = (
            "var x = 10\n"
            "func crear_sumador():\n"
            "    var x = 100\n"
            "    func mostrar():\n"
            "        print(x)\n"
            "        x = x + 5\n"
            "    return mostrar\n"
            "\n"
            "var f = crear_sumador()\n"
            "f()\n"
            "f()\n"
            "print(x)\n"
        )
        _, out = run_source(source)
        self.assertEqual(out.strip().splitlines(), ["100", "105", "10"])

    def test_assignment_requires_existing_var(self) -> None:
        with self.assertRaises(HolyPyRuntimeError) as ctx:
            run_source("func f():\n    no_existe = 42\nf()\n")
        self.assertEqual(ctx.exception.line, 2)
        self.assertIn("var", ctx.exception.message)

    def test_recursion_keeps_independent_locals(self) -> None:
        source = (
            "func suma_hasta(n):\n"
            "    if n <= 0:\n"
            "        return 0\n"
            "    var parcial = suma_hasta(n - 1)\n"
            "    return n + parcial\n"
            "\n"
            "print(suma_hasta(5))\n"
        )
        _, out = run_source(source)
        self.assertEqual(out.strip(), "15")

    def test_short_circuit_and_or(self) -> None:
        source = (
            "var a = false and (1 / 0 == 0)\n"
            "var b = true or (1 / 0 == 0)\n"
            "print(a, b)\n"
        )
        _, out = run_source(source)
        self.assertEqual(out.strip(), "false true")

    def test_lists_strings_and_builtins(self) -> None:
        source = (
            "var nums = [10, 20]\n"
            "append(nums, 30)\n"
            "nums[1] = 99\n"
            "print(len(nums), nums[1], nums[-1])\n"
            "var texto = \"Holy\"\n"
            "var chars = []\n"
            "for c in texto:\n"
            "    append(chars, c)\n"
            "print(chars, str(42) + \"!\", int(\"7\") + 3)\n"
        )
        _, out = run_source(source)
        self.assertEqual(
            out.strip().splitlines(),
            ["3 99 30", "['H', 'o', 'l', 'y'] 42! 10"],
        )

    def test_input_builtin(self) -> None:
        buffer = io.StringIO()
        interp = Interpreter(stdout=buffer, input_fn=lambda prompt: "Temple")
        run_source('var u = input("Nombre: ")\nprint("Hola", u)\n', interp)
        self.assertEqual(buffer.getvalue().strip(), "Hola Temple")

    def test_bool_is_not_number(self) -> None:
        _, out = run_source("print(true == 1, false == 0, 5 == 5.0)\n")
        self.assertEqual(out.strip(), "false false true")

        with self.assertRaises(HolyPyRuntimeError):
            run_source("var x = true + 1\n")

    def test_runtime_errors_report_accurate_line(self) -> None:
        with self.assertRaises(HolyPyRuntimeError) as ctx_div:
            run_source("var a = 10\nvar b = a / 0\n")
        self.assertEqual(ctx_div.exception.line, 2)

        with self.assertRaises(HolyPyRuntimeError) as ctx_idx:
            run_source("var xs = [1, 2]\nprint(xs[5])\n")
        self.assertEqual(ctx_idx.exception.line, 2)

        with self.assertRaises(HolyPyRuntimeError) as ctx_str_mut:
            run_source('var s = "abc"\ns[0] = "z"\n')
        self.assertEqual(ctx_str_mut.exception.line, 2)

        with self.assertRaises(HolyPyRuntimeError) as ctx_ret:
            run_source("var x = 1\nreturn x\n")
        self.assertEqual(ctx_ret.exception.line, 2)

        with self.assertRaises(HolyPyRuntimeError) as ctx_arity:
            run_source("func f(a, b):\n    return a + b\nf(1)\n")
        self.assertEqual(ctx_arity.exception.line, 3)

    def test_execute_example_files(self) -> None:
        examples_dir = Path(__file__).resolve().parent.parent / "ejemplos"

        buf1 = io.StringIO()
        run_file(str(examples_dir / "01_hola_temple.hpy"), Interpreter(stdout=buf1))
        self.assertEqual(
            buf1.getvalue().strip().splitlines(),
            [
                "Bienvenido a HolyPy, Viajero",
                "Tu codigo camina en la luz.",
                "Nuevo nivel: 8",
            ],
        )

        buf2 = io.StringIO()
        run_file(str(examples_dir / "02_recursion.hpy"), Interpreter(stdout=buf2))
        self.assertEqual(
            buf2.getvalue().strip().splitlines(),
            [
                "=== Factorial del 1 al 6 ===",
                "1 ! = 1",
                "2 ! = 2",
                "3 ! = 6",
                "4 ! = 24",
                "5 ! = 120",
                "6 ! = 720",
                "=== Primeros 8 numeros de Fibonacci ===",
                "fib( 0 ) = 0",
                "fib( 1 ) = 1",
                "fib( 2 ) = 1",
                "fib( 3 ) = 2",
                "fib( 4 ) = 3",
                "fib( 5 ) = 5",
                "fib( 6 ) = 8",
                "fib( 7 ) = 13",
            ],
        )

        buf3 = io.StringIO()
        run_file(str(examples_dir / "03_criba_listas.hpy"), Interpreter(stdout=buf3))
        self.assertEqual(
            buf3.getvalue().strip().splitlines(),
            [
                "Primos encontrados: 10",
                "Lista: [2, 3, 5, 7, 11, 13, 17, 19, 23, 29]",
                "Primer elemento modificado: 999",
            ],
        )


if __name__ == "__main__":
    unittest.main()
