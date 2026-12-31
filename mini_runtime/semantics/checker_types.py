"""Structures and enums as types, whose type parameters stand for the arguments between brackets."""
from mini_runtime.runtime.keys import ALLOWED_KEYS
from mini_runtime.semantics.typesystem import TYPE_ARITIES, generic, is_tuple, split_type, substitute, type_variables

KEY_PROBLEMS = {"dict": f"chaves de dicionário devem ser {ALLOWED_KEYS}",
                "set": f"os valores de um conjunto devem ser {ALLOWED_KEYS}"}


def key_problem(base, kind):
    """Say which type cannot be a key."""
    return f"{KEY_PROBLEMS[base]}, e não {kind}"


def replaced(fields, arguments):
    return {name: substitute(kind, arguments) for name, kind in fields.items()} if arguments else fields


class DeclaredTypes:
    def declared_type(self, kind):
        """Return the name of the structure or enum of a type, without its arguments, or None for other types."""
        name = split_type(kind)[0]
        return name if name in self.structs or name in self.enums else None

    def type_arguments(self, kind):
        """Return what each type parameter of a structure or enum stands for."""
        name, args = split_type(kind)
        return dict(zip(self.type_params.get(name, ()), args))

    def with_arguments(self, name, bindings):
        """Return the type of a structure or enum with the known type arguments."""
        params = self.type_params.get(name)
        return generic(name, *(bindings.get(param, "?") for param in params)) if params else name

    def arity(self, base):
        """Return how many type arguments a type takes."""
        return TYPE_ARITIES.get(base) or len(self.type_params.get(base, ()))

    def fields_of(self, kind):
        """Return the fields of a structure with the types that its arguments give, or None for other types."""
        fields = self.structs.get(split_type(kind)[0])
        return fields and replaced(fields, self.type_arguments(kind))

    def variants_of(self, kind):
        """Return the variants of an enum with the types that its arguments give, or None for other types."""
        variants, arguments = self.enums.get(split_type(kind)[0]), self.type_arguments(kind)
        return variants and {name: replaced(fields, arguments) for name, fields in variants.items()}

    def held_types(self, kind):
        """Return the types of what a value of a type can hold."""
        if not self.declared_type(kind):
            return split_type(kind)[1]
        variants = self.variants_of(kind)
        return [held for fields in (variants.values() if variants else [self.fields_of(kind)]) for held in fields.values()]

    def never_key(self, kind):
        """Tell whether a type that may have type parameters can never be a key."""
        args = split_type(kind)[1]
        if is_tuple(kind):
            return any(map(self.never_key, args))
        return kind in ("float", "json") or bool(args) or self.declared_type(kind) is not None

    def refuse_keys(self, node, kind):
        """Report a dictionary or set that got from a type argument keys or values of a type that they cannot have."""
        pending = [kind]
        while pending:
            current = pending.pop()
            if current in self.valid_types:
                continue
            self.valid_types.add(current)
            base, args = split_type(current)
            if base in ("dict", "set") and args and self.never_key(args[0]):
                self.valid_types.clear()
                self.type_error(node, kind, f"{kind} teria {current}, mas {KEY_PROBLEMS[base]}")
            pending.extend(self.held_types(current))

    def refuse_growth(self, nodes):
        """Refuse generic types that hold themselves with ever larger arguments, which would have no end."""
        links, growing = {}, []
        for node in nodes:
            pending = [kind for _, kind in self.declared_fields(node)]
            while pending:
                base, args = split_type(pending.pop())
                pending.extend(args)
                for param, arg in zip(self.type_params.get(base, ()), args):
                    for name in type_variables(arg, node.type_params):
                        links.setdefault((node.name, name), set()).add((base, param))
                        if arg != name:
                            growing.append((node, (node.name, name), (base, param)))
        for node, start, end in growing:
            reached, pending = {end}, [end]
            while pending:
                found = links.get(pending.pop(), set()) - reached
                reached |= found
                pending.extend(found)
            if start in reached:
                self.error(node, f"{node.name} contém a si mesmo com tipos cada vez maiores")
