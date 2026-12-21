"""Интерпретатор b."""
import sys
import time
from pathlib import Path

from core.parser import *
from core.lexer import tokenize
from core.errors import (BError, BRuntimeError, BTypeError, BNameError,
                          BImportError, handle_warning)
from core.colors import cprint, resolve_color, rainbow, fire, gradient, mix, show_palette
from core.keywords import normalize_type
from motivations import detect_lang

# ===== Scope =====
class Scope:
    def __init__(self, parent=None):
        self.vars = {}
        self.types = {}
        self.parent = parent

    def get(self, name):
        if name in self.vars:
            return self.vars[name]
        if self.parent:
            return self.parent.get(name)
        raise BNameError(f"Переменная '{name}' не объявлена",
                        hint=f"Объяви её: пусть {name} = значение")

    def set(self, name, value, type_=None, declare=False):
        if declare:
            self.vars[name] = value
            if type_:
                self.types[name] = type_
            return
        # Присваивание уже существующей
        s = self
        while s:
            if name in s.vars:
                s.vars[name] = value
                return
            s = s.parent
        # Если нигде нет — создаём в текущем
        self.vars[name] = value

    def has(self, name):
        if name in self.vars: return True
        return self.parent.has(name) if self.parent else False

    def get_type(self, name):
        if name in self.types:
            return self.types[name]
        if self.parent:
            return self.parent.get_type(name)
        return None


# ===== Функции / классы =====
class BFunction:
    def __init__(self, name, params, body, closure):
        self.name = name
        self.params = params
        self.body = body
        self.closure = closure
    def __repr__(self):
        return f"<функция {self.name}>"

class BClass:
    def __init__(self, name, methods, attrs):
        self.name = name
        self.methods = methods
        self.attrs = attrs
    def __repr__(self):
        return f"<класс {self.name}>"

class _ModuleDict(dict):
    """Функции модуля: атрибут ищется без учёта регистра (математика.Корень)."""
    pass

class BInstance:
    def __init__(self, cls):
        self.cls = cls
        # Мутабельные атрибуты класса копируем на каждый экземпляр,
        # иначе список из класса был общим для всех объектов
        self.fields = {
            k: (list(v) if isinstance(v, list)
                else dict(v) if isinstance(v, dict)
                else set(v) if isinstance(v, set) else v)
            for k, v in cls.attrs.items()
        }
    def __repr__(self):
        return f"<{self.cls.name}>"

class ReturnSignal(Exception):
    def __init__(self, value): self.value = value

class BreakSignal(Exception): pass
class ContinueSignal(Exception): pass


