"""Turn JSON into values of the types that a program declares."""
import json

from mini_runtime.frontend.methods import default_function
from mini_runtime.runtime import json_text
from mini_runtime.semantics.type_algebra import JsonValue, Record, Variant, short_type, split_type, substitute

KINDS = {type(None): "null", bool: "bool", int: "int", float: "float", str: "string", list: "lista", dict: "objeto"}


class Mismatch(Exception):
    """A value of another type, with the names and positions that lead to it, from the inside out."""

    def __init__(self, problem):
        super().__init__(problem)
        self.places = []

    def __str__(self):
        path = "".join(reversed(self.places)).removeprefix(".")
        return f"{path}: {self.args[0]}" if path else self.args[0]


class JsonReader:
    def __init__(self, structures, default):
        self.structures = structures
        self.default = default  # It runs the function that gives the default of a field, given its name.

    def result(self, source, kind):
        """Return the Result of from_json for a text or a json value."""
        if type(kind) is not str or type(source) is not str and not isinstance(source, JsonValue):
            raise ValueError("from_json exige string ou json")
        if type(source) is str:
            try:
                source = json_text.parse(source)
            except ValueError as error:
                return Variant("Err", str(error))
        try:
            return Variant("Ok", self.read(source.value, kind))
        except Mismatch as error:
            return Variant("Err", str(error))

    def read(self, value, kind):
        """Return a value with a type. Each level of the JSON uses a single call, since Python limits how many can be open."""
        options, (base, args) = 0, split_type(kind)
        while base == "Option":
            if value is None:
                return Variant("Nothing", None)
            options, kind = options + 1, args[0]
            base, args = split_type(kind)
        place = None
        try:
            if kind == "json":
                result = JsonValue(value)
            elif base == "list" and type(value) is list:
                result = []
                for place, item in enumerate(value):
                    result.append(self.read(item, args[0]))
            elif base == "dict" and type(value) is dict:
                result = {}
                for place, item in value.items():
                    result[place] = self.read(item, args[1])
            elif base in self.structures and type(value) is dict:
                # Other names in the object are ignored.
                type_name, _, fields, *type_params = self.structures[base]
                bindings, held = dict(zip(type_params[0], args)) if type_params else None, {}
                for field, annotation in fields:
                    annotation = substitute(annotation, bindings) if bindings else annotation
                    if field in value:
                        place = field
                        held[field] = self.read(value[field], annotation)
                        place = None
                    else:
                        held[field] = self.missing(default_function(base, field), field, annotation)
                result = Record(type_name, held, dict(fields), None, bindings)
            else:
                result = scalar(value, kind)
        except Mismatch as error:
            if place is not None:
                error.places.append(f".{place}" if base in self.structures else f"[{json.dumps(place, ensure_ascii=False)}]")
            raise
        for _ in range(options):
            result = Variant("Some", result)
        return result

    def missing(self, function, field, kind):
        default = self.default(function)
        if default is not None:
            return default
        if split_type(kind)[0] == "Option":
            return Variant("Nothing", None)
        raise Mismatch(f"falta o campo {field}")


def scalar(value, kind):
    """Return a value of a basic type. Lists and structures only get here when the JSON has something else."""
    found = json_text.read(f"json_as_{kind}", value) if kind in ("int", "float", "bool", "string") else None
    if found is None:
        if type(value) is int and kind in ("int", "float"):
            raise Mismatch("inteiro fora de 64 bits" if kind == "int" else "número fora do intervalo de float")
        raise Mismatch(f"esperado {short_type(kind)}, recebido {KINDS[type(value)]}")
    return found
