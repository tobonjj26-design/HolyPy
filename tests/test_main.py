"""Pruebas unitarias para la Etapa 4: CLI y REPL de HolyPy."""

import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from main import main


class TestMainAndRepl(unittest.TestCase):
    def test_cli_runs_example_file_subprocess(self) -> None:
        root = Path(__file__).resolve().parent.parent
        result = subprocess.run(
            [sys.executable, str(root / "main.py"), str(root / "ejemplos" / "01_hola_temple.hpy")],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                "Bienvenido a HolyPy, Viajero",
                "Tu codigo camina en la luz.",
                "Nuevo nivel: 8",
            ],
        )

    def test_cli_missing_file_returns_error(self) -> None:
        out = io.StringIO()
        err = io.StringIO()
        code = main(
            ["main.py", "no_existe_este_archivo.hpy"],
            stdout=out,
            stderr=err,
            use_color=False,
        )
        self.assertEqual(code, 1)
        self.assertIn("No encontré el archivo", err.getvalue())

    def test_cli_reports_line_on_utf8_file_error(self) -> None:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".hpy", encoding="utf-8", delete=False
        ) as tmp:
            tmp.write('var saludo = "Hola áéíóú"\nvar malo = 10 / 0\n')
            tmp_path = tmp.name

        try:
            out = io.StringIO()
            err = io.StringIO()
            code = main(["main.py", tmp_path], stdout=out, stderr=err, use_color=False)
            self.assertEqual(code, 1)
            self.assertIn("línea 2", err.getvalue())
            self.assertIn("División por cero", err.getvalue())
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    def test_repl_single_lines_expressions_and_exit(self) -> None:
        stdin = io.StringIO(
            "var x = 10\n"
            "x + 5\n"
            'print("Hola REPL")\n'
            "false\n"
            "0\n"
            "salir\n"
        )
        out = io.StringIO()
        err = io.StringIO()
        code = main(["main.py"], stdin=stdin, stdout=out, stderr=err, use_color=False)
        self.assertEqual(code, 0)
        self.assertEqual(err.getvalue(), "")
        output = out.getvalue()
        self.assertIn("15\n", output)
        self.assertIn("Hola REPL\n", output)
        self.assertIn("false\n", output)
        self.assertIn("0\n", output)
        self.assertIn("Hasta pronto", output)

    def test_repl_multiline_blocks_and_error_recovery(self) -> None:
        stdin = io.StringIO(
            "var base = 3\n"
            "func doble(n):\n"
            "    if n > 0:\n"
            "        return n * 2\n"
            "    else:\n"
            "        return 0\n"
            "\n"
            "10 / 0\n"
            "doble(base)\n"
            "ayuda\n"
            "salir\n"
        )
        out = io.StringIO()
        err = io.StringIO()
        code = main(["main.py"], stdin=stdin, stdout=out, stderr=err, use_color=False)
        self.assertEqual(code, 0)
        self.assertIn("División por cero", err.getvalue())
        self.assertIn("6\n", out.getvalue())
        self.assertIn("Comandos del REPL", out.getvalue())

    def test_repl_flushes_pending_block_on_eof(self) -> None:
        stdin = io.StringIO(
            "if true:\n"
            '    print("bloque final")\n'
        )
        out = io.StringIO()
        err = io.StringIO()
        code = main(["main.py"], stdin=stdin, stdout=out, stderr=err, use_color=False)
        self.assertEqual(code, 0)
        self.assertEqual(err.getvalue(), "")
        self.assertIn("bloque final\n", out.getvalue())


if __name__ == "__main__":
    unittest.main()
