#!/usr/bin/env python3
"""Регрессионные тесты b-lang.

Запуск:  python tests/run_tests.py

Проверяет:
  1. feature_test.b выполняется без ошибок (интерпретатор);
  2. все примеры и тесты транспилируются и компилируются (py_compile);
  3. вывод интерпретатора и транспилированного Python совпадает;
  4. коды возврата при ошибках (exit 1) и дружелюбные сообщения;
  5. парсер: бесскобочные вызовы, приоритет операторов, новый/классы.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ANSI = re.compile(r"\x1b\[[0-9;]*m")

FAILED = []
PASSED = 0


def check(name, cond, details=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"  ok  {name}")
    else:
        FAILED.append(name)
        print(f"FAIL  {name}" + (f"\n      {details}" if details else ""))


def run(args, stdin=b""):
    r = subprocess.run([sys.executable] + args, cwd=ROOT, input=stdin,
                       capture_output=True, timeout=60)
    out = ANSI.sub("", (r.stdout + r.stderr).decode("utf-8", "replace"))
    return r.returncode, out


def transpile(src_path, dst_path):
    code, out = run(["b.py", "--сухо", str(src_path)])
    if code != 0:
        return None, out
    Path(dst_path).write_text(out, encoding="utf-8")
    cc, cout = run(["-c", f"import py_compile; py_compile.compile({str(dst_path)!r}, doraise=True)"])
    return (cc == 0), cout


def main():
    # ---------- 1. feature_test.b ----------
    print("[1] feature_test.b (интерпретатор)")
    code, out = run(["b.py", "tests/feature_test.b"])
    check("feature_test exit 0", code == 0, out)
    for expected in ["сумма=15", "удвоить(21)=42", "поймано: моя ошибка",
                     "finally ok", "пёс=гав", "первый=1", "сл[x]=1"]:
        check(f"feature_test содержит {expected!r}", expected in out, out)

    # ---------- 2. транспайлер компилирует всё ----------
    print("[2] транспайлер: компиляция всех .b")
    sources = list((ROOT / "examples").glob("*.b")) + \
              list((ROOT / "tests").glob("*.b"))
    with tempfile.TemporaryDirectory() as td:
        for src in sources:
            ok, err = transpile(src, Path(td) / (src.stem + ".py"))
            check(f"transpile+compile {src.name}", ok is True, err)

    # ---------- 3. паритет вывода ----------
    print("[3] паритет: интерпретатор == транспилированный Python")
    parity_files = ["tests/feature_test.b", "examples/hello.b"]
    with tempfile.TemporaryDirectory() as td:
        for name in parity_files:
            src = ROOT / name
            py = Path(td) / (src.stem + ".py")
            ok, err = transpile(src, py)
            if not ok:
                check(f"parity {name}: транспайлер", False, err)
                continue
            c1, out1 = run(["b.py", name])
            c2, out2 = run([str(py)])
            check(f"parity {name}: exit", c1 == c2, f"{c1} != {c2}")
            check(f"parity {name}: вывод совпадает", out1 == out2,
                  f"--- interp ---\n{out1}\n--- transp ---\n{out2}")

    # ---------- 4. коды возврата и ошибки ----------
    print("[4] ошибки и коды возврата")
    with tempfile.TemporaryDirectory() as td:
        bad = Path(td) / "bad.b"
        bad.write_text('печать "незакрытая\n', encoding="utf-8")
        code, out = run(["b.py", str(bad)])
        check("синтаксическая ошибка → exit 1", code == 1, str(code))
        check("сообщение об ошибке дружелюбное", "Ошибка" in out, out)
        check("нет traceback", "Traceback" not in out, out)

        code, out = run(["b.py", "no_such_file.b"])
        check("нет файла → exit 1", code == 1, str(code))

        code, out = run(["b.py", "--сухо", str(bad)])
        check("--сухо с ошибкой → exit 1", code == 1, str(code))
        check("--сухо: нет traceback", "Traceback" not in out, out)

        unknown = Path(td) / "unknown.b"
        unknown.write_text("импорт несуществующий\n", encoding="utf-8")
        code, out = run(["b.py", "--сухо", str(unknown)])
        check("неизвестный модуль (транспайлер) → exit 1", code == 1, str(code))
        code, out = run(["b.py", str(unknown)])
        check("неизвестный модуль (интерпретатор) → exit 1", code == 1, str(code))

        code, out = run(["b.py", "examples/hello.b"])
        check("hello.b → exit 0", code == 0, out)

    # ---------- 5. семантика через subprocess ----------
    print("[5] семантика языка")
    with tempfile.TemporaryDirectory() as td:
        cases = [
            # (имя, исходник, stdin, ожидаемые подстроки)
            ("return/break сквозь try", '''
функция f
    попробовать
        вернуть 42
    поймать е
        печать "нет"
    вернуть 0
печать "r={f()}"
пусть с = 0
пока с меньше 5
    с = с + 1
    попробовать
        если с равно 2
            прервать
    поймать е
        печать "нет"
печать "s={с}"
''', b"", ["r=42", "s=2"]),
            ("методы строк/списков", '''
пусть с строка = "привет"
пусть л список = [3, 1, 2]
л.сортировать
л.добавить 4
печать "{с.верх}|{л.длина}|{л[0]}|{л.убрать}"
''', b"", ["ПРИВЕТ|4|1|4"]),
            ("печать ничего и истинa", '''
пусть н = ничего
пусть б = истина
печать н
печать б
''', b"", ["ничего", "истина"]),
            ("новый + класс", '''
класс Точка
    функция инит x число
        я.x = x
    функция удвоить
        вернуть я.x умножить 2
пусть т новый Точка 21
печать "={т.удвоить()}"
''', b"", ["=42"]),
            ("бесскобочный вызов функции", '''
функция двойное n
    вернуть n умножить 2
пусть х = двойное 21
печать "х={х}"
''', b"", ["х=42"]),
            ("EOF не зацикливается", '''
пока истина
    пусть x = ввод "вводи: " или 0
    печать x
''', b"", ["EOF"]),
        ]
        for name, src, stdin, expects in cases:
            f = Path(td) / (re.sub(r"\W+", "_", name) + ".b")
            f.write_text(src, encoding="utf-8")
            code, out = run(["b.py", str(f)], stdin)
            for e in expects:
                check(f"{name}: {e!r}", e in out, f"exit={code}\n{out}")
            # и транспилированный вариант
            py = Path(td) / (f.stem + ".py")
            ok, err = transpile(f, py)
            check(f"{name}: транспайлер компилируется", ok is True, err)
            if ok and name != "EOF не зацикливается":
                code2, out2 = run([str(py)], stdin)
                check(f"{name}: паритет", out == out2,
                      f"--- interp ---\n{out}\n--- transp ---\n{out2}")

    # ---------- 6. парсер (юнит) ----------
    print("[6] парсер")
    sys.path.insert(0, str(ROOT))
    from core.lexer import tokenize
    from core.parser import Parser, Call, Attr, BinOp, Let, Assign

    def parse(src):
        return Parser(tokenize(src)).parse()

    v = parse("пусть x = л.длина - 1").body[0]
    check("л.длина - 1 не становится вызовом",
          isinstance(v.value, BinOp) and v.value.op == "-", repr(v.value))
    v = parse("пусть м = рандом.монетка").body[0]
    check("модуль без аргументов → Call", isinstance(v.value, Call))
    v = parse("л.добавить 4").body[0]
    check("бесскобочный вызов метода", isinstance(v.expr, Call))
    v = parse("если рандом.монетка равно 1\n    печать 1").body[0]
    check("модульная функция в условии",
          isinstance(v.cond, BinOp) and isinstance(v.cond.left, Call))
    v = parse("пусть n = л.длина").body[0]
    check("значение без вызова — Attr", isinstance(v.value, Attr))
    v = parse("цвет.х = 5").body[0]
    check("присваивание в атрибут", isinstance(v, Assign))
    v = parse('пусть пёс новый Собака "Шарик"').body[0]
    check("новый с аргументом", isinstance(v.value, Call) and len(v.value.args) == 1)
    v = parse("пусть x = ввод \"y\" или 0").body[0]
    check("ввод с дефолтом", v.value.__class__.__name__ == "InputExpr")

    print()
    print(f"Пройдено: {PASSED}, провалено: {len(FAILED)}")
    if FAILED:
        print("Проваленные тесты:")
        for f in FAILED:
            print("  -", f)
        sys.exit(1)
    print("✅ Все тесты зелёные!")


if __name__ == "__main__":
    main()
