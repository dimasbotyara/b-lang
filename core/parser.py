"""Парсер b — строит AST из токенов."""
from core.lexer import TokType, Token
from core.errors import BSyntaxError
from core.keywords import *
from core import keywords as KW

# ===== Узлы AST =====
class Node: pass

class Program(Node):
    def __init__(self, body): self.body = body

class Let(Node):
    def __init__(self, name, type_, value, line):
        self.name, self.type, self.value, self.line = name, type_, value, line

class Assign(Node):
    def __init__(self, target, value, line):
        self.target, self.value, self.line = target, value, line

class Print(Node):
    def __init__(self, args, fg, bg, styles, line):
        self.args, self.fg, self.bg, self.styles, self.line = args, fg, bg, styles, line

class If(Node):
    def __init__(self, cond, body, elifs, else_body, line):
        self.cond, self.body, self.elifs, self.else_body, self.line = cond, body, elifs, else_body, line

class While(Node):
    def __init__(self, cond, body, line):
        self.cond, self.body, self.line = cond, body, line

class For(Node):
    def __init__(self, var, start, end, step, exclusive, iterable, body, line):
        self.var, self.start, self.end, self.step = var, start, end, step
        self.exclusive, self.iterable, self.body, self.line = exclusive, iterable, body, line

class FunctionDef(Node):
    def __init__(self, name, params, body, line):
        self.name, self.params, self.body, self.line = name, params, body, line

class ClassDef(Node):
    def __init__(self, name, body, line):
        self.name, self.body, self.line = name, body, line

class Return(Node):
    def __init__(self, value, line):
        self.value, self.line = value, line

class Import(Node):
    def __init__(self, name, line):
        self.name, self.line = name, line

class Try(Node):
    def __init__(self, body, catch_var, catch_body, finally_body, line):
        self.body = body
        self.catch_var = catch_var
        self.catch_body = catch_body
        self.finally_body = finally_body
        self.line = line

class Throw(Node):
    def __init__(self, value, line):
        self.value, self.line = value, line

class WarnNode(Node):
    def __init__(self, value, line):
        self.value, self.line = value, line

class Pass(Node):
    def __init__(self, line): self.line = line

class Break(Node):
    def __init__(self, line): self.line = line

class Continue(Node):
    def __init__(self, line): self.line = line

class BinOp(Node):
    def __init__(self, op, left, right, line):
        self.op, self.left, self.right, self.line = op, left, right, line

class UnaryOp(Node):
    def __init__(self, op, operand, line):
        self.op, self.operand, self.line = op, operand, line

class Num(Node):
    def __init__(self, value, line): self.value, self.line = value, line

class Str(Node):
    def __init__(self, value, line, has_interp=False):
        self.value, self.line, self.has_interp = value, line, has_interp

class Bool(Node):
    def __init__(self, value, line): self.value, self.line = value, line

class Null(Node):
    def __init__(self, line): self.line = line

class Name(Node):
    def __init__(self, name, line): self.name, self.line = name, line

class ListLit(Node):
    def __init__(self, items, line): self.items, self.line = items, line

class DictLit(Node):
    def __init__(self, pairs, line): self.pairs, self.line = pairs, line

class Index(Node):
    def __init__(self, obj, idx, line): self.obj, self.idx, self.line = obj, idx, line

class Attr(Node):
    def __init__(self, obj, attr, line): self.obj, self.attr, self.line = obj, attr, line

class Call(Node):
    def __init__(self, func, args, line):
        self.func, self.args, self.line = func, args, line

class InputExpr(Node):
    def __init__(self, prompt, strict, default, line):
        self.prompt, self.strict, self.default, self.line = prompt, strict, default, line

class ExprStmt(Node):
    def __init__(self, expr, line): self.expr, self.line = expr, line


