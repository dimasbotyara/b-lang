"""Интерактивная консоль b."""
from core.lexer import tokenize, TokType
from core.parser import Parser
from core.interpreter import Interpreter
from core.errors import BError, handle_error
from core.colors import cprint

_BLOCK_STARTERS = {"если", "if", "пока", "while", "для", "for",
                   "функция", "function", "func", "класс", "class",
                   "попробовать", "try"}
# Строки, которые продолжают предыдущий блок, даже начавшись с отступа 0
_CONTINUATION_WORDS = {"иначе", "else", "иначе_если", "elif",
                       "поймать", "catch", "except",
                       "всегда", "finally"}
_EXIT_WORDS = {"выход", "exit", "quit", "q"}
_HELP_WORDS = {"помощь", "help"}
_CLEAR_WORDS = {"очистить", "clear", "cls"}


def _execute(lines, interp):
    src = "\n".join(lines)
    try:
        tokens = tokenize(src)
        ast = Parser(tokens).parse()
        interp.run(ast)
    except BError as e:
        handle_error(e)
    except Exception as e:
        from core.errors import handle_python_error
        handle_python_error(e)


def _first_word(line):
    parts = line.lstrip(" \t").split()
    return parts[0].lower() if parts else ""


def _indent(line):
    prefix = line[:len(line) - len(line.lstrip(" \t"))]
    return len(prefix.replace("\t", "    "))


def _bracket_depth(src):
    """Глубина открытых скобок в исходнике (для многострочных выражений)."""
    try:
        depth = 0
        for t in tokenize(src):
            if t.type in (TokType.LPAREN, TokType.LBRACK, TokType.LBRACE):
                depth += 1
            elif t.type in (TokType.RPAREN, TokType.RBRACK, TokType.RBRACE):
                depth = max(0, depth - 1)
        return depth
    except Exception:
        return 0


def _ends_open(lines):
    """Последняя непустая строка обрывается оператором — выражение не завершено."""
    for raw in reversed(lines):
        stripped = raw.rstrip()
        if not stripped:
            continue
        if stripped.endswith(("+", "-", "*", "/", "%", ",", "=")):
            return True
        words = stripped.split()
        return bool(words) and words[-1].lower() in {"и", "или", "and", "or"}
    return False


def _needs_continuation(buffer, line):
    """Решить, нужно ли ещё копить строки вместо выполнения буфера.

    Пустая строка больше не завершает блок мгновенно: после неё могут
    идти «иначе»/«поймать» или более вложенные строки. Буфер сбрасывается,
    только когда приходит строка с отступом 0, не продолжающая блок.
    """
    if not buffer:
        if _first_word(line) in _BLOCK_STARTERS:
            return True
        # Незакрытая скобка или оператор в конце — выражение продолжается
        return _bracket_depth(line) > 0 or _ends_open([line])
    # Буфер уже открыт (блок или многострочное выражение)
    if not line.strip():
        return True
    if _first_word(line) in _CONTINUATION_WORDS:
        return True
    # Предыдущий буфер сам ещё не завершён (скобки/оператор) — копим дальше,
    # в том числе строку, которая эту скобку закрывает
    if _bracket_depth("\n".join(buffer)) > 0 or _ends_open(buffer):
        return True
    if _indent(line) > 0:
        return True
    return False


def run_repl():
    interp = Interpreter()
    buffer = []
    queued = None  # строка, которую надо переобработать после сброса буфера
    prompt = "b> "
    cont_prompt = ".. "

    while True:
        try:
            if queued is not None:
                line = queued
                queued = None
            else:
                try:
                    line = input(prompt if not buffer else cont_prompt)
                except EOFError:
                    if buffer:
                        _execute(buffer, interp)
                        buffer = []
                    print()
                    break
                except KeyboardInterrupt:
                    print("\n(используй 'выход' / 'exit' для выхода)")
                    buffer = []
                    continue

            word = line.strip()

            # Команды — только если буфер пуст, либо сначала выполняем буфер
            if word in _EXIT_WORDS:
                if buffer:
                    _execute(buffer, interp)
                    buffer = []
                cprint("Пока! 👋 / Bye!", fg="золотой")
                break
            if word in _HELP_WORDS:
                if buffer:
                    _execute(buffer, interp)
                    buffer = []
                _print_help()
                continue
            if word in _CLEAR_WORDS:
                if buffer:
                    _execute(buffer, interp)
                    buffer = []
                import os
                os.system("cls" if os.name == "nt" else "clear")
                continue

            if buffer and not _needs_continuation(buffer, line):
                # Блок завершён: выполняем накопленное, а эту строку
                # обрабатываем как начало нового ввода
                _execute(buffer, interp)
                buffer = []
                queued = line
                continue

            if _needs_continuation(buffer, line):
                buffer.append(line)
                continue

            buffer.append(line)
            _execute(buffer, interp)
            buffer = []
        except KeyboardInterrupt:
            buffer = []
            print()


def _print_help():
    cprint("""
🐝 b lang — помощь

Команды REPL:
  помощь / help         — эта справка
  выход / exit / quit   — выход
  очистить / clear      — очистить экран

Базовый синтаксис:
  пусть x число = 5
  печать "привет" цвет зелёный жирный
  если x больше 3
      печать "много!"
  иначе
      печать "мало"

Импорт:
  импорт рандом
  печать рандом.число 1, 100
""", fg="бирюзовый")
