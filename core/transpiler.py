"""
Транспайлер b → чистый Python.
Превращает AST языка b в читаемый, самодостаточный Python-код.
"""
from pathlib import Path
from core.lexer import tokenize
from core.parser import *
from core.keywords import normalize_type
from core.lexer import TokType
from core.errors import BError


class TranspileError(BError):
    """Ошибка транспиляции — обрабатывается как обычная ошибка b."""
    pass


def _find_interp_end(s, start):
    """Индекс закрывающей '}' для '{' в позиции start (вложенность + строки)."""
    depth = 0
    quote = None
    i = start
    while i < len(s):
        ch = s[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in ('"', "'"):
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


# ===== Таблицы имён =====

# Модули b → Python импорты.
# None — модуль не требует импорта в шапке: его функции идут через
# helper-функции с ленивым import (как в интерпретаторе — с fallback).
MODULE_IMPORTS = {
    "рандом": "random", "random": "random",
    "математика": "math", "math": "math",
    "время": "time", "time": "time",
    "файл": "os", "file": "os",
    "текст": None, "text": None,  # методы строк
    "сеть": "requests", "net": "requests",
    "система": "sys", "sys": "sys",
    "криптография": "hashlib", "crypto": "hashlib",
    "богатый": None, "rich": None,       # helper с fallback без rich
    "вопрос": None, "ask": None,         # helper с fallback без questionary
}

# Русский/английский партнёры модулей: импорт одного даёт доступ к другому
MODULE_PARTNER = {
    "рандом": "random", "random": "рандом",
    "математика": "math", "math": "математика",
    "время": "time", "time": "время",
    "файл": "file", "file": "файл",
    "текст": "text", "text": "текст",
    "сеть": "net", "net": "сеть",
    "система": "sys", "sys": "система",
    "криптография": "crypto", "crypto": "криптография",
    "богатый": "rich", "rich": "богатый",
    "вопрос": "ask", "ask": "вопрос",
}

# Маппинг функций модулей на Python-эквиваленты
# {модуль_b: {функция_b: (python_код, нужные_импорты)}}
MODULE_FUNC_MAP = {
    "рандом": {
        "число":      ("random.randint({0}, {1})", ["random"]),
        "number":     ("random.randint({0}, {1})", ["random"]),
        "дробь":      ("random.random()", ["random"]),
        "float":      ("random.random()", ["random"]),
        "выбор":      ("_b_choice({0}, {1})", ["random"]),
        "choice":     ("_b_choice({0}, {1})", ["random"]),
        "перемешать": ("_b_shuffle({0})", ["random"]),
        "shuffle":    ("_b_shuffle({0})", ["random"]),
        "образец":    ("random.sample({0}, {1})", ["random"]),
        "sample":     ("random.sample({0}, {1})", ["random"]),
        "монетка":    ("random.choice([0, 1])", ["random"]),
        "coin":       ("random.choice([0, 1])", ["random"]),
        "кубик":      ("random.randint(1, 6)", ["random"]),
        "dice":       ("random.randint(1, 6)", ["random"]),
        "зерно":      ("random.seed({0})", ["random"]),
        "seed":       ("random.seed({0})", ["random"]),
    },
    "random": {  # алиас
        "number":  ("random.randint({0}, {1})", ["random"]),
        "float":   ("random.random()", ["random"]),
        "choice":  ("_b_choice({0}, {1})", ["random"]),
        "shuffle": ("_b_shuffle({0})", ["random"]),
        "sample":  ("random.sample({0}, {1})", ["random"]),
        "coin":    ("random.choice([0, 1])", ["random"]),
        "dice":    ("random.randint(1, 6)", ["random"]),
        "seed":    ("random.seed({0})", ["random"]),
    },
    "математика": {
        "корень":     ("math.sqrt({0})", ["math"]),
        "sqrt":       ("math.sqrt({0})", ["math"]),
        "степень":    ("math.pow({0}, {1})", ["math"]),
        "pow":        ("math.pow({0}, {1})", ["math"]),
        "модуль":     ("abs({0})", []),
        "abs":        ("abs({0})", []),
        "синус":      ("math.sin({0})", ["math"]),
        "sin":        ("math.sin({0})", ["math"]),
        "косинус":    ("math.cos({0})", ["math"]),
        "cos":        ("math.cos({0})", ["math"]),
        "тангенс":    ("math.tan({0})", ["math"]),
        "tan":        ("math.tan({0})", ["math"]),
        "логарифм":   ("math.log({0})", ["math"]),
        "log":        ("math.log({0})", ["math"]),
        "логарифм10": ("math.log10({0})", ["math"]),
        "log10":      ("math.log10({0})", ["math"]),
        "округлить":  ("_b_round({0}, {1})", []),
        "round":      ("_b_round({0}, {1})", []),
        "вниз":       ("math.floor({0})", ["math"]),
        "floor":      ("math.floor({0})", ["math"]),
        "вверх":      ("math.ceil({0})", ["math"]),
        "ceil":       ("math.ceil({0})", ["math"]),
        "пи":         ("math.pi", ["math"]),
        "pi":         ("math.pi", ["math"]),
        "e":          ("math.e", ["math"]),
    },
    "math": {
        "sqrt":  ("math.sqrt({0})", ["math"]),
        "pow":   ("math.pow({0}, {1})", ["math"]),
        "abs":   ("abs({0})", []),
        "sin":   ("math.sin({0})", ["math"]),
        "cos":   ("math.cos({0})", ["math"]),
        "tan":   ("math.tan({0})", ["math"]),
        "log":   ("math.log({0})", ["math"]),
        "log10": ("math.log10({0})", ["math"]),
        "round": ("_b_round({0}, {1})", []),
        "floor": ("math.floor({0})", ["math"]),
        "ceil":  ("math.ceil({0})", ["math"]),
        "pi":    ("math.pi", ["math"]),
        "e":     ("math.e", ["math"]),
    },
    "время": {
        "сейчас":  ("time.time()", ["time"]),
        "now":     ("time.time()", ["time"]),
        "пауза":   ("time.sleep({0})", ["time"]),
        "sleep":   ("time.sleep({0})", ["time"]),
        "ждать":   ("time.sleep({0})", ["time"]),
        "дата":    ("datetime.datetime.now().isoformat()", ["datetime"]),
        "date":    ("datetime.datetime.now().isoformat()", ["datetime"]),
        "год":     ("datetime.datetime.now().year", ["datetime"]),
        "year":    ("datetime.datetime.now().year", ["datetime"]),
        "месяц":   ("datetime.datetime.now().month", ["datetime"]),
        "month":   ("datetime.datetime.now().month", ["datetime"]),
        "день":    ("datetime.datetime.now().day", ["datetime"]),
        "day":     ("datetime.datetime.now().day", ["datetime"]),
        "час":     ("datetime.datetime.now().hour", ["datetime"]),
        "hour":    ("datetime.datetime.now().hour", ["datetime"]),
        "минута":  ("datetime.datetime.now().minute", ["datetime"]),
        "minute":  ("datetime.datetime.now().minute", ["datetime"]),
        "секунда": ("datetime.datetime.now().second", ["datetime"]),
        "second":  ("datetime.datetime.now().second", ["datetime"]),
    },
    "time": {
        "now":    ("time.time()", ["time"]),
        "sleep":  ("time.sleep({0})", ["time"]),
        "date":   ("datetime.datetime.now().isoformat()", ["datetime"]),
        "year":   ("datetime.datetime.now().year", ["datetime"]),
        "month":  ("datetime.datetime.now().month", ["datetime"]),
        "day":    ("datetime.datetime.now().day", ["datetime"]),
        "hour":   ("datetime.datetime.now().hour", ["datetime"]),
        "minute": ("datetime.datetime.now().minute", ["datetime"]),
        "second": ("datetime.datetime.now().second", ["datetime"]),
    },
    "файл": {
        "читать":   ("_b_file_read({0})", []),
        "read":     ("_b_file_read({0})", []),
        "писать":   ("_b_file_write({0}, {1})", []),
        "write":    ("_b_file_write({0}, {1})", []),
        "добавить": ("_b_file_append({0}, {1})", []),
        "append":   ("_b_file_append({0}, {1})", []),
        "есть":     ("os.path.exists({0})", ["os"]),
        "exists":   ("os.path.exists({0})", ["os"]),
        "удалить":  ("_b_file_delete({0})", []),
        "delete":   ("_b_file_delete({0})", []),
        "список":   ("os.listdir({0})", ["os"]),
        "list":     ("os.listdir({0})", ["os"]),
    },
    "file": {
        "read":   ("_b_file_read({0})", []),
        "write":  ("_b_file_write({0}, {1})", []),
        "append": ("_b_file_append({0}, {1})", []),
        "exists": ("os.path.exists({0})", ["os"]),
        "delete": ("_b_file_delete({0})", []),
        "list":   ("os.listdir({0})", ["os"]),
    },
    "текст": {
        "длина":     ("len({0})", []),
        "len":       ("len({0})", []),
        "верх":      ("str({0}).upper()", []),
        "upper":     ("str({0}).upper()", []),
        "низ":       ("str({0}).lower()", []),
        "lower":     ("str({0}).lower()", []),
        "обрезать":  ("str({0}).strip()", []),
        "trim":      ("str({0}).strip()", []),
        "strip":     ("str({0}).strip()", []),
        "заменить":  ("str({0}).replace({1}, {2})", []),
        "replace":   ("str({0}).replace({1}, {2})", []),
        "найти":     ("str({0}).find({1})", []),
        "find":      ("str({0}).find({1})", []),
        "разбить":   ("str({0}).split({1})", []),
        "split":     ("str({0}).split({1})", []),
        "соединить": ("{1}.join(str(x) for x in {0})", []),
        "join":      ("{1}.join(str(x) for x in {0})", []),
    },
    "text": {
        "len":     ("len({0})", []),
        "upper":   ("str({0}).upper()", []),
        "lower":   ("str({0}).lower()", []),
        "trim":    ("str({0}).strip()", []),
        "strip":   ("str({0}).strip()", []),
        "replace": ("str({0}).replace({1}, {2})", []),
        "find":    ("str({0}).find({1})", []),
        "split":   ("str({0}).split({1})", []),
        "join":    ("{1}.join(str(x) for x in {0})", []),
    },
    "сеть": {
        "запрос":  ("_b_request({0})", []),
        "request": ("_b_request({0})", []),
        "get":     ("_b_request({0})", []),
        "скачать": ("_b_download({0}, {1})", []),
        "download":("_b_download({0}, {1})", []),
        "ip":      ("socket.gethostbyname(socket.gethostname())", ["socket"]),
    },
    "net": {
        "request": ("_b_request({0})", []),
        "download":("_b_download({0}, {1})", []),
        "ip":      ("socket.gethostbyname(socket.gethostname())", ["socket"]),
    },
    "система": {
        "аргументы": ("sys.argv[1:]", ["sys"]),
        "args":      ("sys.argv[1:]", ["sys"]),
        "выход":     ("sys.exit({0})", ["sys"]),
        "exit":      ("sys.exit({0})", ["sys"]),
        "имя_ос":    ("os.name", ["os"]),
        "os_name":   ("os.name", ["os"]),
        "запустить": ("os.system({0})", ["os"]),
        "run":       ("os.system({0})", ["os"]),
        "переменная":("os.environ.get({0}, '')", ["os"]),
        "env":       ("os.environ.get({0}, '')", ["os"]),
    },
    "sys": {
        "args":    ("sys.argv[1:]", ["sys"]),
        "exit":    ("sys.exit({0})", ["sys"]),
        "os_name": ("os.name", ["os"]),
        "run":     ("os.system({0})", ["os"]),
        "env":     ("os.environ.get({0}, '')", ["os"]),
    },
    "криптография": {
        "md5":    ("hashlib.md5(str({0}).encode()).hexdigest()", ["hashlib"]),
        "sha1":   ("hashlib.sha1(str({0}).encode()).hexdigest()", ["hashlib"]),
        "sha256": ("hashlib.sha256(str({0}).encode()).hexdigest()", ["hashlib"]),
        "sha512": ("hashlib.sha512(str({0}).encode()).hexdigest()", ["hashlib"]),
        "blake2": ("hashlib.blake2b(str({0}).encode()).hexdigest()", ["hashlib"]),
        "sha3":   ("hashlib.sha3_256(str({0}).encode()).hexdigest()", ["hashlib"]),
        "токен":  ("_b_token_hex({0})", []),
        "token":  ("_b_token_hex({0})", []),
        "соль":   ("_b_salt_hex({0})", []),
        "salt":   ("_b_salt_hex({0})", []),
        "ключ":   ("_b_key_hex({0})", []),
        "key":    ("_b_key_hex({0})", []),
        "пароль":  ("_b_password({0})", []),
        "password":("_b_password({0})", []),
        "хеш_файла":   ("_b_file_hash({0})", []),
        "file_hash":   ("_b_file_hash({0})", []),
        "хеш_проверить":("(hashlib.sha256(str({0}).encode()).hexdigest() == {1})", ["hashlib"]),
        "verify":      ("(hashlib.sha256(str({0}).encode()).hexdigest() == {1})", ["hashlib"]),
        "aes_ключ":    ("_b_aes_key({0})", []),
        "aes_key":     ("_b_aes_key({0})", []),
        "aes_шифр":    ("_b_aes_encrypt({0}, {1})", []),
        "aes_encrypt": ("_b_aes_encrypt({0}, {1})", []),
        "aes_расшифр": ("_b_aes_decrypt({0}, {1})", []),
        "aes_decrypt": ("_b_aes_decrypt({0}, {1})", []),
        "uuid":   ("str(uuid.uuid4())", ["uuid"]),
        "base64": ("base64.b64encode(str({0}).encode()).decode()", ["base64"]),
        "base64_декод":  ("base64.b64decode({0}).decode()", ["base64"]),
        "base64_decode": ("base64.b64decode({0}).decode()", ["base64"]),
        "hex":           ("str({0}).encode().hex()", []),
        "hex_декод":     ("bytes.fromhex({0}).decode()", []),
        "hex_decode":    ("bytes.fromhex({0}).decode()", []),
        "url_код":       ("urllib.parse.quote(str({0}))", ["urllib.parse"]),
        "url_encode":    ("urllib.parse.quote(str({0}))", ["urllib.parse"]),
    },
    "crypto": {
        "md5":    ("hashlib.md5(str({0}).encode()).hexdigest()", ["hashlib"]),
        "sha1":   ("hashlib.sha1(str({0}).encode()).hexdigest()", ["hashlib"]),
        "sha256": ("hashlib.sha256(str({0}).encode()).hexdigest()", ["hashlib"]),
        "sha512": ("hashlib.sha512(str({0}).encode()).hexdigest()", ["hashlib"]),
        "blake2": ("hashlib.blake2b(str({0}).encode()).hexdigest()", ["hashlib"]),
        "sha3":   ("hashlib.sha3_256(str({0}).encode()).hexdigest()", ["hashlib"]),
        "token":  ("_b_token_hex({0})", []),
        "salt":   ("_b_salt_hex({0})", []),
        "key":    ("_b_key_hex({0})", []),
        "пароль":  ("_b_password({0})", []),
        "password":("_b_password({0})", []),
        "хеш_файла":   ("_b_file_hash({0})", []),
        "file_hash":   ("_b_file_hash({0})", []),
        "хеш_проверить":("(hashlib.sha256(str({0}).encode()).hexdigest() == {1})", ["hashlib"]),
        "verify":      ("(hashlib.sha256(str({0}).encode()).hexdigest() == {1})", ["hashlib"]),
        "aes_ключ":    ("_b_aes_key({0})", []),
        "aes_key":     ("_b_aes_key({0})", []),
        "aes_шифр":    ("_b_aes_encrypt({0}, {1})", []),
        "aes_encrypt": ("_b_aes_encrypt({0}, {1})", []),
        "aes_расшифр": ("_b_aes_decrypt({0}, {1})", []),
        "aes_decrypt": ("_b_aes_decrypt({0}, {1})", []),
        "uuid":   ("str(uuid.uuid4())", ["uuid"]),
        "base64": ("base64.b64encode(str({0}).encode()).decode()", ["base64"]),
        "base64_декод":  ("base64.b64decode({0}).decode()", ["base64"]),
        "base64_decode": ("base64.b64decode({0}).decode()", ["base64"]),
        "hex":           ("str({0}).encode().hex()", []),
        "hex_декод":     ("bytes.fromhex({0}).decode()", []),
        "hex_decode":    ("bytes.fromhex({0}).decode()", []),
        "url_код":       ("urllib.parse.quote(str({0}))", ["urllib.parse"]),
        "url_encode":    ("urllib.parse.quote(str({0}))", ["urllib.parse"]),
    },
    # Модуль богатый/rich — печать и красивый вывод (helper с fallback)
    "богатый": {
        "печать":  ("_b_rich_print({0}, {1})", []),
        "print":   ("_b_rich_print({0}, {1})", []),
        "панель":  ("_b_rich_panel({0}, {1})", []),
        "panel":   ("_b_rich_panel({0}, {1})", []),
        "правило": ("_b_rich_rule({0})", []),
        "rule":    ("_b_rich_rule({0})", []),
        "дерево":  ("_b_rich_tree({0})", []),
        "tree":    ("_b_rich_tree({0})", []),
        "код":     ("_b_rich_code({0}, {1})", []),
        "code":    ("_b_rich_code({0}, {1})", []),
    },
    "rich": {
        "print":  ("_b_rich_print({0}, {1})", []),
        "panel":  ("_b_rich_panel({0}, {1})", []),
        "rule":   ("_b_rich_rule({0})", []),
        "tree":   ("_b_rich_tree({0})", []),
        "code":   ("_b_rich_code({0}, {1})", []),
    },
    # Модуль вопрос/ask — интерактивный ввод (helper с fallback)
    "вопрос": {
        "текст":        ("_b_ask_text({0})", []),
        "text":         ("_b_ask_text({0})", []),
        "пароль":       ("_b_ask_password({0})", []),
        "password":     ("_b_ask_password({0})", []),
        "подтвердить":  ("_b_ask_confirm({0})", []),
        "confirm":      ("_b_ask_confirm({0})", []),
        "выбор":        ("_b_ask_select({0}, {1})", []),
        "select":       ("_b_ask_select({0}, {1})", []),
        "галочки":      ("_b_ask_checkbox({0}, {1})", []),
        "checkbox":     ("_b_ask_checkbox({0}, {1})", []),
        "путь":         ("_b_ask_path({0})", []),
        "path":         ("_b_ask_path({0})", []),
    },
    "ask": {
        "text":     ("_b_ask_text({0})", []),
        "password": ("_b_ask_password({0})", []),
        "confirm":  ("_b_ask_confirm({0})", []),
        "select":   ("_b_ask_select({0}, {1})", []),
        "checkbox": ("_b_ask_checkbox({0}, {1})", []),
        "path":     ("_b_ask_path({0})", []),
    },
}

# Специальные "модули" объекты (например, цвет)
SPECIAL_OBJECTS = {
    "цвет": {
        "радуга":   ("_b_rainbow({0})", []),
        "rainbow":  ("_b_rainbow({0})", []),
        "огонь":    ("_b_fire({0})", []),
        "fire":     ("_b_fire({0})", []),
        "градиент": ("_b_gradient({0}, {1}, {2})", []),
        "gradient": ("_b_gradient({0}, {1}, {2})", []),
        "микс":     ("_b_mix({0}, {1})", []),
        "mix":      ("_b_mix({0}, {1})", []),
        "палитра":  ("_b_show_palette()", []),
        "palette":  ("_b_show_palette()", []),
    },
    "color": {
        "rainbow":  ("_b_rainbow({0})", []),
        "fire":     ("_b_fire({0})", []),
        "gradient": ("_b_gradient({0}, {1}, {2})", []),
        "mix":      ("_b_mix({0}, {1})", []),
        "palette":  ("_b_show_palette()", []),
    },
}

# Методы строк/списков (для obj.method).
# В скобках — чтобы не ломать приоритет операторов при подстановке.
# добавить возвращает сам список (как в интерпретаторе), сортировать
# меняет список на месте и тоже возвращает его.
STRING_METHODS = {
    "длина": "(len({obj}))", "len": "(len({obj}))",
    "верх": "({obj}.upper())", "upper": "({obj}.upper())",
    "низ": "({obj}.lower())", "lower": "({obj}.lower())",
    "обрезать": "({obj}.strip())", "trim": "({obj}.strip())", "strip": "({obj}.strip())",
    "разбить": "({obj}.split({args}))", "split": "({obj}.split({args}))",
    "заменить": "({obj}.replace({args}))", "replace": "({obj}.replace({args}))",
    "найти": "({obj}.find({args}))", "find": "({obj}.find({args}))",
}

LIST_METHODS = {
    "длина": "(len({obj}))", "len": "(len({obj}))",
    "добавить": "(_b_push({obj}, {args}))", "push": "(_b_push({obj}, {args}))",
    "append": "(_b_push({obj}, {args}))",
    "убрать": "({obj}.pop({args}))", "pop": "({obj}.pop({args}))",
    "сортировать": "({obj}.sort() or {obj})", "sort": "({obj}.sort() or {obj})",
}


# ===== Транспайлер =====

class Transpiler:
    """Превращает AST b в чистый Python-код."""

    def __init__(self):
        self.indent_level = 0
        self.imports = set()           # обычные импорты
        self.module_aliases = {}       # {b_имя: модуль} — какие модули импортированы в b-коде
        self.helpers_needed = set()    # имена helper-функций, которые нужно включить
        self.var_types = {}            # {имя: тип} — для проверок/приведений
        self.var_class = {}            # {имя: класс} — переменные-экземпляры (для методов)
        self.known_classes = set()     # все классы программы (для прескана)
        self.in_function = False
        self.in_class = False
        self.global_names = set()      # имена верхнего уровня (для global)
        self._scope_stack = []         # declared-наборы охватывающих функций (для nonlocal)
        self.loop_depth = 0            # глубина циклов (для проверки прервать/продолжить)
        self.func_depth = 0            # глубина функций (для проверки вернуть)
        self.use_rich = False          # использовать rich для цветной печати

    SELF_PRINTING = {
        ("цвет", "радуга"), ("цвет", "rainbow"),
        ("цвет", "огонь"),   ("цвет", "fire"),
        ("цвет", "градиент"),("цвет", "gradient"),
        ("цвет", "палитра"), ("цвет", "palette"),
        ("color", "rainbow"),("color", "fire"),
        ("color", "gradient"),("color", "palette"),
        ("богатый", "печать"),("rich", "print"),
    }

    def _is_self_printing(self, node):
        """Вызов типа цвет.радуга — печатает сам, не надо оборачивать в print."""
        if isinstance(node, Call) and isinstance(node.func, Attr) \
                and isinstance(node.func.obj, Name):
            mod = node.func.obj.name.lower()
            attr = node.func.attr.lower()
            return (mod, attr) in self.SELF_PRINTING
        return False

    # ---------- вспомогательные ----------
    def indent(self):
        return "    " * self.indent_level

    def _py_name(self, name):
        """Безопасное имя для Python (кириллица допустима в Python 3)."""
        # Избегаем конфликтов с ключевыми словами Python
        PY_KEYWORDS = {"class", "def", "if", "else", "elif", "while", "for",
                       "return", "import", "from", "as", "try", "except",
                       "finally", "raise", "pass", "break", "continue",
                       "and", "or", "not", "in", "is", "lambda", "with",
                       "yield", "global", "nonlocal", "True", "False", "None"}
        if name in PY_KEYWORDS:
            return name + "_"
        return name

    def _escape_str(self, s):
        """Экранирует строку для Python-литерала."""
        return repr(s)

    def _infer_type(self, value_node):
        """Грубый вывод типа по выражению — для выбора методов и атрибутов."""
        if value_node is None:
            return None
        if isinstance(value_node, DictLit):
            return "dict"
        if isinstance(value_node, ListLit):
            return "list"
        if isinstance(value_node, Str):
            return "string"
        if isinstance(value_node, Num):
            return "number"
        if isinstance(value_node, Bool):
            return "bool"
        if isinstance(value_node, Name):
            return self.var_types.get(value_node.name)
        return None

    def _obj_class(self, node):
        """Имя класса объекта, если объект — напрямую экземпляр класса.

        Для цепочек атрибутов (а.вещи.добавить) тип промежуточного поля
        неизвестен, поэтому класс не угадываем: там чаще список/строка.
        """
        if isinstance(node, Name):
            if node.name in self.var_class:
                return self.var_class[node.name]
            if node.name in self.known_classes:
                return node.name
            return None
        if isinstance(node, Call) and isinstance(node.func, Name):
            if node.func.name in self.known_classes:
                return node.func.name
            return None
        return None

    def _is_dict_obj(self, node):
        if isinstance(node, DictLit):
            return True
        if isinstance(node, Name) and self.var_types.get(node.name) == "dict":
            return True
        return False

    def _method_tpl_for(self, obj_node, attr):
        """Шаблон метода строки/списка — только если объект не экземпляр
        класса и не словарь/число (иначе сработают свои методы/ключи)."""
        if self._obj_class(obj_node):
            return None
        if self._is_dict_obj(obj_node):
            return None
        if isinstance(obj_node, Name):
            t = self.var_types.get(obj_node.name)
            if t in ("number", "bool"):
                return None
        return STRING_METHODS.get(attr) or LIST_METHODS.get(attr)

    # ---------- вход ----------
    def _prescan(self, program):
        """Предварительный проход: собираем все импорты и классы программы.

        Без этого функция, использующая модуль, но объявленная ДО
        «импорт рандом», генерировала вызов несуществующей переменной
        (в интерпретаторе импорт к моменту вызова уже выполнен).
        """
        stack = [program]
        seen = set()
        while stack:
            node = stack.pop()
            if isinstance(node, (list, tuple)):
                stack.extend(node)
                continue
            if not hasattr(node, "__dict__") or id(node) in seen:
                continue
            seen.add(id(node))
            if isinstance(node, Import):
                lname = node.name.lower()
                if lname in MODULE_IMPORTS:
                    self.module_aliases[lname] = lname
                    partner = MODULE_PARTNER.get(lname)
                    if partner:
                        self.module_aliases[partner] = partner
                    py_mod = MODULE_IMPORTS.get(lname)
                    if py_mod:
                        self.imports.add(py_mod)
                    if lname in ("время", "time"):
                        self.imports.add("datetime")
                    if lname in ("криптография", "crypto"):
                        self.imports.add("hashlib")
            elif isinstance(node, ClassDef):
                self.known_classes.add(node.name)
            for v in vars(node).values():
                if isinstance(v, (list, tuple)):
                    stack.extend(v)
                elif hasattr(v, "__dict__"):
                    stack.append(v)

    def _walk_pruned(self, roots):
        """Обход AST без спуска в тела функций/классов (кроме самих имён)."""
        names = set()
        stack = list(roots)
        while stack:
            node = stack.pop()
            if isinstance(node, (list, tuple)):
                stack.extend(node)
                continue
            if not hasattr(node, "__dict__"):
                continue
            if isinstance(node, (FunctionDef, ClassDef)):
                names.add(node.name)
                continue
            if isinstance(node, Let):
                names.add(node.name)
            elif isinstance(node, Assign) and isinstance(node.target, Name):
                names.add(node.target.name)
            elif isinstance(node, For):
                names.add(node.var)
            elif isinstance(node, Import):
                names.add(node.name)
            elif isinstance(node, Try) and node.catch_var:
                names.add(node.catch_var)
            for v in vars(node).values():
                if isinstance(v, (list, tuple)):
                    stack.extend(v)
                elif hasattr(v, "__dict__"):
                    stack.append(v)
        return names

    def _collect_global_names(self, program):
        """Имена, объявляемые на верхнем уровне (не внутри функций)."""
        return self._walk_pruned(program.body)

    def _function_declared(self, body, params):
        """declared: параметры + пусть/for/импорт/поймать этой функции;
        pure: имена, только присваиваемые (без объявления)."""
        declared = {pname for pname, _ in params}
        pure = set()
        stack = list(body)
        while stack:
            node = stack.pop()
            if isinstance(node, (list, tuple)):
                stack.extend(node)
                continue
            if not hasattr(node, "__dict__"):
                continue
            if isinstance(node, (FunctionDef, ClassDef)):
                declared.add(node.name)
                continue
            if isinstance(node, Let):
                declared.add(node.name)
            elif isinstance(node, Assign) and isinstance(node.target, Name):
                pure.add(node.target.name)
            elif isinstance(node, For):
                declared.add(node.var)
            elif isinstance(node, Import):
                declared.add(node.name)
            elif isinstance(node, Try) and node.catch_var:
                declared.add(node.catch_var)
            for v in vars(node).values():
                if isinstance(v, (list, tuple)):
                    stack.extend(v)
                elif hasattr(v, "__dict__"):
                    stack.append(v)
        return declared, pure - declared

    def _scope_declarations(self, body, params):
        """global/nonlocal для присваиваний внешним переменным (как в интерпретаторе).

        Возвращает (строки объявлений, declared-набор этой функции).
        """
        declared, pure = self._function_declared(body, params)
        globals_ = set()
        nonlocals = {}
        for name in pure:
            level = None
            for idx in range(len(self._scope_stack) - 1, -1, -1):
                if name in self._scope_stack[idx]:
                    level = idx
                    break
            if level is not None:
                nonlocals.setdefault(level, []).append(name)
            elif name in self.global_names:
                globals_.add(name)
        lines = []
        if globals_:
            joined = ", ".join(self._py_name(n) for n in sorted(globals_))
            lines.append(self.indent() + f"global {joined}")
        for level in sorted(nonlocals):
            joined = ", ".join(self._py_name(n) for n in sorted(nonlocals[level]))
            lines.append(self.indent() + f"nonlocal {joined}")
        return lines, declared

    def transpile(self, program):
        self._prescan(program)
        self.global_names = self._collect_global_names(program)
        # Сначала собираем тело
        body_lines = []
        for stmt in program.body:
            lines = self.gen_stmt(stmt)
            body_lines.extend(lines)

        # Собираем шапку
        header = self._gen_header()
        helpers = self._gen_helpers()

        result = header
        if helpers:
            result += "\n" + helpers + "\n"
        result += "\n# ===== Программа =====\n"
        result += "\n".join(body_lines)
        if not result.endswith("\n"):
            result += "\n"
        return result

    def _gen_header(self):
        lines = [
            "#!/usr/bin/env python3",
            '"""Автоматически сгенерировано транспайлером b → Python."""',
            "",
        ]

        # Импорты — всегда нужные
        std_imports = sorted(self.imports)
        for imp in std_imports:
            if imp == "urllib.parse":
                lines.append("import urllib.parse")
            else:
                lines.append(f"import {imp}")

        if self.use_rich:
            lines.append("try:")
            lines.append("    from rich.console import Console")
            lines.append("    from rich.text import Text")
            lines.append("    _b_console = Console()")
            lines.append("    _B_HAS_RICH = True")
            lines.append("except ImportError:")
            lines.append("    _B_HAS_RICH = False")

        lines.append("")
        return "\n".join(lines)

    def _gen_helpers(self):
        """Генерирует встроенные helper-функции."""
        helpers = []

        if "_b_print" in self.helpers_needed:
            helpers.append(HELPER_PRINT)
        if "_b_input_to_num" in self.helpers_needed:
            helpers.append(HELPER_INPUT_NUM)
        if "_b_coerce" in self.helpers_needed:
            helpers.append(HELPER_COERCE)
        if any(h in self.helpers_needed for h in
               ("_b_file_read", "_b_file_write", "_b_file_append", "_b_file_delete")):
            helpers.append(HELPER_FILE)
        if "_b_shuffle" in self.helpers_needed or "_b_choice" in self.helpers_needed:
            helpers.append(HELPER_SHUFFLE)
        if "_b_rainbow" in self.helpers_needed:
            helpers.append(HELPER_COLOR_FUNCS)
        if "_b_download" in self.helpers_needed or "_b_request" in self.helpers_needed:
            helpers.append(HELPER_DOWNLOAD)
        if "_b_fstring" in self.helpers_needed:
            helpers.append(HELPER_FSTRING)
        if "_b_warn" in self.helpers_needed or "_b_add" in self.helpers_needed:
            helpers.append(HELPER_WARN)
        if "_b_add" in self.helpers_needed:
            helpers.append(HELPER_ADD)
        if "_b_round" in self.helpers_needed:
            helpers.append(HELPER_MATH)
        if "_b_str" in self.helpers_needed or "_b_str_safe" in self.helpers_needed:
            helpers.append(HELPER_STR)
        if "_b_push" in self.helpers_needed:
            helpers.append(HELPER_PUSH)
        if any(h.startswith("_b_rich_") for h in self.helpers_needed):
            helpers.append(HELPER_RICH)
        if any(h.startswith("_b_ask_") for h in self.helpers_needed):
            helpers.append(HELPER_ASK)
        if any(h.startswith(("_b_password", "_b_file_hash", "_b_aes_",
                              "_b_token", "_b_salt", "_b_key"))
               for h in self.helpers_needed):
            helpers.append(HELPER_CRYPTO)

        return "\n\n".join(helpers)

    # ---------- операторы ----------
    def gen_stmt(self, stmt):
        method = getattr(self, f"gen_{type(stmt).__name__}", None)
        if not method:
            raise TranspileError(f"Нет генератора для {type(stmt).__name__}")
        result = method(stmt)
        if isinstance(result, str):
            return [self.indent() + result]
        return result

    def gen_Let(self, node):
        name = self._py_name(node.name)
        self.var_types[node.name] = node.type

        if node.value is None:
            return [self.indent() + f"{name} = None"]

        value = self.gen_expr(node.value)

        # Приведение типа при объявлении
        if node.type and node.type != "any":
            self.helpers_needed.add("_b_coerce")
            value = f"_b_coerce({value}, {self._escape_str(node.type)}, {node.line})"

        # Запомним класс/тип переменной для выбора методов и атрибутов
        if isinstance(node.value, Call) and isinstance(node.value.func, Name) \
                and node.value.func.name in self.known_classes:
            self.var_class[node.name] = node.value.func.name
        else:
            self.var_class.pop(node.name, None)
        if node.type == "any":
            inferred = self._infer_type(node.value)
            if inferred:
                self.var_types[node.name] = inferred

        return [self.indent() + f"{name} = {value}"]

    def gen_Assign(self, node):
        value = self.gen_expr(node.value)
        target = self.gen_lvalue(node.target)

        # Если известен тип переменной — приведём
        if isinstance(node.target, Name):
            t = self.var_types.get(node.target.name)
            if t and t != "any":
                self.helpers_needed.add("_b_coerce")
                value = f"_b_coerce({value}, {self._escape_str(t)}, {node.line})"
            # Обновим сведения о классе/типе после присваивания
            nm = node.target.name
            if isinstance(node.value, Call) and isinstance(node.value.func, Name) \
                    and node.value.func.name in self.known_classes:
                self.var_class[nm] = node.value.func.name
            else:
                self.var_class.pop(nm, None)
            if t in (None, "any"):
                inferred = self._infer_type(node.value)
                if inferred:
                    self.var_types[nm] = inferred

        return [self.indent() + f"{target} = {value}"]

    def gen_lvalue(self, node):
        """Генерирует Python-выражение для присваивания слева."""
        if isinstance(node, Name):
            return self._py_name(node.name)
        if isinstance(node, Index):
            obj = self.gen_expr(node.obj)
            idx = self.gen_expr(node.idx)
            return f"{obj}[{idx}]"
        if isinstance(node, Attr):
            obj = self.gen_expr(node.obj)
            # У словаря атрибут — это ключ: сл.ключ = v → сл["ключ"] = v
            if self._is_dict_obj(node.obj):
                return f"{obj}[{self._escape_str(node.attr)}]"
            return f"{obj}.{self._py_name(node.attr)}"
        raise TranspileError(f"Невозможно присвоить {type(node).__name__}")

    def gen_Print(self, node):
        """Генерирует вызов print с цветами через rich (если есть).

        - цвет.радуга / богатый.печать печатают сами себя — их оставляем
          отдельными statements, не оборачивая в print (как интерпретатор);
        - остальные аргументы приводим через _b_str, чтобы bool/None
          печатались как 'истина'/'ничего', а не True/None."""
        self_stmts = []
        normal = []  # (python-код, оборачивать ли в _b_str)
        for a in node.args:
            e = self.gen_expr(a)
            if self._is_self_printing(a):
                self_stmts.append(self.indent() + e)
            else:
                # Str и Num всегда str/число — их не оборачиваем
                needs_wrap = not (isinstance(a, (Str, Num)))
                normal.append((e, needs_wrap))

        has_style = node.fg or node.bg or node.styles
        out = list(self_stmts)

        if normal:
            if any(w for _, w in normal):
                self.helpers_needed.add("_b_str")
                if len(normal) == 1:
                    joined = f"_b_str({normal[0][0]})"
                else:
                    joined = "' '.join(_b_str(x) for x in [{', '.join(e for e, _ in normal)}])"
            elif len(normal) == 1:
                joined = normal[0][0]
            else:
                joined = "' '.join(str(x) for x in [{', '.join(e for e, _ in normal)}])"

            if has_style:
                self.use_rich = True
                self.helpers_needed.add("_b_print")
                fg = self._escape_str(node.fg) if node.fg else "None"
                bg = self._escape_str(node.bg) if node.bg else "None"
                styles = "[" + ", ".join(self._escape_str(s) for s in node.styles) + "]"
                out.append(self.indent() + f"_b_print({joined}, fg={fg}, bg={bg}, styles={styles})")
            else:
                out.append(self.indent() + f"print({joined})")
        elif has_style and not self_stmts:
            # Печать пустой строки со стилем
            self.use_rich = True
            self.helpers_needed.add("_b_print")
            fg = self._escape_str(node.fg) if node.fg else "None"
            bg = self._escape_str(node.bg) if node.bg else "None"
            styles = "[" + ", ".join(self._escape_str(s) for s in node.styles) + "]"
            out.append(self.indent() + f"_b_print('', fg={fg}, bg={bg}, styles={styles})")

        if not out:
            out = [self.indent() + "print()"]
        return out

    def gen_If(self, node):
        lines = []
        cond = self.gen_expr(node.cond)
        lines.append(self.indent() + f"if {cond}:")
        self.indent_level += 1
        for s in node.body:
            lines.extend(self.gen_stmt(s))
        self.indent_level -= 1

        for econd, ebody in node.elifs:
            c = self.gen_expr(econd)
            lines.append(self.indent() + f"elif {c}:")
            self.indent_level += 1
            for s in ebody:
                lines.extend(self.gen_stmt(s))
            self.indent_level -= 1

        if node.else_body:
            lines.append(self.indent() + "else:")
            self.indent_level += 1
            for s in node.else_body:
                lines.extend(self.gen_stmt(s))
            self.indent_level -= 1

        return lines

    def gen_While(self, node):
        lines = []
        cond = self.gen_expr(node.cond)
        lines.append(self.indent() + f"while {cond}:")
        self.indent_level += 1
        self.loop_depth += 1
        for s in node.body:
            lines.extend(self.gen_stmt(s))
        self.loop_depth -= 1
        self.indent_level -= 1
        return lines

    def gen_For(self, node):
        lines = []
        var = self._py_name(node.var)

        if node.iterable is not None:
            it = self.gen_expr(node.iterable)
            lines.append(self.indent() + f"for {var} in {it}:")
        else:
            start = self.gen_expr(node.start)
            end = self.gen_expr(node.end)
            step = self.gen_expr(node.step) if node.step else "1"
            # По умолчанию включительно
            if not node.exclusive:
                # Нужно +1 к концу (или -1 если шаг отрицательный)
                # Для простоты оборачиваем в helper или используем условие на шаг
                if step == "1":
                    end_expr = f"({end}) + 1"
                else:
                    end_expr = f"({end}) + (1 if ({step}) > 0 else -1)"
            else:
                end_expr = end
            lines.append(self.indent() + f"for {var} in range(int({start}), int({end_expr}), int({step})):")

        self.indent_level += 1
        self.loop_depth += 1
        for s in node.body:
            lines.extend(self.gen_stmt(s))
        self.loop_depth -= 1
        self.indent_level -= 1
        return lines

    def gen_FunctionDef(self, node):
        lines = []
        name = self._py_name(node.name)
        params = []
        for pname, ptype in node.params:
            params.append(self._py_name(pname))

        lines.append(self.indent() + f"def {name}({', '.join(params)}):")
        self.indent_level += 1

        # Приведение типов параметров
        for pname, ptype in node.params:
            if ptype and ptype != "any":
                self.helpers_needed.add("_b_coerce")
                py = self._py_name(pname)
                lines.append(self.indent() + f"{py} = _b_coerce({py}, {self._escape_str(ptype)}, {node.line})")

        # global/nonlocal для присваиваний внешним переменным
        decl_lines, declared = self._scope_declarations(node.body, node.params)
        lines.extend(decl_lines)

        was_in_fn = self.in_function
        self.in_function = True
        saved_types = dict(self.var_types)
        # Типы параметров нужны, чтобы присваивания им приводились как в интерпретаторе
        for pname, ptype in node.params:
            self.var_types[pname] = ptype
        # Внутри функции цикл из внешней области не действует
        saved_loop = self.loop_depth
        self.loop_depth = 0
        self.func_depth += 1
        self._scope_stack.append(declared)

        if not node.body:
            lines.append(self.indent() + "pass")
        else:
            for s in node.body:
                lines.extend(self.gen_stmt(s))

        self._scope_stack.pop()
        self.func_depth -= 1
        self.loop_depth = saved_loop
        self.var_types = saved_types
        self.in_function = was_in_fn
        self.indent_level -= 1
        return lines

    def gen_ClassDef(self, node):
        lines = []
        name = self._py_name(node.name)
        lines.append(self.indent() + f"class {name}:")
        self.indent_level += 1

        # Собираем поля (Let) и методы (FunctionDef)
        attrs = [s for s in node.body if isinstance(s, Let)]
        methods = [s for s in node.body if isinstance(s, FunctionDef)]

        # __init__ если есть "инит" или "init"
        init_method = None
        for m in methods:
            if m.name in ("инит", "init"):
                init_method = m
                break

        if attrs or init_method:
            params = []
            if init_method:
                for pname, ptype in init_method.params:
                    params.append(self._py_name(pname))
            lines.append(self.indent() + f"def __init__(self, {', '.join(params)}):")
            self.indent_level += 1
            init_decl_lines, init_declared = ([], set())
            if init_method:
                init_decl_lines, init_declared = self._scope_declarations(init_method.body, init_method.params)
            lines.extend(init_decl_lines)
            # Приведение типов параметров конструктора (как у обычной функции)
            if init_method:
                for pname, ptype in init_method.params:
                    if ptype and ptype != "any":
                        self.helpers_needed.add("_b_coerce")
                        py = self._py_name(pname)
                        lines.append(self.indent() + f"{py} = _b_coerce({py}, {self._escape_str(ptype)}, {init_method.line})")
            # Поля
            for a in attrs:
                val = self.gen_expr(a.value) if a.value else "None"
                lines.append(self.indent() + f"self.{self._py_name(a.name)} = {val}")
            # Код инита
            if init_method:
                was = self.in_class
                self.in_class = True
                # Типы параметров инита — локально, как у обычной функции;
                # иначе «пусть» внутри методов протекали в var_types снаружи
                saved_types = dict(self.var_types)
                for pname, ptype in init_method.params:
                    self.var_types[pname] = ptype
                saved_loop = self.loop_depth
                self.loop_depth = 0
                self.func_depth += 1
                self._scope_stack.append(init_declared)
                # Подменим "я"/"self" на self внутри
                for s in init_method.body:
                    lines.extend(self._gen_method_body_stmt(s))
                if not init_method.body:
                    lines.append(self.indent() + "pass")
                self._scope_stack.pop()
                self.func_depth -= 1
                self.loop_depth = saved_loop
                self.var_types = saved_types
                self.in_class = was
            elif not attrs:
                lines.append(self.indent() + "pass")
            self.indent_level -= 1

        # Остальные методы
        other_methods = [m for m in methods if m.name not in ("инит", "init")]
        for m in other_methods:
            mname = self._py_name(m.name)
            params = ["self"] + [self._py_name(p) for p, _ in m.params]
            lines.append(self.indent() + f"def {mname}({', '.join(params)}):")
            self.indent_level += 1
            decl_lines, declared = self._scope_declarations(m.body, m.params)
            lines.extend(decl_lines)
            was = self.in_class
            self.in_class = True
            saved_types = dict(self.var_types)
            for pname, ptype in m.params:
                self.var_types[pname] = ptype
            saved_loop = self.loop_depth
            self.loop_depth = 0
            self.func_depth += 1
            self._scope_stack.append(declared)
            # Приведение типов параметров метода (как у обычной функции)
            for pname, ptype in m.params:
                if ptype and ptype != "any":
                    self.helpers_needed.add("_b_coerce")
                    py = self._py_name(pname)
                    lines.append(self.indent() + f"{py} = _b_coerce({py}, {self._escape_str(ptype)}, {m.line})")
            if not m.body:
                lines.append(self.indent() + "pass")
            else:
                for s in m.body:
                    lines.extend(self._gen_method_body_stmt(s))
            self._scope_stack.pop()
            self.func_depth -= 1
            self.loop_depth = saved_loop
            self.var_types = saved_types
            self.in_class = was
            self.indent_level -= 1

        if not attrs and not methods:
            lines.append(self.indent() + "pass")

        self.indent_level -= 1
        return lines

    def _gen_method_body_stmt(self, stmt):
        """То же, что gen_stmt, но заменяет 'я'/'self'/'this' на Python self."""
        # Наш gen_expr уже умеет через _py_name — но нужно обрабатывать имя 'я' → 'self'
        return self.gen_stmt(stmt)

    def gen_Return(self, node):
        if self.func_depth == 0:
            raise TranspileError("'вернуть' можно только внутри функции", line=node.line)
        if node.value is None:
            return [self.indent() + "return"]
        return [self.indent() + f"return {self.gen_expr(node.value)}"]

    def gen_Import(self, node):
        """Запоминаем — какой модуль импортирован."""
        name = node.name
        lname = name.lower()
        if lname not in MODULE_IMPORTS:
            raise TranspileError(
                f"Модуль '{name}' не найден",
                line=node.line,
                hint="Доступные: рандом, математика, время, файл, текст, "
                     "сеть, система, криптография, богатый, вопрос"
            )
        self.module_aliases[lname] = lname
        partner = MODULE_PARTNER.get(lname)
        if partner:
            self.module_aliases[partner] = partner
        # Автоматически подключаем Python-импорт
        py_mod = MODULE_IMPORTS.get(lname)
        if py_mod:
            self.imports.add(py_mod)
        # Доп. импорты, которые часто нужны
        if lname in ("время", "time"):
            self.imports.add("datetime")
        if lname in ("криптография", "crypto"):
            # на всякий случай добавим часто нужные
            self.imports.add("hashlib")
        return []  # сам import не генерирует код — импорты в шапке

    def gen_Try(self, node):
        lines = [self.indent() + "try:"]
        self.indent_level += 1
        if not node.body:
            lines.append(self.indent() + "pass")
        for s in node.body:
            lines.extend(self.gen_stmt(s))
        self.indent_level -= 1

        if node.catch_body is not None:
            if node.catch_var:
                lines.append(self.indent() + f"except Exception as _b_e:")
                self.indent_level += 1
                lines.append(self.indent() + f"{self._py_name(node.catch_var)} = str(_b_e)")
            else:
                lines.append(self.indent() + "except Exception:")
                self.indent_level += 1
            if not node.catch_body:
                lines.append(self.indent() + "pass")
            for s in node.catch_body:
                lines.extend(self.gen_stmt(s))
            self.indent_level -= 1

        if node.finally_body is not None:
            lines.append(self.indent() + "finally:")
            self.indent_level += 1
            if not node.finally_body:
                lines.append(self.indent() + "pass")
            for s in node.finally_body:
                lines.extend(self.gen_stmt(s))
            self.indent_level -= 1

        if node.catch_body is None and node.finally_body is None:
            # Голый try без catch/finally: в Python так нельзя (SyntaxError),
            # а интерпретатор просто пробрасывает исключения наружу
            lines.append(self.indent() + "except Exception:")
            self.indent_level += 1
            lines.append(self.indent() + "raise")
            self.indent_level -= 1

        return lines

    def gen_Throw(self, node):
        v = self.gen_expr(node.value)
        return [self.indent() + f"raise Exception(str({v}))"]

    def gen_WarnNode(self, node):
        self.helpers_needed.add("_b_warn")
        v = self.gen_expr(node.value)
        return [self.indent() + f"_b_warn({v}, {node.line})"]

    def gen_Pass(self, node):
        return [self.indent() + "pass"]

    def gen_Break(self, node):
        if self.loop_depth == 0:
            raise TranspileError("'прервать' можно только внутри цикла", line=node.line)
        return [self.indent() + "break"]

    def gen_Continue(self, node):
        if self.loop_depth == 0:
            raise TranspileError("'продолжить' можно только внутри цикла", line=node.line)
        return [self.indent() + "continue"]

    def gen_ExprStmt(self, node):
        return [self.indent() + self.gen_expr(node.expr)]

    # ---------- выражения ----------
    def gen_expr(self, node):
        method = getattr(self, f"ge_{type(node).__name__}", None)
        if not method:
            raise TranspileError(f"Нет генератора выражения для {type(node).__name__}")
        return method(node)

    def ge_Num(self, n):
        return str(n.value)

    def ge_Str(self, n):
        if n.has_interp:
            # Сканируем строку: {{ и }} — экранированные скобки, {выражение} —
            # интерполяция с безопасным fallback (как в интерпретаторе:
            # неудавшееся выражение остаётся в тексте как {выражение}).
            # Собираем конкатенацией, а не f-строкой: в f-строке нельзя
            # экранировать кавычки внутри {...} (Python < 3.12).
            s = n.value
            parts = []
            buf = []

            def flush():
                if buf:
                    parts.append(self._escape_str("".join(buf)))
                    buf.clear()

            i = 0
            while i < len(s):
                if s[i:i + 2] == "{{":
                    buf.append("{")
                    i += 2
                    continue
                if s[i:i + 2] == "}}":
                    buf.append("}")
                    i += 2
                    continue
                if s[i] == "{":
                    end = _find_interp_end(s, i)
                    if end is None:
                        buf.append("{")
                        i += 1
                        continue
                    expr = s[i + 1:end].strip()
                    fallback = self._escape_str("{" + expr + "}")
                    self.helpers_needed.add("_b_str")
                    self.helpers_needed.add("_b_str_safe")
                    try:
                        tokens = tokenize(expr)
                        filtered = [t for t in tokens if t.type not in (TokType.INDENT, TokType.NEWLINE)]
                        p = Parser(filtered)
                        p._allow_amp = True
                        expr_node = p.parse_expr()
                        body = self.gen_expr(expr_node)
                    except Exception:
                        # Непарсящееся выражение: тело, которое всегда падает,
                        # чтобы сработал fallback в _b_str_safe
                        body = "(1/0)"
                    flush()
                    parts.append("_b_str_safe(lambda: " + body + ", " + fallback + ")")
                    i = end + 1
                    continue
                if s[i] == "}":
                    buf.append("}")
                    i += 1
                    continue
                buf.append(s[i])
                i += 1
            flush()
            if not parts:
                return "''"
            return " + ".join(parts)
        return self._escape_str(n.value)

    def ge_Bool(self, n):
        return "True" if n.value else "False"

    def ge_Null(self, n):
        return "None"

    def ge_Name(self, n):
        # Специальные имена
        if n.name.lower() in ("я", "self", "this"):
            if self.in_class:
                return "self"
        return self._py_name(n.name)

    def ge_ListLit(self, n):
        items = [self.gen_expr(i) for i in n.items]
        return "[" + ", ".join(items) + "]"

    def ge_DictLit(self, n):
        pairs = [f"{self.gen_expr(k)}: {self.gen_expr(v)}" for k, v in n.pairs]
        return "{" + ", ".join(pairs) + "}"

    def ge_BinOp(self, n):
        l = self.gen_expr(n.left)
        r = self.gen_expr(n.right)
        op = n.op

        if op == "and":
            return f"({l} and {r})"
        if op == "or":
            return f"({l} or {r})"
        if op == "+":
            # Как в интерпретаторе: строка + число не падает, а предупреждает
            # и конкатенирует через str() — голый Python тут кидал TypeError
            self.helpers_needed.add("_b_add")
            return f"_b_add({l}, {r}, {n.line})"
        if op in ("-", "*", "/", "%"):
            if op == "/":
                # Нужна защита от деления на ноль — Python сам кинет ZeroDivisionError
                return f"({l} / {r})"
            return f"({l} {op} {r})"
        if op in ("==", "!=", "<", ">", "<=", ">="):
            return f"({l} {op} {r})"
        raise TranspileError(f"Неизвестная бинарная операция: {op}")

    def ge_UnaryOp(self, n):
        v = self.gen_expr(n.operand)
        if n.op == "-":
            return f"(-{v})"
        if n.op == "not":
            return f"(not {v})"
        return v

    def _lookup_module_func(self, mod, attr):
        """Шаблон функции модуля с учётом рус/англ партнёра и регистра."""
        candidates = [mod]
        partner = MODULE_PARTNER.get(mod)
        if partner:
            candidates.append(partner)
        for key in candidates:
            func_map = MODULE_FUNC_MAP.get(key, {})
            if attr in func_map:
                return func_map[attr]
        return None

    def ge_Attr(self, n):
        # Проверка: может это модуль?
        if isinstance(n.obj, Name):
            mod_name = n.obj.name.lower()
            # Специальные (цвет)
            if mod_name in SPECIAL_OBJECTS:
                # Привет: это обращение, но без вызова — вернём "частичное" выражение
                # В случае обращения без вызова просто сошлёмся на helper без аргументов
                # Но правильнее — такие вещи почти всегда вызываются через Call
                attr = n.attr.lower()
                if attr in SPECIAL_OBJECTS[mod_name]:
                    # Возвращаем "недовызванное" — помечаем как плейсхолдер
                    # Чтобы работало без () — пропишем lambda
                    tpl, _ = SPECIAL_OBJECTS[mod_name][attr]
                    # Если нет аргументов — просто вызовем
                    if "{0}" not in tpl:
                        self.helpers_needed.update(self._helper_names_for_special(mod_name, attr))
                        return tpl
                    # Иначе — вернём "функцию", которую смогут вызвать далее
                    self.helpers_needed.update(self._helper_names_for_special(mod_name, attr))
                    # Генерируем lambda, принимающую сколько надо аргументов (хак — через *args)
                    return self._make_lambda_for(tpl)

            if mod_name in self.module_aliases:
                attr = n.attr.lower()
                found = self._lookup_module_func(mod_name, attr)
                if found:
                    tpl, imps = found
                    for i in imps:
                        self.imports.add(i)
                    self._register_helpers_for_tpl(tpl)
                    if "{0}" not in tpl:
                        # без аргументов
                        return tpl
                    return self._make_lambda_for(tpl)

        # У словаря атрибут — это ключ (сл.ключ → сл["ключ"]), как в интерпретаторе
        if self._is_dict_obj(n.obj):
            obj = self.gen_expr(n.obj)
            return f"{obj}[{self._escape_str(n.attr)}]"

        # Методы строк/списков — значением (с.верх → (с.upper()),
        # л.сортировать → (л.sort() or л)), как в интерпретаторе.
        # Не применяем к экземплярам классов и словарям: у них могли быть
        # свои методы/ключи с теми же именами (к.длина(), сл.длина)
        attr = n.attr.lower()
        tpl = self._method_tpl_for(n.obj, attr)
        if tpl:
            self._register_helpers_for_tpl(tpl)
            obj = self.gen_expr(n.obj)
            return tpl.format(obj=obj, args="")

        obj = self.gen_expr(n.obj)
        return f"{obj}.{self._py_name(n.attr)}"

    def _helper_names_for_special(self, mod, attr):
        """Добавить нужные helper-функции для специального объекта."""
        names = set()
        if mod in ("цвет", "color"):
            if attr in ("радуга", "rainbow"): names.add("_b_rainbow")
            if attr in ("огонь", "fire"): names.add("_b_rainbow")  # общий файл
            if attr in ("градиент", "gradient"): names.add("_b_rainbow")
            if attr in ("микс", "mix"): names.add("_b_rainbow")
            if attr in ("палитра", "palette"): names.add("_b_rainbow")
        return names

    def _make_lambda_for(self, tpl):
        """Делает lambda, которую можно вызвать с нужными аргументами."""
        # Количество плейсхолдеров
        import re
        placeholders = sorted(set(int(m.group(1)) for m in re.finditer(r"\{(\d+)\}", tpl)))
        n = len(placeholders)
        if n == 0:
            return f"(lambda: {tpl})"
        args = ", ".join(f"_a{i}" for i in range(n))
        body = tpl
        for i in range(n):
            body = body.replace("{" + str(i) + "}", f"_a{i}")
        return f"(lambda {args}: {body})"

    def ge_Index(self, n):
        obj = self.gen_expr(n.obj)
        idx = self.gen_expr(n.idx)
        return f"{obj}[{idx}]"

    def ge_Call(self, n):
        # Специальный случай: вызов модуль.функция ARGS
        if isinstance(n.func, Attr):
            attr = n.func.attr.lower()

            if isinstance(n.func.obj, Name):
                mod = n.func.obj.name.lower()

                # Спец-объекты (цвет.радуга и т.д.)
                if mod in SPECIAL_OBJECTS and attr in SPECIAL_OBJECTS[mod]:
                    tpl, _ = SPECIAL_OBJECTS[mod][attr]
                    self.helpers_needed.update(self._helper_names_for_special(mod, attr))
                    return self._format_tpl(tpl, n.args)

                # Импортированные модули
                if mod in self.module_aliases:
                    found = self._lookup_module_func(mod, attr)
                    if found:
                        tpl, imps = found
                        for i in imps:
                            self.imports.add(i)
                        # Регистрируем нужные helper-функции
                        self._register_helpers_for_tpl(tpl)
                        return self._format_tpl(tpl, n.args)

            # Методы строк/списков: л.добавить(4) → _b_push(л, 4).
            # Только если объект — не экземпляр класса и не словарь
            tpl = self._method_tpl_for(n.func.obj, attr)
            if tpl:
                self._register_helpers_for_tpl(tpl)
                obj = self.gen_expr(n.func.obj)
                args = ", ".join(self.gen_expr(a) for a in n.args)
                return tpl.format(obj=obj, args=args)

        # Обычный вызов
        func = self.gen_expr(n.func)
        args = ", ".join(self.gen_expr(a) for a in n.args)
        return f"{func}({args})"

    def _register_helpers_for_tpl(self, tpl):
        """Если в шаблоне есть _b_XXX — зарегистрировать как нужный."""
        import re
        for m in re.finditer(r"_b_\w+", tpl):
            self.helpers_needed.add(m.group(0))

    # Шаблоны, у которых отсутствующий аргумент легален (helper сам
    # подставит значение по умолчанию, как интерпретатор)
    _OPTIONAL_TPL_MARKERS = (
        "_b_password", "_b_aes_key", "_b_token", "_b_salt", "_b_key",
        "_b_round", "_b_rich_", "_b_choice", "sys.exit", ".split(",
    )

    def _format_tpl(self, tpl, args_nodes):
        """Подставляет аргументы в шаблон вида 'func({0}, {1})'."""
        args = [self.gen_expr(a) for a in args_nodes]
        # Поддерживаем {0}, {1}, ...
        import re
        def repl(m):
            idx = int(m.group(1))
            if idx < len(args):
                return args[idx]
            if any(marker in tpl for marker in self._OPTIONAL_TPL_MARKERS):
                return "None"
            raise TranspileError(
                f"Не хватает аргументов для вызова: шаблону '{tpl}' нужен аргумент {idx + 1}",
                hint="Проверь, все ли аргументы переданы")
        result = re.sub(r"\{(\d+)\}", repl, tpl)
        return result

    def ge_InputExpr(self, n):
        prompt = self.gen_expr(n.prompt) if n.prompt else "''"
        default = self.gen_expr(n.default) if n.default else "None"
        # _b_input превращает EOF в понятную ошибку вместо
        # пользующегося EOFError-трейсбека (а «или дефолт» при EOF
        # не должен зацикливаться, как в интерпретаторе)
        self.helpers_needed.add("_b_input_to_num")

        if n.strict:
            # Строгий режим — просто input (приведение упадёт, если неверный)
            return f"_b_input(str({prompt}))"

        # С дефолтом или без
        if n.default is not None:
            return f"_b_input_with_default(_b_input(str({prompt})), {default})"

        return f"_b_input(str({prompt}))"


# ===== Helper-функции (включаются в сгенерированный код) =====

HELPER_PRINT = '''\
def _b_print(text, fg=None, bg=None, styles=None):
    """Цветная печать с поддержкой rich и ANSI-fallback."""
    _palette = {
        "красный":"#FF0000","red":"#FF0000","зелёный":"#00FF00","зеленый":"#00FF00",
        "green":"#00FF00","синий":"#0000FF","blue":"#0000FF","жёлтый":"#FFFF00",
        "желтый":"#FFFF00","yellow":"#FFFF00","голубой":"#00FFFF","cyan":"#00FFFF",
        "белый":"#FFFFFF","white":"#FFFFFF","чёрный":"#000000","черный":"#000000",
        "black":"#000000","розовый":"#FFC0CB","pink":"#FFC0CB","пурпурный":"#800080",
        "purple":"#800080","лиловый":"#EE82EE","violet":"#EE82EE","бирюзовый":"#40E0D0",
        "turquoise":"#40E0D0","изумрудный":"#50C878","emerald":"#50C878","лаймовый":"#CCFF00",
        "lime":"#CCFF00","оливковый":"#808000","olive":"#808000","бежевый":"#F5F5DC",
        "beige":"#F5F5DC","коричневый":"#8B4513","brown":"#8B4513","серый":"#808080",
        "gray":"#808080","оранжевый":"#FFA500","orange":"#FFA500","коралловый":"#FF7F50",
        "coral":"#FF7F50","мандарин":"#FF8243","mandarin":"#FF8243","янтарь":"#FFBF00",
        "янтарный":"#FFBF00","amber":"#FFBF00","золотой":"#FFD700","gold":"#FFD700",
    }
    _style_map = {
        "жирный":"bold","bold":"bold","тусклый":"dim","dim":"dim",
        "курсив":"italic","italic":"italic","подчёркнутый":"underline",
        "подчеркнутый":"underline","underline":"underline","мигающий":"blink",
        "blink":"blink","инверсный":"reverse","reverse":"reverse",
        "зачёркнутый":"strike","зачеркнутый":"strike","strikethrough":"strike",
    }
    def _resolve(c):
        if not c: return None
        c = str(c).strip()
        if c.startswith("#"): return c
        if c.startswith("rgb"):
            import re as _re
            nums = _re.findall(r"\\d+", c)
            if len(nums) >= 3:
                return "#{:02X}{:02X}{:02X}".format(int(nums[0]), int(nums[1]), int(nums[2]))
        return _palette.get(c.lower())

    if _B_HAS_RICH:
        parts = []
        if styles:
            for s in styles:
                m = _style_map.get(s.lower() if isinstance(s, str) else s)
                if m: parts.append(m)
        c = _resolve(fg)
        if c: parts.append(c)
        c = _resolve(bg)
        if c: parts.append("on " + c)
        style = " ".join(parts) if parts else None
        if style:
            _b_console.print(text, style=style)
        else:
            _b_console.print(text)
        return

    # ANSI fallback
    codes = []
    style_codes = {"bold":"1","dim":"2","italic":"3","underline":"4",
                   "blink":"5","reverse":"7","strike":"9"}
    if styles:
        for s in styles:
            m = _style_map.get(s.lower() if isinstance(s, str) else s)
            if m and m in style_codes:
                codes.append(style_codes[m])
    c = _resolve(fg)
    if c:
        r, g, b = int(c[1:3],16), int(c[3:5],16), int(c[5:7],16)
        codes.append("38;2;{};{};{}".format(r, g, b))
    c = _resolve(bg)
    if c:
        r, g, b = int(c[1:3],16), int(c[3:5],16), int(c[5:7],16)
        codes.append("48;2;{};{};{}".format(r, g, b))
    if codes:
        print("\\033[" + ";".join(codes) + "m" + str(text) + "\\033[0m")
    else:
        print(text)
'''

HELPER_INPUT_NUM = '''\
def _b_input(prompt=""):
    """input() с понятной ошибкой при EOF (как в интерпретаторе)."""
    try:
        return input(prompt)
    except EOFError:
        raise Exception("Ввод прерван: данных больше нет (EOF)")

def _b_input_with_default(raw, default):
    """Пустой ввод → default, иначе сырой ввод.

    Приведение типа делает _b_coerce (как в интерпретаторе) — здесь
    не конвертируем, иначе "ввод или дефолт" вёл бы себя иначе, чем в b."""
    if not str(raw).strip():
        return default
    return raw
'''

HELPER_STR = '''\
def _b_str(v):
    """Строковое представление b: None → "ничего", True/False → истина/ложь."""
    if v is None:
        return "ничего"
    if v is True:
        return "истина"
    if v is False:
        return "ложь"
    if isinstance(v, type):
        return "<класс %s>" % v.__name__
    if callable(v) and hasattr(v, "__name__"):
        return "<функция %s>" % v.__name__
    return str(v)

def _b_str_safe(fn, fallback):
    """Интерполяция: ошибка выражения → оставляем {выражение} как в интерпретаторе."""
    try:
        return _b_str(fn())
    except Exception:
        return fallback
'''

HELPER_ADD = '''\
def _b_type_name(v):
    if v is None: return "ничего"
    if isinstance(v, bool): return "бул"
    if isinstance(v, (int, float)): return "число"
    if isinstance(v, str): return "строка"
    if isinstance(v, list): return "список"
    if isinstance(v, dict): return "словарь"
    return type(v).__name__

def _b_add(l, r, line=None):
    """Сложение как в интерпретаторе: строка + число предупреждает и конкатенирует."""
    if isinstance(l, str) or isinstance(r, str):
        if type(l) is not type(r):
            _b_warn("Складываешь {} и {}".format(_b_type_name(l), _b_type_name(r)),
                     line, "Используй 'соединить' или приведи тип")
        return str(l) + str(r)
    return l + r
'''

HELPER_MATH = '''\
def _b_round(x, nd=None):
    """математика.округлить: со вторым аргументом — число знаков (как в интерпретаторе)."""
    if nd is None:
        return round(x)
    return round(x, int(nd))
'''

HELPER_PUSH = '''\
def _b_push(lst, *items):
    """Добавляет элементы в список и возвращает его (как в интерпретаторе)."""
    lst.extend(items)
    return lst
'''

HELPER_RICH = '''\
def _b_rich_print(text, style=None):
    """Печать через rich с fallback на обычный print."""
    try:
        from rich.console import Console
        Console().print(text, style=style)
    except ImportError:
        print(text)

def _b_rich_panel(text, title=None):
    try:
        from rich.console import Console
        from rich.panel import Panel
        Console().print(Panel(str(text), title=str(title) if title else None))
    except ImportError:
        print("=== {} ===\\n{}\\n===".format(title or "", text))

def _b_rich_rule(text=""):
    try:
        from rich.console import Console
        from rich.rule import Rule
        Console().print(Rule(str(text) if text else ""))
    except ImportError:
        print("-" * 40)

def _b_rich_tree(text):
    try:
        from rich.console import Console
        from rich.tree import Tree
        Console().print(Tree(str(text)))
    except ImportError:
        print(text)

def _b_rich_code(text, lang="python"):
    try:
        from rich.console import Console
        from rich.syntax import Syntax
        Console().print(Syntax(str(text), lang or "python"))
    except ImportError:
        print(text)
'''

HELPER_ASK = '''\
def _b_ask_text(prompt):
    try:
        import questionary
        return questionary.text(str(prompt)).ask()
    except ImportError:
        return input(str(prompt) + " ")

def _b_ask_password(prompt):
    try:
        import questionary
        return questionary.password(str(prompt)).ask()
    except ImportError:
        import getpass
        return getpass.getpass(str(prompt) + " ")

def _b_ask_confirm(prompt):
    try:
        import questionary
        return questionary.confirm(str(prompt)).ask()
    except ImportError:
        return input(str(prompt) + " (y/n): ").lower().startswith("y")

def _b_ask_select(prompt, choices):
    try:
        import questionary
        return questionary.select(str(prompt), choices=list(choices)).ask()
    except ImportError:
        print(prompt)
        for i, c in enumerate(choices):
            print("  {}. {}".format(i + 1, c))
        return list(choices)[int(input("> ")) - 1]

def _b_ask_checkbox(prompt, choices):
    try:
        import questionary
        return questionary.checkbox(str(prompt), choices=list(choices)).ask()
    except ImportError:
        return list(choices)

def _b_ask_path(prompt):
    try:
        import questionary
        return questionary.path(str(prompt)).ask()
    except ImportError:
        return input(str(prompt) + " ")
'''

HELPER_CRYPTO = '''\
def _b_token_hex(n=None):
    """криптография.токен: по умолчанию 16 байт (как в интерпретаторе)."""
    import secrets
    return secrets.token_hex(16 if n is None else int(n))

def _b_salt_hex(n=None):
    import secrets
    return secrets.token_bytes(16 if n is None else int(n)).hex()

def _b_key_hex(n=None):
    import secrets
    return secrets.token_bytes(32 if n is None else int(n)).hex()

def _b_password(n=None):
    """Случайный пароль (как криптография.пароль)."""
    import secrets
    length = 16 if n is None else int(n)
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%"
    return "".join(secrets.choice(alphabet) for _ in range(length))

def _b_file_hash(path):
    """SHA-256 файла (как криптография.хеш_файла)."""
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as _f:
        for chunk in iter(lambda: _f.read(4096), b""):
            h.update(chunk)
    return h.hexdigest()

def _b_aes_key(_=None):
    try:
        from cryptography.fernet import Fernet
        return Fernet.generate_key().decode()
    except ImportError:
        return "⚠ pip install cryptography"

def _b_aes_encrypt(text, key):
    try:
        from cryptography.fernet import Fernet
        f = Fernet(key.encode() if isinstance(key, str) else key)
        return f.encrypt(str(text).encode()).decode()
    except ImportError:
        return "⚠ pip install cryptography"

def _b_aes_decrypt(text, key):
    try:
        from cryptography.fernet import Fernet
        f = Fernet(key.encode() if isinstance(key, str) else key)
        return f.decrypt(text.encode() if isinstance(text, str) else text).decode()
    except ImportError:
        return "⚠ pip install cryptography"
'''

HELPER_COERCE = '''\
def _b_coerce(value, type_, line=None):
    """Мягкое приведение типа с предупреждением при неудаче (как в интерпретаторе)."""
    # ничего остаётся ничем для любого типа (как в интерпретаторе)
    if value is None:
        return None
    try:
        if type_ == "number":
            if isinstance(value, bool): return int(value)
            if isinstance(value, (int, float)): return value
            if isinstance(value, str):
                v = value.strip()
                if "." in v or "e" in v or "E" in v: return float(v)
                return int(v)
            return 0
        if type_ == "string":
            if value is True: return "истина"
            if value is False: return "ложь"
            return str(value)
        if type_ == "bool":
            if isinstance(value, str):
                return value.strip().lower() not in ("", "ложь", "false", "0", "нет", "no")
            return bool(value)
        if type_ == "list":
            if isinstance(value, list): return value
            if value is None: return []
            try: return list(value)
            except: return [value]
        if type_ == "dict":
            if isinstance(value, dict): return value
            if value is None: return {}
            return dict(value)
        return value
    except Exception:
        header = "⚠ Предупреждение (строка {}): Не удалось привести {} к {}".format(line, type(value).__name__, type_) if line else "⚠ Предупреждение: Не удалось привести {} к {}".format(type(value).__name__, type_)
        print("\\033[38;2;255;191;0m" + header + "\\033[0m")
        if type_ == "number": return 0
        if type_ == "string": return ""
        if type_ == "bool":   return False
        if type_ == "list":   return []
        if type_ == "dict":   return {}
        return value
'''

HELPER_FILE = '''\
def _b_file_read(path):
    with open(path, "r", encoding="utf-8") as _f:
        return _f.read()

def _b_file_write(path, text):
    with open(path, "w", encoding="utf-8") as _f:
        _f.write(str(text))
    return True

def _b_file_append(path, text):
    with open(path, "a", encoding="utf-8") as _f:
        _f.write(str(text))
    return True

def _b_file_delete(path):
    import os as _os
    _os.remove(path)
    return True
'''

HELPER_SHUFFLE = '''\
def _b_shuffle(lst):
    import random as _r
    lst = list(lst)
    _r.shuffle(lst)
    return lst

def _b_choice(lst, n=None):
    """рандом.выбор: один элемент или образец из n (как в интерпретаторе)."""
    import random as _r
    if n is None:
        return _r.choice(lst)
    return _r.sample(lst, int(n))
'''

HELPER_DOWNLOAD = '''\
def _b_request(url):
    """сеть.запрос с fallback, если requests не установлен (как в интерпретаторе)."""
    try:
        import requests as _r
        return _r.get(url).text
    except ImportError:
        return "⚠ Установите: pip install requests"

def _b_download(url, path):
    import requests as _r
    resp = _r.get(url)
    with open(path, "wb") as _f:
        _f.write(resp.content)
    return True
'''

HELPER_COLOR_FUNCS = '''\
_B_PALETTE = {
    "красный":"#FF0000","red":"#FF0000","зелёный":"#00FF00","green":"#00FF00",
    "синий":"#0000FF","blue":"#0000FF","жёлтый":"#FFFF00","yellow":"#FFFF00",
    "розовый":"#FFC0CB","pink":"#FFC0CB","пурпурный":"#800080","purple":"#800080",
    "бирюзовый":"#40E0D0","turquoise":"#40E0D0","изумрудный":"#50C878","emerald":"#50C878",
    "оранжевый":"#FFA500","orange":"#FFA500","коралловый":"#FF7F50","coral":"#FF7F50",
    "янтарный":"#FFBF00","amber":"#FFBF00","золотой":"#FFD700","gold":"#FFD700",
    "фиолетовый":"#8000FF","magenta":"#FF00FF","белый":"#FFFFFF","white":"#FFFFFF",
}

def _b_resolve_color(c):
    if not c: return "#FFFFFF"
    c = str(c).strip()
    if c.startswith("#"): return c
    return _B_PALETTE.get(c.lower(), "#FFFFFF")

def _b_rainbow(text):
    colors = ["#FF0000","#FF8800","#FFFF00","#00FF00","#00FFFF","#0088FF","#8800FF"]
    s = str(text)
    try:
        from rich.console import Console as _C
        from rich.text import Text as _T
        t = _T()
        for i, ch in enumerate(s):
            t.append(ch, style=colors[i % len(colors)])
        _C().print(t)
    except ImportError:
        out = ""
        for i, ch in enumerate(s):
            hex_c = colors[i % len(colors)]
            r,g,b = int(hex_c[1:3],16), int(hex_c[3:5],16), int(hex_c[5:7],16)
            out += "\\033[38;2;{};{};{}m{}".format(r, g, b, ch)
        print(out + "\\033[0m")

def _b_fire(text):
    colors = ["#FFFF00","#FFAA00","#FF6600","#FF3300","#CC0000"]
    s = str(text)
    try:
        from rich.console import Console as _C
        from rich.text import Text as _T
        t = _T()
        for i, ch in enumerate(s):
            idx = int(i / max(1, len(s)-1) * (len(colors)-1))
            t.append(ch, style=colors[idx])
        _C().print(t)
    except ImportError:
        print(s)

def _b_gradient(text, c1, c2):
    c1 = _b_resolve_color(c1); c2 = _b_resolve_color(c2)
    r1,g1,b1 = int(c1[1:3],16), int(c1[3:5],16), int(c1[5:7],16)
    r2,g2,b2 = int(c2[1:3],16), int(c2[3:5],16), int(c2[5:7],16)
    s = str(text)
    n = max(1, len(s)-1)
    try:
        from rich.console import Console as _C
        from rich.text import Text as _T
        t = _T()
        for i, ch in enumerate(s):
            r = int(r1 + (r2-r1)*i/n)
            g = int(g1 + (g2-g1)*i/n)
            b = int(b1 + (b2-b1)*i/n)
            t.append(ch, style="#{:02X}{:02X}{:02X}".format(r,g,b))
        _C().print(t)
    except ImportError:
        print(s)

def _b_mix(c1, c2):
    c1 = _b_resolve_color(c1); c2 = _b_resolve_color(c2)
    r = (int(c1[1:3],16) + int(c2[1:3],16)) // 2
    g = (int(c1[3:5],16) + int(c2[3:5],16)) // 2
    b = (int(c1[5:7],16) + int(c2[5:7],16)) // 2
    return "#{:02X}{:02X}{:02X}".format(r, g, b)

def _b_show_palette():
    try:
        from rich.console import Console as _C
        from rich.table import Table as _TB
        t = _TB(title="🎨 Палитра")
        t.add_column("Имя"); t.add_column("Hex"); t.add_column("Пример")
        seen = set()
        for name, hex_c in _B_PALETTE.items():
            if hex_c in seen: continue
            seen.add(hex_c)
            t.add_row(name, hex_c, "[{}]██████[/{}]".format(hex_c, hex_c))
        _C().print(t)
    except ImportError:
        for name, hex_c in _B_PALETTE.items():
            print("  " + name + ": " + hex_c)
'''

HELPER_FSTRING = '''\
# (не используется — f-строки Python покрывают интерполяцию {expr})
'''

HELPER_WARN = '''\
def _b_warn(message, line=None, hint=None):
    """Предупреждение в формате интерпретатора (со строкой и подсказкой)."""
    header = "⚠ Предупреждение (строка {}): {}".format(line, message) if line else "⚠ Предупреждение: {}".format(message)
    try:
        from rich.console import Console as _C
        _C().print(header, style="#FFBF00 bold")
        if hint:
            _C().print("💡 Подсказка: " + str(hint), style="#40E0D0")
    except ImportError:
        print("\\033[38;2;255;191;0m" + header + "\\033[0m")
        if hint:
            print("\\033[38;2;64;224;208m💡 Подсказка: " + str(hint) + "\\033[0m")
'''


# ===== API =====
def transpile_file(filename):
    """Транспилирует файл .b в Python-код (строка)."""
    src = Path(filename).read_text(encoding="utf-8-sig")
    return transpile_source(src)

def transpile_source(src):
    """Транспилирует исходник .b (строка) в Python-код."""
    tokens = tokenize(src)
    ast = Parser(tokens).parse()
    return Transpiler().transpile(ast)

def transpile_to_file(input_path, output_path=None):
    """Транспилирует .b файл и сохраняет в .py."""
    code = transpile_file(input_path)
    if output_path is None:
        output_path = str(Path(input_path).with_suffix(".py"))
    Path(output_path).write_text(code, encoding="utf-8")
    return output_path