# ===== Парсер =====
class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0
        # Внутри выражения (условия, скобки, правая часть) && — логическое «и»;
        # на уровне строки-предложения && остаётся разделителем команд
        self._allow_amp = False

    # ---------- утилиты ----------
    def peek(self, offset=0):
        return self.tokens[self.pos + offset] if self.pos + offset < len(self.tokens) else self.tokens[-1]

    def advance(self):
        t = self.tokens[self.pos]
        self.pos += 1
        return t

    def match(self, type_, value=None):
        t = self.peek()
        if t.type != type_:
            return False
        if value is not None:
            if isinstance(value, set):
                return t.value is not None and str(t.value).lower() in value
            return t.value == value
        return True

    def consume(self, type_, value=None, msg=None):
        if not self.match(type_, value):
            t = self.peek()
            raise BSyntaxError(
                msg or f"Ожидался {type_} {value}, получено {t.type} {t.value!r}",
                line=t.line
            )
        return self.advance()

    def eat_newlines(self):
        while self.peek().type == TokType.NEWLINE or self.peek().type == TokType.INDENT:
            # INDENT без последующего значимого содержимого — пропустить
            if self.peek().type == TokType.INDENT:
                nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
                if nxt and nxt.type == TokType.NEWLINE:
                    self.advance()
                    self.advance()
                    continue
                return
            self.advance()

    def current_indent(self):
        """Возвращает отступ текущей строки (если указатель на INDENT)."""
        t = self.peek()
        if t.type == TokType.INDENT:
            return t.value
        return None

    # ---------- parse ----------
    def parse(self):
        body = []
        self.eat_newlines()
        while self.peek().type != TokType.EOF:
            stmts = self.parse_statement_line(parent_indent=-1)
            if stmts:
                body.extend(stmts if isinstance(stmts, list) else [stmts])
            self.eat_newlines()
        return Program(body)

    def parse_block(self, parent_indent):
        """Парсит блок — строки с отступом > parent_indent."""
        body = []
        self.eat_newlines()
        while self.peek().type != TokType.EOF:
            ind = self.current_indent()
            if ind is None or ind <= parent_indent:
                break
            stmts = self.parse_statement_line(parent_indent=ind)
            if stmts:
                body.extend(stmts if isinstance(stmts, list) else [stmts])
            self.eat_newlines()
        if not body:
            # Пустой блок — вставим Pass
            body.append(Pass(self.peek().line))
        return body

    def parse_statement_line(self, parent_indent):
        """Парсит одну логическую строку (может содержать && — несколько операторов)."""
        # Пропускаем INDENT
        line_indent = 0
        if self.peek().type == TokType.INDENT:
            line_indent = self.peek().value
            self.advance()

        # Пустая строка?
        if self.peek().type == TokType.NEWLINE:
            self.advance()
            return []

        stmts = [self.parse_statement(parent_indent, line_indent)]
        while self.peek().type == TokType.AMP:
            self.advance()
            # Пустые разделители (&&/;) подряд и разделитель в конце строки — можно
            while self.peek().type == TokType.AMP:
                self.advance()
            if self.peek().type in (TokType.NEWLINE, TokType.EOF, TokType.INDENT):
                break
            stmts.append(self.parse_statement(parent_indent, line_indent))

        # Съесть newline. Остальные токены в той же строке — ошибка:
        # раньше они молча парсились как «следующий оператор»
        # (`пусть x = 5 6` тихо игнорировал 6 и выключал тело функции
        # при `функция f a b`).
        if self.peek().type == TokType.NEWLINE:
            self.advance()
        elif self.peek().type not in (TokType.EOF, TokType.INDENT):
            t = self.peek()
            raise BSyntaxError(
                f"Неожиданный токен после оператора: {t.value!r}",
                line=t.line,
                hint="Возможно, пропущен оператор + - * / или разделитель && между командами"
            )
        return stmts

    def parse_statement(self, parent_indent, line_indent=0):
        t = self.peek()

        if t.type == TokType.IDENT:
            w = t.value.lower()
            if w in LET:
                return self.parse_let()
            if w in PRINT:
                return self.parse_print()
            if w in IF:
                return self.parse_if(line_indent)
            if w in WHILE:
                return self.parse_while(line_indent)
            if w in FOR:
                return self.parse_for(line_indent)
            if w in FUNCTION:
                return self.parse_function(line_indent)
            if w in CLASS:
                return self.parse_class(line_indent)
            if w in RETURN:
                return self.parse_return()
            if w in IMPORT:
                return self.parse_import()
            if w in TRY:
                return self.parse_try(line_indent)
            if w in THROW:
                return self.parse_throw()
            if w in WARN:
                return self.parse_warn()
            if w in PASS:
                self.advance()
                return Pass(t.line)
            if w in BREAK:
                self.advance()
                return Break(t.line)
            if w in CONTINUE:
                self.advance()
                return Continue(t.line)

        # Присваивание или выражение
        return self.parse_assign_or_expr()

    # ---------- конкретные конструкции ----------
    def parse_let(self):
        line = self.peek().line
        self.advance()  # let
        name_tok = self.consume(TokType.IDENT)
        name = name_tok.value
        type_ = "any"
        # Опциональный тип
        if self.peek().type == TokType.IDENT and self.peek().value.lower() in TYPES:
            type_ = KW.normalize_type(self.advance().value)
        value = None
        if self.peek().type == TokType.ASSIGN:
            self.advance()
            value = self._parse_expr_amp()
        elif self.peek().type == TokType.IDENT and self.peek().value.lower() in NEW:
            # пусть пёс новый Собака "Шарик" — создание объекта без '='
            value = self._parse_expr_amp()
        elif not self._is_print_terminator():
            # пусть м рандом.монетка — значение без '=' (как и с «новый» выше).
            # Раньше хвост строки молча становился отдельным оператором.
            value = self._parse_expr_amp()
        return Let(name, type_, value, line)

    def parse_assign_or_expr(self):
        line = self.peek().line
        expr = self.parse_expr()
        if self.peek().type == TokType.ASSIGN:
            self.advance()
            value = self._parse_expr_amp()
            return Assign(expr, value, line)
        return ExprStmt(expr, line)

    def parse_print(self):
        line = self.peek().line
        self.advance()
        args = []
        fg, bg, styles = None, None, []

        if not self._is_print_terminator() and not self._is_print_modifier():
            # Бесскобочные вызовы (цвет.радуга "x", рандом.число 1, 100)
            # собирает сам parse_expr через постфикс
            args.append(self.parse_expr())
            while self.peek().type == TokType.COMMA:
                self.advance()
                if self._is_print_terminator() or self._is_print_modifier():
                    break
                args.append(self.parse_expr())

        # Разбор модификаторов (цвет / стили / фон)
        while self._is_print_modifier():
            w = self.peek().value.lower()
            if w in COLOR:
                self.advance()
                fg = self._parse_color_value()
            elif w in BG:
                self.advance()
                bg = self._parse_color_value()
            elif w in STYLES:
                styles.append(self.advance().value.lower())
            else:
                break

        return Print(args, fg, bg, styles, line)

    def _is_print_terminator(self):
        t = self.peek()
        return t.type in (TokType.NEWLINE, TokType.EOF, TokType.AMP)

    def _is_print_modifier(self):
        """Проверяет, является ли следующий токен модификатором печати (цвет/фон/стиль).

        Важно: 'цвет.радуга' — это НЕ модификатор, а обращение к атрибуту!
        Если после ключевого слова идёт точка — это выражение.
        """
        t = self.peek()
        if t.type != TokType.IDENT:
            return False
        w = t.value.lower()

        if w not in COLOR and w not in BG and w not in STYLES:
            return False

        # Смотрим вперёд — если дальше точка, то это обращение к атрибуту (цвет.радуга)
        nxt = self.peek(1)
        if nxt and nxt.type == TokType.DOT:
            return False

        # Также: если это 'цвет'/'color' и дальше скобка — это тоже вызов функции
        if nxt and nxt.type == TokType.LPAREN:
            return False

        return True

    def _is_module_name(self, name):
        """Проверяет, является ли имя импортированным модулем.

        Модуль считается известным, если он есть в stdlib или в списке
        встроенных объектов (цвет/color).
        """
        name = name.lower()
        # встроенные спец-объекты
        if name in ("цвет", "color"):
            return True
        # модули из stdlib
        try:
            from stdlib import all_modules
            return name in all_modules()
        except Exception:
            # подстраховка — известные имена
            return name in {
                "рандом", "random", "математика", "math", "время", "time",
                "файл", "file", "текст", "text", "сеть", "net",
                "система", "sys", "криптография", "crypto",
                "богатый", "rich", "вопрос", "ask",
            }

    # Идентификаторы, которые НЕ могут быть аргументами бесскобочного вызова:
    # операторы словами, модификаторы печати, опции циклов и т.п.
    _NOT_ARG_WORDS = (
        COLOR | BG | STYLES |
        AND | OR | NOT | EQ | NEQ | GT | LT | GTE | LTE |
        ADD | SUB | MUL | DIV | MOD |
        IN | STEP | EXCLUSIVE | STRICT
    )

    def _starts_expr(self, t):
        """Может ли токен начинать аргумент бесскобочного вызова
        (после модуль.функция / объект.метод).

        Скобки и квадраты не входят сюда: вызов со скобками и индексацию
        обрабатывает сам постфиксный цикл. Операторы (в т.ч. '-') не входят:
        без этого `л.длина - 1` превратилось бы в вызов `л.длина(-1)`."""
        if t.type in (TokType.NUMBER, TokType.STRING, TokType.LBRACE):
            return True
        if t.type == TokType.IDENT:
            w = t.value.lower()
            if w in self._NOT_ARG_WORDS:
                return False
            return True
        return False

    def _parse_color_value(self):
        """Парсит имя цвета, #hex, rgb R,G,B."""
        t = self.peek()
        # rgb R,G,B
        if t.type == TokType.IDENT and t.value.lower() == "rgb":
            self.advance()
            r = int(self.consume(TokType.NUMBER).value)
            self.consume(TokType.COMMA)
            g = int(self.consume(TokType.NUMBER).value)
            self.consume(TokType.COMMA)
            b = int(self.consume(TokType.NUMBER).value)
            return f"rgb({r},{g},{b})"
        # #hex — но # не токен. Проверим: если OP "#"? Хак: будем принимать строку.
        # Либо имя (ident)
        if t.type == TokType.IDENT:
            return self.advance().value
        if t.type == TokType.STRING:
            return self.advance().value
        if t.type == TokType.OP and t.value == "#":
            # unlikely path
            self.advance()
            # собрать hex
            nxt = self.advance()
            return "#" + str(nxt.value)
        # Если число — может быть hex подобие? Пропускаем
        raise BSyntaxError(
            f"Ожидался цвет, получено {t.value!r}",
            line=t.line,
            hint="Используй имя (красный), #FF0000 или rgb 255,0,0"
        )

    def parse_if(self, parent_indent):
        line = self.peek().line
        self.advance()  # if
        cond = self._parse_expr_amp()
        self._eat_block_colon()
        body = self.parse_block(parent_indent)
        elifs = []
        else_body = None

        # elif/else
        self.eat_newlines()
        while True:
            ind = self.current_indent()
            if ind != parent_indent and parent_indent != -1:
                # для верхнеуровневых if parent_indent == -1, но строка начинается с 0
                if ind is None or (parent_indent == -1 and ind > 0):
                    break
                if parent_indent != -1 and ind != parent_indent:
                    break
            # Для -1 ожидаем ind == 0
            if parent_indent == -1 and ind != 0:
                break

            save_pos = self.pos
            if self.peek().type == TokType.INDENT:
                self.advance()
            t = self.peek()
            if t.type == TokType.IDENT and t.value.lower() in ELSE:
                self.advance()
                # Может быть "иначе если"
                if self.peek().type == TokType.IDENT and self.peek().value.lower() in IF:
                    self.advance()
                    econd = self._parse_expr_amp()
                    self._eat_block_colon()
                    ebody = self.parse_block(parent_indent if parent_indent != -1 else 0)
                    elifs.append((econd, ebody))
                    self.eat_newlines()
                    continue
                else:
                    self._eat_block_colon()
                    else_body = self.parse_block(parent_indent if parent_indent != -1 else 0)
                    break
            elif t.type == TokType.IDENT and t.value.lower() in ELIF:
                self.advance()
                econd = self._parse_expr_amp()
                self._eat_block_colon()
                ebody = self.parse_block(parent_indent if parent_indent != -1 else 0)
                elifs.append((econd, ebody))
                self.eat_newlines()
                continue
            else:
                self.pos = save_pos
                break

        return If(cond, body, elifs, else_body, line)

    def parse_while(self, parent_indent):
        line = self.peek().line
        self.advance()
        cond = self._parse_expr_amp()
        self._eat_block_colon()
        body = self.parse_block(parent_indent)
        return While(cond, body, line)

    def parse_for(self, parent_indent):
        line = self.peek().line
        self.advance()  # for
        var = self.consume(TokType.IDENT).value
        # в / in
        if not (self.peek().type == TokType.IDENT and self.peek().value.lower() in IN):
            raise BSyntaxError("Ожидалось 'в' или 'in'", line=self.peek().line)
        self.advance()

        start = self._parse_expr_amp()
        end = None
        step = None
        exclusive = False
        iterable = None

        if self.peek().type == TokType.RANGE:
            self.advance()
            end = self._parse_expr_amp()
            # опции
            while self.peek().type == TokType.IDENT:
                w = self.peek().value.lower()
                if w in STEP:
                    self.advance()
                    step = self._parse_expr_amp()
                elif w in EXCLUSIVE:
                    self.advance()
                    exclusive = True
                else:
                    break
        elif self.peek().type == TokType.COMMA:
            # для i в 1, 10 — тоже поддержим
            self.advance()
            end = self._parse_expr_amp()
            if self.peek().type == TokType.COMMA:
                self.advance()
                step = self._parse_expr_amp()
        else:
            # Итерация по списку/строке
            iterable = start
            start = None

        self._eat_block_colon()
        body = self.parse_block(parent_indent)
        return For(var, start, end, step, exclusive, iterable, body, line)

    def parse_function(self, parent_indent):
        line = self.peek().line
        self.advance()
        name = self.consume(TokType.IDENT).value
        params = []
        # Параметры: имя [тип] — через запятую или через пробел,
        # допускается форма в скобках: функция f(a, b)
        paren = False
        if self.peek().type == TokType.LPAREN:
            self.advance()
            paren = True
        while self.peek().type == TokType.IDENT and self.peek().value.lower() not in {"конец"}:
            if self.peek().type == TokType.NEWLINE:
                break
            pname = self.advance().value
            ptype = "any"
            if self.peek().type == TokType.IDENT and self.peek().value.lower() in TYPES:
                ptype = KW.normalize_type(self.advance().value)
            params.append((pname, ptype))
            if self.peek().type == TokType.COMMA:
                self.advance()
                continue
            if paren and self.peek().type == TokType.IDENT:
                continue
            if not paren and self.peek().type == TokType.IDENT and self.peek().line == line:
                continue
            break
        if paren and self.peek().type == TokType.RPAREN:
            self.advance()
        seen_params = set()
        for pname, _ptype in params:
            if pname in seen_params:
                raise BSyntaxError(
                    f"Параметр '{pname}' объявлен дважды в функции {name}",
                    line=line,
                    hint="Убери повторяющееся имя параметра")
            seen_params.add(pname)
        self._eat_block_colon()
        body = self.parse_block(parent_indent)
        return FunctionDef(name, params, body, line)

    def parse_class(self, parent_indent):
        line = self.peek().line
        self.advance()
        name = self.consume(TokType.IDENT).value
        self._eat_block_colon()
        body = self.parse_block(parent_indent)
        return ClassDef(name, body, line)

    def parse_return(self):
        line = self.peek().line
        self.advance()
        value = None
        if not self._is_print_terminator():
            value = self._parse_expr_amp()
        return Return(value, line)

    def parse_import(self):
        line = self.peek().line
        self.advance()
        name = self.consume(TokType.IDENT).value
        return Import(name, line)

    def parse_try(self, parent_indent):
        line = self.peek().line
        self.advance()  # try
        self._eat_block_colon()
        body = self.parse_block(parent_indent)
        catch_var = None
        catch_body = None
        finally_body = None
        self.eat_newlines()
        while True:
            ind = self.current_indent()
            if ind is None:
                break
            save_pos = self.pos
            if self.peek().type == TokType.INDENT:
                self.advance()
            t = self.peek()
            if t.type == TokType.IDENT and t.value.lower() in CATCH:
                self.advance()
                if self.peek().type == TokType.IDENT:
                    catch_var = self.advance().value
                self._eat_block_colon()
                catch_body = self.parse_block(parent_indent if parent_indent != -1 else 0)
                self.eat_newlines()
                continue
            if t.type == TokType.IDENT and t.value.lower() in FINALLY:
                self.advance()
                self._eat_block_colon()
                finally_body = self.parse_block(parent_indent if parent_indent != -1 else 0)
                break
            self.pos = save_pos
            break
        return Try(body, catch_var, catch_body, finally_body, line)

    def parse_throw(self):
        line = self.peek().line
        self.advance()
        value = self._parse_expr_amp()
        return Throw(value, line)

    def parse_warn(self):
        line = self.peek().line
        self.advance()
        value = self._parse_expr_amp()
        return WarnNode(value, line)

    # ---------- выражения ----------
    def parse_expr(self):
        return self.parse_or()

    def parse_or(self):
        left = self.parse_and()
        while (self.peek().type == TokType.OP and self.peek().value == "||") or \
              (self.peek().type == TokType.IDENT and self.peek().value.lower() in OR):
            op = self.advance()
            right = self.parse_and()
            left = BinOp("or", left, right, op.line)
        return left

    def parse_and(self):
        left = self.parse_not()
        while True:
            t = self.peek()
            if t.type == TokType.AMP and t.value == "&&":
                # && внутри выражения — логическое «и», а на уровне строки
                # это разделитель команд (см. _allow_amp)
                if not self._allow_amp:
                    break
                op = self.advance()
            elif t.type == TokType.IDENT and t.value.lower() in AND:
                op = self.advance()
            else:
                break
            right = self.parse_not()
            left = BinOp("and", left, right, op.line)
        return left

    def _parse_expr_amp(self):
        """parse_expr в контексте, где && — логическое «и»."""
        old = self._allow_amp
        self._allow_amp = True
        try:
            return self.parse_expr()
        finally:
            self._allow_amp = old

    def _eat_block_colon(self):
        """Необязательное двоеточие после заголовка блока: если x:"""
        if self.peek().type == TokType.COLON:
            self.advance()

    def parse_not(self):
        if self.peek().type == TokType.IDENT and self.peek().value.lower() in NOT:
            tok = self.advance()
            operand = self.parse_not()
            return UnaryOp("not", operand, tok.line)
        return self.parse_cmp()

    def parse_cmp(self):
        left = self.parse_add()
        while True:
            t = self.peek()
            op = None
            if t.type == TokType.OP and t.value in ("==", "!=", "<", ">", "<=", ">="):
                op = t.value
                self.advance()
            elif t.type == TokType.IDENT and t.value.lower() in EQ:
                self.advance(); op = "=="
            elif t.type == TokType.IDENT and t.value.lower() in NEQ:
                self.advance(); op = "!="
            elif t.type == TokType.IDENT and t.value.lower() in GT:
                self.advance(); op = ">"
            elif t.type == TokType.IDENT and t.value.lower() in LT:
                self.advance(); op = "<"
            elif t.type == TokType.IDENT and t.value.lower() in GTE:
                self.advance(); op = ">="
            elif t.type == TokType.IDENT and t.value.lower() in LTE:
                self.advance(); op = "<="
            else:
                break
            right = self.parse_add()
            left = BinOp(op, left, right, t.line)
        return left

    def parse_add(self):
        left = self.parse_mul()
        while True:
            t = self.peek()
            op = None
            if t.type == TokType.OP and t.value in ("+", "-"):
                op = t.value
                self.advance()
            elif t.type == TokType.IDENT and t.value.lower() in ADD:
                self.advance(); op = "+"
            elif t.type == TokType.IDENT and t.value.lower() in SUB:
                self.advance(); op = "-"
            else:
                break
            right = self.parse_mul()
            left = BinOp(op, left, right, t.line)
        return left

    def parse_mul(self):
        left = self.parse_unary()
        while True:
            t = self.peek()
            op = None
            if t.type == TokType.OP and t.value in ("*", "/", "%"):
                op = t.value
                self.advance()
            elif t.type == TokType.IDENT and t.value.lower() in MUL:
                self.advance(); op = "*"
            elif t.type == TokType.IDENT and t.value.lower() in DIV:
                self.advance(); op = "/"
            elif t.type == TokType.IDENT and t.value.lower() in MOD:
                self.advance(); op = "%"
            else:
                break
            right = self.parse_unary()
            left = BinOp(op, left, right, t.line)
        return left

    def parse_unary(self):
        t = self.peek()
        if t.type == TokType.OP and t.value == "-":
            self.advance()
            operand = self.parse_unary()
            return UnaryOp("-", operand, t.line)
        if t.type == TokType.OP and t.value == "+":
            self.advance()
            return self.parse_unary()
        return self.parse_postfix()

    def parse_postfix(self):
        expr = self._maybe_call(self.parse_primary())
        while True:
            t = self.peek()
            if t.type == TokType.DOT:
                self.advance()
                attr = self.consume(TokType.IDENT).value
                expr = Attr(expr, attr, t.line)
                # Бесскобочный вызов: модуль.функция АРГУМЕНТЫ / л.метод АРГУМЕНТЫ
                expr = self._maybe_call(expr)
            elif t.type == TokType.LBRACK:
                self.advance()
                idx = self._parse_expr_amp()
                self.consume(TokType.RBRACK)
                expr = Index(expr, idx, t.line)
            elif t.type == TokType.LPAREN:
                self.advance()
                args = []
                if self.peek().type != TokType.RPAREN:
                    args.append(self._parse_expr_amp())
                    while self.peek().type == TokType.COMMA:
                        self.advance()
                        if self.peek().type == TokType.RPAREN:
                            break
                        args.append(self._parse_expr_amp())
                self.consume(TokType.RPAREN)
                expr = Call(expr, args, t.line)
            else:
                break
        return expr

    def _maybe_call(self, node):
        """Превращает выражение в Call (бесскобочный вызов).

        - Модульный атрибут (цвет.палитра, рандом.монетка) вызывается даже
          без аргументов — модульные объекты это всегда функции.
        - Обычный атрибут (л.добавить, с.разбить) и имя (удвоить 21,
          новый Собака "Шарик") вызываются только если сразу идут аргументы;
          иначе это значение (л.длина, с.верх).
        - Перед '=', '.', '(' и '[' не трогаем — это присваивание,
          цепочка атрибутов, обычный вызов или индекс.
        """
        if not isinstance(node, (Attr, Name)):
            return node
        if self.peek().type in (TokType.ASSIGN, TokType.DOT, TokType.LPAREN):
            return node
        # '[' — либо индекс (л[0]), либо список-аргумент бесскобочного
        # вызова (рандом.выбор [1, 2], 2). Список опознаём по запятой
        # верхнего уровня внутри скобок, а для модульных атрибутов
        # (это всегда функции) — всегда считаем аргументом.
        bracket_arg = False
        if self.peek().type == TokType.LBRACK:
            if isinstance(node, Attr) and isinstance(node.obj, Name) \
                    and self._is_module_name(node.obj.name):
                bracket_arg = True
            elif self._bracket_has_top_comma(self.pos):
                bracket_arg = True
            else:
                return node

        has_args = bracket_arg or self._starts_expr(self.peek())

        if isinstance(node, Name):
            # Простое имя: вызываем только при явных аргументах
            # (удвоить 21, новый Собака "Шарик"). Без аргументов это
            # значение — не оборачиваем, чтобы не ломать переменные,
            # совпадающие с именами модулей (пусть текст = "х").
            if not has_args:
                return node
        else:
            is_module = isinstance(node.obj, Name) and self._is_module_name(node.obj.name)
            if not is_module and not has_args:
                return node
            if not has_args:
                # Модульный атрибут без аргументов — это вызов
                # (цвет.палитра, рандом.монетка)
                return Call(node, [], node.line)

        args = [self.parse_expr()]
        while self.peek().type == TokType.COMMA:
            self.advance()
            args.append(self.parse_expr())
        return Call(node, args, node.line)

    def _bracket_has_top_comma(self, pos):
        """Есть ли запятая на верхнем уровне скобок, начиная с pos?

        Отличает список [1, 2] от индекса [0]: в индексе запятой
        верхнего уровня быть не может.
        """
        depth = 0
        i = pos
        while i < len(self.tokens):
            tt = self.tokens[i].type
            if tt in (TokType.LPAREN, TokType.LBRACK, TokType.LBRACE):
                depth += 1
            elif tt in (TokType.RPAREN, TokType.RBRACK, TokType.RBRACE):
                depth -= 1
                if depth <= 0:
                    return False
            elif tt == TokType.COMMA and depth == 1:
                return True
            elif tt == TokType.EOF:
                return False
            i += 1
        return False

    def parse_primary(self):
        t = self.peek()

        if t.type == TokType.NUMBER:
            self.advance()
            return Num(t.value, t.line)

        if t.type == TokType.STRING:
            self.advance()
            has_interp = "{" in t.value and "}" in t.value
            return Str(t.value, t.line, has_interp)

        if t.type == TokType.LPAREN:
            self.advance()
            expr = self._parse_expr_amp()
            self.consume(TokType.RPAREN)
            return expr

        if t.type == TokType.LBRACK:
            self.advance()
            items = []
            if self.peek().type != TokType.RBRACK:
                items.append(self._parse_expr_amp())
                while self.peek().type == TokType.COMMA:
                    self.advance()
                    if self.peek().type == TokType.RBRACK:
                        break
                    items.append(self._parse_expr_amp())
            self.consume(TokType.RBRACK)
            return ListLit(items, t.line)

        if t.type == TokType.LBRACE:
            self.advance()
            pairs = []
            if self.peek().type != TokType.RBRACE:
                while True:
                    k = self._parse_expr_amp()
                    self.consume(TokType.COLON)
                    v = self._parse_expr_amp()
                    pairs.append((k, v))
                    if self.peek().type == TokType.COMMA:
                        self.advance()
                        if self.peek().type == TokType.RBRACE:
                            break
                    else:
                        break
            self.consume(TokType.RBRACE)
            return DictLit(pairs, t.line)

        if t.type == TokType.IDENT:
            w = t.value.lower()
            if w in TRUE:
                self.advance()
                return Bool(True, t.line)
            if w in FALSE:
                self.advance()
                return Bool(False, t.line)
            if w in NULL:
                self.advance()
                return Null(t.line)
            if w in NEW:
                # создание объекта: новый Собака "Шарик" / новый Собака(...)
                self.advance()
                node = self.parse_postfix()
                if not isinstance(node, Call):
                    node = Call(node, [], t.line)
                return node
            if w in INPUT:
                self.advance()
                prompt = None
                strict = False
                default = None
                # Модификаторы и prompt в любом порядке:
                # ввод "Текст: " строго | ввод строго "Текст: " | ввод или 0
                for _ in range(3):
                    t2 = self.peek()
                    if t2.type == TokType.IDENT and t2.value.lower() in STRICT and not strict:
                        self.advance()
                        strict = True
                        continue
                    if t2.type == TokType.IDENT and t2.value.lower() in OR and default is None:
                        self.advance()
                        default = self.parse_expr_no_mod()
                        continue
                    if prompt is None and (t2.type == TokType.STRING or
                            (t2.type == TokType.IDENT and
                             t2.value.lower() not in (STRICT | OR | AND))):
                        prompt = self.parse_expr_no_mod()
                        continue
                    break
                return InputExpr(prompt, strict, default, t.line)
            self.advance()
            return Name(t.value, t.line)

        raise BSyntaxError(f"Неожиданный токен: {t.value!r}", line=t.line)

    def parse_expr_no_mod(self):
        """Для контекстов где нельзя парсить модификаторы."""
        return self.parse_add()
