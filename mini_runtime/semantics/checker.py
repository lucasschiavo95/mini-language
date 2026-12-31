"""Static type checker."""
import re

from mini_runtime.frontend.ast_nodes import (
    Binary, Call, CallValue, CollectionLoop, DictLiteral, FunctionName, If, Lambda, ListLiteral, Match, Member, NodeVisitor,
)
from mini_runtime.frontend.diagnostics import SourceError, suggestion
from mini_runtime.frontend.hints import TYPES, advice
from mini_runtime.semantics.checker_calls import CallChecks
from mini_runtime.semantics.checker_declarations import DeclarationChecks
from mini_runtime.semantics.checker_expressions import ExpressionChecks
from mini_runtime.semantics.checker_functions import FunctionChecks
from mini_runtime.semantics.checker_scope import Scope
from mini_runtime.semantics.checker_statements import StatementChecks
from mini_runtime.semantics.checker_types import KEY_PROBLEMS, DeclaredTypes
from mini_runtime.semantics.decimals import VARIANT_TYPES, fit, make_float
from mini_runtime.semantics.typesystem import KEY_TYPES, TYPE_ARITIES, compatible, split_type, merge_types, freezable, unwrapping


class Checker(NodeVisitor, ExpressionChecks, CallChecks, FunctionChecks, StatementChecks, DeclarationChecks, DeclaredTypes):
    def __init__(self):
        self.functions = {}
        self.structs = {}
        self.enums = {}
        self.type_params = {}  # Those of each generic structure and enum.
        self.valid_types = set()  # The types whose dictionaries were already checked.
        self.defaults = {}  # Parameters and fields of each function and structure that calls may leave out.
        self.global_scope = Scope()
        self.branches = None  # What the blocks of the if or match used as a value have in common.
        self.collected = ()  # The types that a list or dictionary built by a for has or is expected to have.
        self.modules = {}  # What comes before the names of each module, by its file.
        self.type_vars = set()
        self.loop_depth = 0
        self.return_type = None
        self.in_test = False  # Whether the statements belong to a test block, outside its anonymous functions.
        self.collect_errors = False
        self.errors = []

    def used(self, kind, names, token):
        """Learn that a token names a field or variant of a type. The editor overrides this."""

    def written(self, node, text):
        """Return a text with the names of a module as its own file writes them, without the name of the module."""
        prefix = self.modules.get(node.token.source)
        return re.sub(rf"(?<![\w.]){re.escape(prefix)}", "", text) if prefix else text

    def suggestion(self, node, name, candidates):
        name = self.written(node, name)
        # A module does not see the names of the program that imports it, which may have what it lacks.
        return suggestion(name, {self.written(node, item) for item in candidates} - {name})

    def error(self, node, message):
        raise SourceError(self.written(node, message), node.token)

    def require(self, node, actual, expected):
        if not compatible(actual, expected):
            hint = ""
            if (actual, expected) in (("int", "float"), ("float", "int")):
                hint = "; use as_float(...)" if expected == "float" else "; use to_int e trate o Result"
            elif actual == "string" and expected in ("int", "float"):
                hint = f"; use parse_{expected} e trate o Result"
            elif expected == "string" and actual in ("int", "float", "bool"):
                hint = '; use $"{valor}" para formar o texto'
            elif split_type(expected)[0] not in ("Option", "Result") and compatible((split_type(actual)[1] or [actual])[0], expected):
                hint = unwrapping(actual)
            self.error(node, f"esperado {expected}, recebido {actual}{hint}")

    def validate_type(self, node, name, variables=()):
        if name is None:
            return
        base, args = split_type(name)
        if base == "fn":
            for arg in filter(None, args):
                self.validate_type(node, arg, variables)
        elif base in TYPE_ARITIES:
            if len(args) != TYPE_ARITIES[base]:
                self.error(node, f"quantidade incorreta de tipos em {name}")
            if base in KEY_PROBLEMS and args[0] not in {*KEY_TYPES, *variables}:
                self.error(node, KEY_PROBLEMS[base])
            if base == "Frozen" and (split_type(args[0])[0] not in ("list", "dict") or not freezable(args[0])):
                self.error(node, "Frozen exige lista ou dicionário de valores primitivos")
            for arg in args:
                self.validate_type(node, arg, variables)
        elif self.declared_type(name):
            params = self.type_params.get(base, ())
            if len(args) != len(params):
                hint = f"exige {len(params)} tipo{'s' * (len(params) != 1)}, como em {base}[{', '.join(['int'] * len(params))}]"
                self.error(node, f"{base} {hint if params else 'não recebe tipos'}")
            for arg in args:
                self.validate_type(node, arg, variables)
            self.refuse_keys(node, name)
        elif args or base not in {"int", "float", "bool", "string", "json", *variables}:
            candidates = {"int", "float", "bool", "string", "json", *TYPE_ARITIES, *self.structs, *self.enums, *variables}
            self.error(node, f"tipo desconhecido: {name}" + (advice(TYPES, base) or self.suggestion(node, name, candidates)))

    def common(self, node, types, label):
        result = "?"
        for actual in types:
            merged = merge_types(result, actual)
            if merged is None:
                self.error(node, f"{label} exige tipos iguais: {result} e {actual}")
            result = merged
        return result

    def contextual(self, node, scope, expected):
        """Check functions and collection literals against an explicit annotation."""
        if isinstance(node, (FunctionName, Lambda)):
            return self.function_literal(node, scope, expected)
        if isinstance(node, (If, Match)):
            return self.branches_type(node, scope, expected)
        base, args = split_type(expected) if expected else ("", ())
        if expected == "float":
            make_float(node)
        if base != "fn" and len(args) != self.arity(base):
            # The declaration already reported this annotation.
            return self.expression(node, scope)
        if isinstance(node, Call) and node.name in VARIANT_TYPES and base in ("Option", "Result") and len(node.args) == 1:
            if isinstance(node.args[0], (FunctionName, Lambda)):
                self.function_literal(node.args[0], scope, args[VARIANT_TYPES[node.name]])
            fit(node, expected)
        if isinstance(node, ListLiteral) and base == "list":
            for item in node.items:
                self.require(item, self.contextual(item, scope, args[0]), args[0])
            return self.completed(node, expected, expected)
        if isinstance(node, CollectionLoop) and base == node.base:
            return self.completed(node, self.type_of_CollectionLoop(node, scope, args), expected)
        if isinstance(node, Binary) and node.op == "+" and base == "list":
            left, right = (self.contextual(side, scope, expected) for side in (node.left, node.right))
            return expected if compatible(left, expected) and compatible(right, expected) else self.expression(node, scope)
        if isinstance(node, DictLiteral) and base == "dict":
            for key, value in node.items:
                self.require(key, self.expression(key, scope), args[0])
                self.require(value, self.contextual(value, scope, args[1]), args[1])
            return self.completed(node, expected, expected)
        if isinstance(node, Call) and base in self.type_params and not hasattr(node, "full_type"):
            return self.completed(node, self.type_of_Call(node, scope, expected), expected)
        return self.completed(node, self.expression(node, scope), expected)

    def completed(self, node, actual, expected):
        """Return the type of an expression with what its context tells and keep it in the nodes that lack a part of it."""
        merged = merge_types(actual, expected) if expected and "?" not in expected else None
        if merged is None:
            return actual
        if isinstance(node, (Call, CallValue, Member, ListLiteral, DictLiteral, CollectionLoop)):
            node.full_type = merged
        return merged


def check(nodes):
    Checker().check(nodes)


def diagnose(nodes):
    """Collect independent statement errors where recovery is possible."""
    checker = Checker()
    checker.collect_errors = True
    try:
        checker.check(nodes)
    except SourceError as error:
        checker.errors.append(error)
    return checker.errors
