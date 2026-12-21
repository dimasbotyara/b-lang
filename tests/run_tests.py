#!/usr/bin/env python3
"""Регрессионные тесты b-lang.

Запуск:  python tests/run_tests.py

Проверяет:
  1. feature_test.b выполняется без ошибок (интерпретатор);
  2. все примеры и тесты транспилируются и компилируются (py_compile);
  3. вывод интерпретатора и транспилированного Python совпадает;
  4. коды возврата при ошибках (exit 1) и дружелюбные сообщения;
  5. парсер: бесскобочные вызовы, приоритет операторов, новый/классы;
  6. регрессии паритета интерпретатор == транспайлер (try без catch,
     методы классов/словарей, округление, значения или/и и др.);
  7. синтаксис: this, && как логическое «и», ; и : после заголовков,
     присваивания внешним переменным, экранированные скобки в строках.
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

        code, out = run(["b.py", "--проверка-кода"])
        check("--проверка-кода без файла → exit 1", code == 1, str(code))

        dup = Path(td) / "dup.b"
        dup.write_text("функция f a a\n    вернуть a\nпечать f(1, 2)\n", encoding="utf-8")
        code, out = run(["b.py", str(dup)])
        check("дублирующийся параметр → exit 1", code == 1, str(code))
        check("дублирующийся параметр: сообщение", "объявлен дважды" in out, out)
        code, out = run(["b.py", "--сухо", str(dup)])
        check("дублирующийся параметр (транспайлер) → exit 1", code == 1, str(code))

        arity = Path(td) / "arity.b"
        arity.write_text("функция f a b\n    вернуть a\nпечать f(1)\n", encoding="utf-8")
        code, out = run(["b.py", str(arity)])
        check("неверная арность → exit 1", code == 1, str(code))
        check("неверная арность: понятное сообщение", "ожидает аргументов" in out, out)
        check("неверная арность: нет traceback", "Traceback" not in out, out)

        brk = Path(td) / "brk.b"
        brk.write_text("функция стоп\n    прервать\nпока истина\n    стоп()\n", encoding="utf-8")
        code, out = run(["b.py", str(brk)])
        check("прервать сквозь функцию → exit 1", code == 1, str(code))
        check("прервать сквозь функцию: сообщение", "только внутри цикла" in out, out)
        code, out = run(["b.py", "--сухо", str(brk)])
        check("прервать сквозь функцию (транспайлер) → exit 1", code == 1, str(code))
        check("прервать сквозь функцию (транспайлер): сообщение",
              "только внутри цикла" in out, out)

        crlf = Path(td) / "crlf.b"
        crlf.write_bytes("печать \"привет\"\r\nпусть x = 5\r\nпечать x\r\n".encode("utf-8"))
        code, out = run(["b.py", str(crlf)])
        check("CRLF файл → exit 0", code == 0, out)
        check("CRLF файл: вывод", "привет" in out and "5" in out, out)
        code, out = run(["b.py", "--сухо", str(crlf)])
        check("CRLF файл (транспайлер) → exit 0", code == 0, out)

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
            # --- Регрессии паритета (интерпретатор == транспайлер) ---
            ("try без catch и finally", '''
попробовать
    печать "раз"
печать "два"
''', b"", ["раз", "два"]),
            ("или/и возвращают значение", '''
печать "а={0 или 5}"
печать "б={'x' и 'y'}"
''', b"", ["а=5", "б=y"]),
            ("смешанный плюс строка+число", '''
пусть s = "n="
печать s + 5
''', b"", ["Складываешь строка и число", "n=5"]),
            ("let после блока виден", '''
если истина
    пусть y = 5
печать "y={y}"
''', b"", ["y=5"]),
            ("переменная в блоке не теневая", '''
пусть x = 1
если истина
    пусть x = 2
    печать "внутри={x}"
печать "снаружи={x}"
''', b"", ["внутри=2", "снаружи=2"]),
            ("метод класса длина", '''
класс Коробка
    функция длина
        вернуть 99
пусть к новый Коробка
печать "={к.длина()}"
''', b"", ["=99"]),
            ("атрибут словаря это ключ", '''
пусть сл словарь = {"длина": 42, "a": 1}
печать "д={сл.длина}"
сл.a = 2
печать "а={сл['a']}"
''', b"", ["д=42", "а=2"]),
            ("округлить с точностью", '''
импорт математика
печать математика.округлить 3.14159, 2
''', b"", ["3.14"]),
            ("токен без аргумента", '''
импорт криптография
пусть т = криптография.токен
печать "длина={т.длина}"
''', b"", ["длина=32"]),
            ("предупреждение со строкой", '''
предупреждение "тест"
печать "ок"
''', b"", ["(строка 2): тест"]),
            ("выбор образец из списка", '''
импорт рандом
пусть о = рандом.выбор [1, 2, 3, 4, 5], 2
печать "количество={о.длина}"
''', b"", ["количество=2"]),
            ("список-атрибут класса не общий", '''
класс Корзина
    пусть вещи список = []
пусть а новый Корзина
пусть б новый Корзина
а.вещи.добавить 1
печать "б={б.вещи.длина}"
''', b"", ["б=0"]),
            ("параметры через пробел", '''
функция сумма a b
    вернуть a плюс b
печать "={сумма(1, 2)}"
''', b"", ["=3"]),
            ("параметры в скобках", '''
функция сумма(a, b)
    вернуть a плюс b
печать "={сумма(1, 2)}"
''', b"", ["=3"]),
            ("экспонента числа", '''
пусть x = 1e3
печать "x={x}"
''', b"", ["x=1000.0"]),
            ("многострочный список", '''
пусть л = [1,
    2,
    3]
печать "д={л.длина} э={л[2]}"
''', b"", ["д=3 э=3"]),
            # --- Синтаксис и области видимости ---
            ("this как синоним я", '''
класс Точка
    функция инит x
        this.x = x
    функция показать
        вернуть this.x
пусть т новый Точка 7
печать "={т.показать()}"
''', b"", ["=7"]),
            ("модуль английским именем", '''
импорт рандом
рандом.зерно 1
печать рандом.кубик
печать random.кубик
''', b"", ["2"]),
            ("функция модуля в другом регистре", '''
импорт математика
печать математика.Корень 16
''', b"", ["4.0"]),
            ("&& логическое в условии", '''
пусть a = истина
пусть b = ложь
если a && b
    печать "да"
иначе
    печать "нет"
пусть x = a && не b
печать "x={x}"
''', b"", ["нет", "x=истина"]),
            ("&& разделитель команд", '''
печать "а" && печать "б"
''', b"", ["а", "б"]),
            ("присваивание глобальной из функции", '''
пусть x = 1
функция f
    x = 2
f()
печать "x={x}"
''', b"", ["x=2"]),
            ("nonlocal счётчик", '''
функция внешняя
    пусть счёт = 0
    функция плюс
        счёт = счёт плюс 1
        вернуть счёт
    вернуть плюс
пусть п = внешняя()
печать п()
печать п()
''', b"", ["1", "2"]),
            ("приведение параметра метода и инита", '''
класс Счётчик
    функция инит x число
        я.x = x
    функция удвоить y число
        вернуть я.x умножить 2 плюс y
пусть с новый Счётчик "10"
печать "={с.удвоить('1')}"
''', b"", ["=21"]),
            ("метод как значение", '''
класс Пёс
    функция голос
        вернуть "гав"
пусть п новый Пёс
печать п.голос
''', b"", ["<функция голос>"]),
            ("экранированные скобки и неизвестная переменная", '''
пусть x = 5
печать "{{x}}"
печать "{нет_такой}"
''', b"", ["{x}", "{нет_такой}"]),
            ("словарь в интерполяции", '''
пусть сл словарь = {"a": 1}
печать "{сл}"
''', b"", ["{'a': 1}"]),
            ("строго перед приглашением", '''
пусть x строка = ввод строго "Имя: "
печать "привет {x}"
''', "Боб\n".encode("utf-8"), ["привет Боб"]),
            ("точка с запятой и двоеточие", '''
если истина:
    печать "да"; печать "тоже"
''', b"", ["да", "тоже"]),
            ("висячие запятые", '''
пусть л = [1, 2,]
функция f a
    вернуть a
печать "{л.длина} {f(5,)}"
''', b"", ["2 5"]),
            ("удалить файл возвращает истину", '''
импорт файл
файл.писать "_test_delete_me.txt", "x"
печать файл.удалить "_test_delete_me.txt"
''', b"", ["истина"]),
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
    from core.lexer import tokenize, TokType
    from core.parser import Parser, Call, Attr, BinOp, Let, Assign, If, Print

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

    # --- Регрессии лексера/парсера ---
    nums = [t.value for t in tokenize("1e3") if t.type == TokType.NUMBER]
    check("экспонента 1e3 - одно число", nums == [1000.0], repr(nums))
    nums = [t.value for t in tokenize("печать 1\r\nпечать 2\r\n") if t.type == TokType.NUMBER]
    check("CRLF токенизируется", nums == [1, 2], repr(nums))
    v = parse("функция сумма a b\n    вернуть a").body[0]
    check("параметры через пробел", len(v.params) == 2, repr(v.params))
    v = parse("функция сумма(a, b)\n    вернуть a").body[0]
    check("параметры в скобках", len(v.params) == 2, repr(v.params))
    v = parse("пусть л = [1,\n    2]").body[0]
    check("многострочный список", len(v.value.items) == 2, repr(v.value))
    v = parse("пусть x = рандом.выбор [1, 2], 2").body[0]
    check("список-аргумент бесскобочного вызова",
          isinstance(v.value, Call) and len(v.value.args) == 2, repr(v.value))
    v = parse("пусть м рандом.монетка").body[0]
    check("пусть значение без равно", isinstance(v.value, Call), repr(v.value))
    try:
        parse("пусть x = 5 6")
        strict_ok = False
    except Exception:
        strict_ok = True
    check("хвост строки после оператора - ошибка", strict_ok)

    # --- Синтаксис: && / ; / : ---
    v = parse("если a && b\n    печать 1").body[0]
    check("&& в условии — логическое и",
          isinstance(v, If) and isinstance(v.cond, BinOp) and v.cond.op == "and", repr(v))
    v = parse('печать "а" && печать "б"').body
    check("&& на уровне строки — разделитель команд",
          len(v) == 2 and all(isinstance(s, Print) for s in v), repr(v))
    v = parse("если истина:\n    печать 1").body[0]
    check("двоеточие после условия", isinstance(v, If), repr(v))
    v = parse("пусть x = 1; печать x").body
    check("точка с запятой — разделитель команд", len(v) == 2, repr(v))
    v = parse("пусть л = [1, 2,]").body[0]
    check("висячая запятая в списке", len(v.value.items) == 2, repr(v.value))
    v = parse('пусть x = ввод строго "y"').body[0]
    check("строго перед prompt",
          v.value.__class__.__name__ == "InputExpr" and v.value.strict, repr(v.value))
    try:
        parse("функция f a a\n    вернуть a")
        dup_ok = False
    except Exception:
        dup_ok = True
    check("дублирующийся параметр — ошибка парсера", dup_ok)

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