# ===== Интерпретатор =====
class Interpreter:
    def __init__(self, debug=False, filename=None):
        self.debug = debug
        self.filename = filename
        self.lang = "ru"
        self.global_scope = Scope()
        self.modules = {}  # имя → dict функций
        self.step_counter = 0
        self._load_builtins()

    def _load_builtins(self):
        """Регистрируем встроенные функции."""
        self.global_scope.vars["цвет"] = self._make_color_module()
        self.global_scope.vars["color"] = self.global_scope.vars["цвет"]
        self.global_scope.vars["Цвет"] = self.global_scope.vars["цвет"]
        self.global_scope.vars["Color"] = self.global_scope.vars["цвет"]

    def _make_color_module(self):
        """Модуль-псевдообъект для цвет.радуга и т.д."""
        return _ModuleDict({
            "радуга": lambda args: rainbow(args[0] if args else ""),
            "rainbow": lambda args: rainbow(args[0] if args else ""),
            "огонь": lambda args: fire(args[0] if args else ""),
            "fire": lambda args: fire(args[0] if args else ""),
            "градиент": lambda args: gradient(args[0], args[1], args[2]),
            "gradient": lambda args: gradient(args[0], args[1], args[2]),
            "микс": lambda args: mix(args[0], args[1]),
            "mix": lambda args: mix(args[0], args[1]),
            "палитра": lambda args: show_palette(),
            "palette": lambda args: show_palette(),
        })

    def run(self, program):
        if self.filename:
            try:
                src = Path(self.filename).read_text(encoding="utf-8-sig")
                self.lang = detect_lang(src)
            except: pass

        if self.debug:
            label = "🔍 Дебаг-режим" if self.lang == "ru" else "🔍 Debug mode"
            cprint(label, fg="бирюзовый", styles=["bold"])

        start = time.time()
        stmt = None
        try:
            for stmt in program.body:
                self.exec_stmt(stmt, self.global_scope)
        except ReturnSignal:
            line = getattr(stmt, "line", None)
            raise BRuntimeError("'вернуть' можно только внутри функции", line=line)
        except BreakSignal:
            line = getattr(stmt, "line", None)
            raise BRuntimeError("'прервать' можно только внутри цикла", line=line)
        except ContinueSignal:
            line = getattr(stmt, "line", None)
            raise BRuntimeError("'продолжить' можно только внутри цикла", line=line)

        if self.debug:
            elapsed = time.time() - start
            msg = f"✅ Завершено за {elapsed:.3f}с" if self.lang == "ru" else f"✅ Done in {elapsed:.3f}s"
            cprint(msg, fg="зелёный")

    # ---------- выполнение операторов ----------
    def exec_stmt(self, stmt, scope):
        if self.debug and hasattr(stmt, 'line'):
            self.step_counter += 1
            self._debug_log(stmt)

        method = getattr(self, f"exec_{type(stmt).__name__}", None)
        if not method:
            raise BRuntimeError(f"Неизвестный узел: {type(stmt).__name__}")
        return method(stmt, scope)

    def _debug_log(self, stmt):
        name = type(stmt).__name__
        label = f"[{self.step_counter}] {name}"
        if hasattr(stmt, 'line'):
            label += f" (строка {stmt.line})"
        cprint(label, fg="серый", styles=["dim"])

    def exec_Let(self, node, scope):
        value = self.eval_expr(node.value, scope) if node.value else None
        # Приведение типа
        if node.type and node.type != "any" and value is not None:
            value = self._coerce(value, node.type, node.line)
        scope.set(node.name, value, type_=node.type, declare=True)

    def exec_Assign(self, node, scope):
        value = self.eval_expr(node.value, scope)
        target = node.target
        if isinstance(target, Name):
            # Проверка типа
            t = scope.get_type(target.name) if scope.has(target.name) else None
            if t and t != "any":
                value = self._coerce(value, t, node.line)
            scope.set(target.name, value)
        elif isinstance(target, Index):
            obj = self.eval_expr(target.obj, scope)
            idx = self.eval_expr(target.idx, scope)
            try:
                obj[idx] = value
            except Exception:
                raise BRuntimeError(
                    f"Нельзя присвоить элемент по индексу в {self._type_name(obj)}",
                    line=node.line,
                    hint="Присваивать по индексу можно только список или словарь")
        elif isinstance(target, Attr):
            obj = self.eval_expr(target.obj, scope)
            if isinstance(obj, BInstance):
                obj.fields[target.attr] = value
            elif isinstance(obj, dict):
                obj[target.attr] = value
            else:
                raise BRuntimeError(f"Нельзя присвоить атрибут {target.attr}", line=node.line)
        else:
            raise BRuntimeError("Невозможное присваивание", line=node.line)

    def exec_Print(self, node, scope):
        parts = []
        printed_itself = False
        for a in node.args:
            v = self.eval_expr(a, scope)
            # Вызовы вида цвет.радуга / богатый.печать печатают сами себя
            # и возвращают None — не дублируем вывод и не теряем остальные
            # аргументы (в т.ч. печать ничего → "ничего")
            if v is None and self._is_self_printing(a):
                printed_itself = True
                continue
            parts.append(self._stringify(v))

        if printed_itself and not parts:
            return

        text = " ".join(parts) if parts else ""
        cprint(text, fg=node.fg, bg=node.bg, styles=node.styles)

    def _is_self_printing(self, node):
        """Вызов функции, которая печатает сама себя (цвет.радуга и т.п.)."""
        return (isinstance(node, Call)
                and isinstance(node.func, Attr)
                and isinstance(node.func.obj, Name)
                and node.func.obj.name.lower() in ("цвет", "color", "богатый", "rich"))

    # Блоки if/while/for/try выполняются в ТЕКУЩЕЙ области видимости
    # (как в сгенерированном Python): переменная, объявленная через
    # «пусть» внутри блока, видна после него. Раньше каждый блок получал
    # дочерний Scope, и интерпретатор расходился с транспайлером.

    def exec_If(self, node, scope):
        if self._truthy(self.eval_expr(node.cond, scope)):
            self._exec_block(node.body, scope)
            return
        for econd, ebody in node.elifs:
            if self._truthy(self.eval_expr(econd, scope)):
                self._exec_block(ebody, scope)
                return
        if node.else_body:
            self._exec_block(node.else_body, scope)

    def exec_While(self, node, scope):
        while self._truthy(self.eval_expr(node.cond, scope)):
            try:
                self._exec_block(node.body, scope)
            except BreakSignal:
                break
            except ContinueSignal:
                continue

    def exec_For(self, node, scope):
        if node.iterable is not None:
            it = self.eval_expr(node.iterable, scope)
            try:
                iterator = iter(it)
            except TypeError:
                raise BRuntimeError(
                    f"Нельзя пройтись циклом по {self._type_name(it)}",
                    line=node.line,
                    hint="Цикл «для … в …» работает по списку, строке или словарю")
            for v in iterator:
                scope.set(node.var, v, declare=True)
                try:
                    self._exec_block(node.body, scope)
                except BreakSignal: break
                except ContinueSignal: continue
        else:
            start = self.eval_expr(node.start, scope)
            end = self.eval_expr(node.end, scope)
            step = self.eval_expr(node.step, scope) if node.step else 1
            try:
                start_i, end_i, step_i = int(start), int(end), int(step)
            except (TypeError, ValueError):
                raise BRuntimeError(
                    "Границы и шаг цикла должны быть числами",
                    line=node.line,
                    hint="Проверь значения в заголовке цикла")
            if step_i == 0:
                raise BRuntimeError(
                    "Шаг цикла не может быть 0",
                    line=node.line,
                    hint="Используй шаг 1, 2 или -1")
            # по умолчанию включительно
            if not node.exclusive:
                if step_i > 0: end_v = end_i + 1
                else: end_v = end_i - 1
            else:
                end_v = end_i
            for v in range(start_i, end_v, step_i):
                scope.set(node.var, v, declare=True)
                try:
                    self._exec_block(node.body, scope)
                except BreakSignal: break
                except ContinueSignal: continue

    def _exec_block(self, body, scope):
        for stmt in body:
            self.exec_stmt(stmt, scope)

    def exec_FunctionDef(self, node, scope):
        fn = BFunction(node.name, node.params, node.body, scope)
        scope.set(node.name, fn, declare=True)

    def exec_ClassDef(self, node, scope):
        methods = {}
        attrs = {}
        for stmt in node.body:
            if isinstance(stmt, FunctionDef):
                methods[stmt.name] = BFunction(stmt.name, stmt.params, stmt.body, scope)
            elif isinstance(stmt, Let):
                attrs[stmt.name] = self.eval_expr(stmt.value, scope) if stmt.value else None
        cls = BClass(node.name, methods, attrs)
        scope.set(node.name, cls, declare=True)

    def exec_Return(self, node, scope):
        v = self.eval_expr(node.value, scope) if node.value else None
        raise ReturnSignal(v)

    def exec_Import(self, node, scope):
        from stdlib import load_module
        mod = load_module(node.name)
        if mod is None:
            raise BImportError(
                f"Модуль '{node.name}' не найден",
                line=node.line,
                hint="Доступные: рандом, математика, время, файл, текст, сеть, система, криптография, богатый, вопрос"
            )
        # Регистрируем модуль как объект с его функциями
        functions = _ModuleDict(mod["functions"])
        scope.set(node.name, functions, declare=True)
        self.modules[node.name.lower()] = functions
        # Также регистрируем алиасы имени модуля (импорт рандом → random.*)
        for alias in mod.get("aliases", []):
            scope.set(alias, functions, declare=True)
            self.modules[alias.lower()] = functions

    def exec_Try(self, node, scope):
        try:
            self._exec_block(node.body, scope)
        except (ReturnSignal, BreakSignal, ContinueSignal):
            # Сигналы управления ПРОХОДЯТ сквозь try — иначе return/break
            # внутри try молча теряются, а catch срабатывает на пустом месте
            raise
        except BError as e:
            if node.catch_body:
                if node.catch_var:
                    scope.set(node.catch_var, str(e.message), declare=True)
                self._exec_block(node.catch_body, scope)
            else:
                raise
        except Exception as e:
            if node.catch_body:
                if node.catch_var:
                    scope.set(node.catch_var, str(e), declare=True)
                self._exec_block(node.catch_body, scope)
            else:
                raise
        finally:
            if node.finally_body:
                self._exec_block(node.finally_body, scope)

    def exec_Throw(self, node, scope):
        v = self.eval_expr(node.value, scope)
        raise BRuntimeError(str(v), line=node.line)

    def exec_WarnNode(self, node, scope):
        v = self.eval_expr(node.value, scope)
        handle_warning(str(v), line=node.line, lang=self.lang)

    def exec_Pass(self, node, scope): pass
    def exec_Break(self, node, scope): raise BreakSignal()
    def exec_Continue(self, node, scope): raise ContinueSignal()
    def exec_ExprStmt(self, node, scope): self.eval_expr(node.expr, scope)

    # ---------- выражения ----------
    def eval_expr(self, node, scope):
        method = getattr(self, f"eval_{type(node).__name__}", None)
        if not method:
            raise BRuntimeError(f"Неизвестное выражение: {type(node).__name__}")
        return method(node, scope)

    def eval_Num(self, n, s): return n.value
    def eval_Str(self, n, s):
        if n.has_interp:
            return self._interpolate(n.value, s)
        return n.value
    def eval_Bool(self, n, s): return n.value
    def eval_Null(self, n, s): return None
    def eval_Name(self, n, s):
        try:
            return s.get(n.name)
        except BNameError:
            low = n.name.lower()
            # Синонимы self и встроенный цвет — в любом регистре (Я, Self, ЦВЕТ)
            if low in ("я", "self", "this"):
                try:
                    return s.get(low)
                except BNameError:
                    pass
            if low in ("цвет", "color"):
                return self.global_scope.vars.get("цвет")
            # Модули можно писать в любом регистре: Рандом.кубик, RANDOM.кубик
            mod = self.modules.get(low)
            if mod is not None:
                return mod
            raise

    def eval_ListLit(self, n, s):
        return [self.eval_expr(i, s) for i in n.items]

    def eval_DictLit(self, n, s):
        return {self.eval_expr(k, s): self.eval_expr(v, s) for k, v in n.pairs}

    def eval_BinOp(self, n, s):
        op = n.op
        l = self.eval_expr(n.left, s)
        # «и»/«или» возвращают значение операнда (как в Python у
        # транспайлера), а не bool: 0 или 5 → 5, "x" и "y" → "y"
        if op == "and":
            return self.eval_expr(n.right, s) if self._truthy(l) else l
        if op == "or":
            return l if self._truthy(l) else self.eval_expr(n.right, s)
        r = self.eval_expr(n.right, s)
        try:
            if op == "+":
                if isinstance(l, str) or isinstance(r, str):
                    if type(l) != type(r) and not (isinstance(l, str) and isinstance(r, str)):
                        handle_warning(
                            f"Складываешь {self._type_name(l)} и {self._type_name(r)}",
                            line=n.line,
                            hint="Используй 'соединить' или приведи тип",
                            lang=self.lang
                        )
                    return str(l) + str(r)
                return l + r
            if op == "-": return l - r
            if op == "*":
                if isinstance(l, str) and isinstance(r, int): return l * r
                if isinstance(r, str) and isinstance(l, int): return r * l
                return l * r
            if op == "/":
                if r == 0:
                    raise BRuntimeError("Деление на ноль", line=n.line,
                                        hint="Проверь знаменатель")
                return l / r
            if op == "%": return l % r
            if op == "==": return l == r
            if op == "!=": return l != r
            if op == "<": return l < r
            if op == ">": return l > r
            if op == "<=": return l <= r
            if op == ">=": return l >= r
        except BError:
            raise
        except Exception as e:
            raise BRuntimeError(f"Ошибка операции {op}: {e}", line=n.line)

    def eval_UnaryOp(self, n, s):
        v = self.eval_expr(n.operand, s)
        if n.op == "-":
            try:
                return -v
            except Exception:
                raise BRuntimeError(
                    f"Нельзя применить минус к {self._type_name(v)}",
                    line=n.line,
                    hint="Минус работает только с числами")
        if n.op == "not": return not self._truthy(v)
        return v

    def eval_Attr(self, n, s):
        obj = self.eval_expr(n.obj, s)
        return self._attr_value(obj, n.attr, n.line)

    def _attr_value(self, obj, attr, line):
        """Значение атрибута: поле, ключ словаря или метод строки/списка.

        Методы строк/списков возвращают ЗНАЧЕНИЕ (с.верх → "ВЕРХ",
        л.сортировать → отсортированный список), а не функцию."""
        if isinstance(obj, dict):
            if attr in obj:
                return obj[attr]
            # Функции модулей не чувствительны к регистру (математика.Корень)
            if isinstance(obj, _ModuleDict) and attr.lower() in obj:
                return obj[attr.lower()]
            raise BNameError(f"Нет атрибута '{attr}'", line=line)
        if isinstance(obj, BInstance):
            if attr in obj.fields:
                return obj.fields[attr]
            if attr in obj.cls.methods:
                return ("method", obj, obj.cls.methods[attr])
            raise BNameError(f"Нет атрибута '{attr}' у {obj.cls.name}", line=line)
        if isinstance(obj, str):
            return _str_method(obj, attr, (), line)
        if isinstance(obj, list):
            return _list_method(obj, attr, (), line)
        raise BNameError(f"Нет атрибута '{attr}'", line=line)

    def eval_Index(self, n, s):
        obj = self.eval_expr(n.obj, s)
        idx = self.eval_expr(n.idx, s)
        try:
            return obj[idx]
        except Exception as e:
            raise BRuntimeError(f"Ошибка индексации: {e}", line=n.line)

    def eval_Call(self, n, s):
        if isinstance(n.func, Attr):
            # Вычисляем объект один раз (важно для вызовов вида ф().метод())
            obj = self.eval_expr(n.func.obj, s)
            if isinstance(obj, str):
                args = [self.eval_expr(a, s) for a in n.args]
                return _str_method(obj, n.func.attr, args, n.line)
            if isinstance(obj, list):
                args = [self.eval_expr(a, s) for a in n.args]
                return _list_method(obj, n.func.attr, args, n.line)
            func = self._attr_value(obj, n.func.attr, n.line)
        else:
            func = self.eval_expr(n.func, s)
        args = [self.eval_expr(a, s) for a in n.args]
        return self._call(func, args, n.line)

    def eval_InputExpr(self, n, s):
        prompt = self.eval_expr(n.prompt, s) if n.prompt else ""
        try:
            raw = input(str(prompt))
        except EOFError:
            # Раньше здесь была пустая строка — из-за этого программа
            # с `ввод ... или 0` зацикливалась навсегда при нехватке данных
            raise BRuntimeError(
                "Ввод прерван: данных больше нет (EOF)", line=n.line,
                hint="Программа ждёт ввод, а поток данных закончился"
            )
        # KeyboardInterrupt НЕ ловим — пусть летит наверх
        if not raw.strip() and n.default is not None:
            return self.eval_expr(n.default, s)
        return raw

    # ---------- вспомогательные ----------
    def _check_arity(self, name, expected, args, line):
        if len(args) != expected:
            raise BRuntimeError(
                f"'{name}' ожидает аргументов: {expected}, передано: {len(args)}",
                line=line,
                hint="Проверь вызов — должно быть ровно столько аргументов, сколько параметров")

    def _call(self, func, args, line):
        if isinstance(func, BFunction):
            self._check_arity(func.name, len(func.params), args, line)
            scope = Scope(func.closure)
            for (pname, ptype), val in zip(func.params, args):
                if ptype and ptype != "any":
                    val = self._coerce(val, ptype, line)
                scope.set(pname, val, type_=ptype, declare=True)
            try:
                self._exec_block(func.body, scope)
            except ReturnSignal as r:
                return r.value
            except BreakSignal:
                raise BRuntimeError("'прервать' можно только внутри цикла", line=line)
            except ContinueSignal:
                raise BRuntimeError("'продолжить' можно только внутри цикла", line=line)
            return None
        if isinstance(func, BClass):
            inst = BInstance(func)
            if "инит" in func.methods or "init" in func.methods:
                init = func.methods.get("инит") or func.methods.get("init")
                self._check_arity(func.name, len(init.params), args, line)
                scope = Scope(init.closure)
                scope.set("я", inst, declare=True)
                scope.set("self", inst, declare=True)
                scope.set("this", inst, declare=True)
                for (pname, ptype), val in zip(init.params, args):
                    if ptype and ptype != "any":
                        val = self._coerce(val, ptype, line)
                    scope.set(pname, val, type_=ptype, declare=True)
                try:
                    self._exec_block(init.body, scope)
                except ReturnSignal: pass
                except BreakSignal:
                    raise BRuntimeError("'прервать' можно только внутри цикла", line=line)
                except ContinueSignal:
                    raise BRuntimeError("'продолжить' можно только внутри цикла", line=line)
            elif args:
                raise BRuntimeError(
                    f"Класс '{func.name}' не принимает аргументы (нет функции инит)",
                    line=line,
                    hint=f"Добавь в класс {func.name} функцию инит с параметрами")
            return inst
        if isinstance(func, tuple) and func[0] == "method":
            _, inst, bfn = func
            self._check_arity(bfn.name, len(bfn.params), args, line)
            scope = Scope(bfn.closure)
            scope.set("я", inst, declare=True)
            scope.set("self", inst, declare=True)
            scope.set("this", inst, declare=True)
            for (pname, ptype), val in zip(bfn.params, args):
                if ptype and ptype != "any":
                    val = self._coerce(val, ptype, line)
                scope.set(pname, val, type_=ptype, declare=True)
            try:
                self._exec_block(bfn.body, scope)
            except ReturnSignal as r:
                return r.value
            except BreakSignal:
                raise BRuntimeError("'прервать' можно только внутри цикла", line=line)
            except ContinueSignal:
                raise BRuntimeError("'продолжить' можно только внутри цикла", line=line)
            return None
        if callable(func):
            # Python-функция (из stdlib или встроенная).
            # Оборачиваем ошибки в BRuntimeError, чтобы пользователь видел
            # понятное сообщение, а не «внутреннюю ошибку» с traceback.
            try:
                return func(args)
            except BError:
                raise
            except TypeError:
                # На случай функций, принимающих аргументы отдельно
                try:
                    return func(*args)
                except BError:
                    raise
                except Exception as e:
                    raise BRuntimeError(
                        f"Ошибка вызова: {e}", line=line,
                        hint="Проверь аргументы — возможно, их не хватает"
                    )
            except IndexError:
                raise BRuntimeError(
                    "Не хватает аргументов", line=line,
                    hint="Проверь, все ли аргументы переданы"
                )
            except Exception as e:
                raise BRuntimeError(
                    f"Ошибка вызова: {e}", line=line,
                    hint="Проверь аргументы вызова"
                )
        if isinstance(func, dict):
            raise BRuntimeError(
                "Пытаешься вызвать модуль как функцию. Используй модуль.функция",
                line=line
            )
        raise BRuntimeError(f"Нельзя вызвать {type(func).__name__}", line=line)

    def _coerce(self, value, type_, line=None):
        # ничего остаётся ничем для любого типа (не "None"/0/пустой список)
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
                return list(value)
            if type_ == "dict":
                if isinstance(value, dict): return value
                return dict(value)
            return value
        except Exception:
            handle_warning(
                f"Не удалось привести {type(value).__name__} к {type_}",
                line=line, lang=self.lang
            )
            if type_ == "number": return 0
            if type_ == "string": return ""
            if type_ == "bool":   return False
            if type_ == "list":   return []
            if type_ == "dict":   return {}
            return value

    def _truthy(self, v):
        if v is None: return False
        if isinstance(v, bool): return v
        if isinstance(v, (int, float)): return v != 0
        if isinstance(v, str): return len(v) > 0
        if isinstance(v, (list, dict)): return len(v) > 0
        return bool(v)

    def _stringify(self, v):
        # Метод объекта как значение — не показываем внутреннюю обёртку
        if isinstance(v, tuple) and len(v) == 3 and v[0] == "method":
            return f"<функция {v[2].name}>"
        if v is None: return "ничего"
        if v is True: return "истина"
        if v is False: return "ложь"
        return str(v)

    def _type_name(self, v):
        if v is None: return "ничего"
        if isinstance(v, bool): return "бул"
        if isinstance(v, int): return "число"
        if isinstance(v, float): return "число"
        if isinstance(v, str): return "строка"
        if isinstance(v, list): return "список"
        if isinstance(v, dict): return "словарь"
        return type(v).__name__

    def _interpolate(self, s, scope):
        """{выражение} внутри строки; {{ и }} — экранированные скобки."""
        out = []
        i = 0
        while i < len(s):
            if s[i:i + 2] == "{{":
                out.append("{")
                i += 2
                continue
            if s[i:i + 2] == "}}":
                out.append("}")
                i += 2
                continue
            if s[i] == "{":
                end = _interp_end(s, i)
                if end is None:
                    out.append(s[i:])
                    break
                expr = s[i + 1:end].strip()
                out.append(self._interp_value(expr, scope))
                i = end + 1
                continue
            out.append(s[i])
            i += 1
        return "".join(out)

    def _interp_value(self, expr, scope):
        try:
            tokens = tokenize(expr)
            filtered = [t for t in tokens if t.type not in (TokType.INDENT, TokType.NEWLINE)]
            p = Parser(filtered)
            p._allow_amp = True
            node = p.parse_expr()
            return self._stringify(self.eval_expr(node, scope))
        except Exception as e:
            if self.debug:
                print(f"DEBUG Interpolation Error: {e}")
            # Неудавшееся выражение оставляем как есть (как задумано раньше)
            return "{" + expr + "}"


def _interp_end(s, start):
    """Индекс закрывающей '}' для '{' в позиции start (с учётом вложенности и строк)."""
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


# ===== Методы строк/списков =====
def _str_method(s, name, args, line=None):
    """Метод строки. Возвращает значение (с.верх → "ВЕРХ"),
    аргументы передаются при вызове: с.разбить(", ")."""
    name = name.lower()
    if name in ("длина", "len"):
        return len(s)
    if name in ("верх", "upper"):
        return s.upper()
    if name in ("низ", "lower"):
        return s.lower()
    if name in ("обрезать", "trim", "strip"):
        return s.strip()
    if name in ("разбить", "split"):
        return s.split(args[0] if args else None)
    if name in ("заменить", "replace"):
        if len(args) < 2:
            raise BRuntimeError(
                "Методу 'заменить' нужно 2 аргумента", line=line,
                hint='Используй: с.заменить("старое", "новое")'
            )
        return s.replace(args[0], args[1])
    if name in ("найти", "find"):
        if not args:
            raise BRuntimeError(
                "Методу 'найти' нужен 1 аргумент", line=line,
                hint='Используй: с.найти "подстрока"'
            )
        return s.find(args[0])
    raise BNameError(f"Нет метода '{name}' у строки", line=line)

def _list_method(lst, name, args, line=None):
    """Метод списка. Возвращает значение; добавить/сортировать меняют список."""
    name = name.lower()
    if name in ("длина", "len"):
        return len(lst)
    if name in ("добавить", "push", "append"):
        for a in args:
            lst.append(a)
        return lst
    if name in ("убрать", "pop"):
        try:
            return lst.pop(int(args[0])) if args else lst.pop()
        except IndexError:
            raise BRuntimeError("Список пуст — убирать нечего", line=line)
        except (TypeError, ValueError):
            raise BRuntimeError(f"Индекс должен быть числом: {args[0]!r}", line=line)
    if name in ("сортировать", "sort"):
        try:
            lst.sort()
        except TypeError:
            raise BRuntimeError(
                "Нельзя отсортировать список с разными типами", line=line,
                hint="Приведи элементы к одному типу"
            )
        return lst
    raise BNameError(f"Нет метода '{name}' у списка", line=line)
