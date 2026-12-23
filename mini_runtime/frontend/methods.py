"""Methods, which are functions named Type.method whose first parameter receives the value before the dot."""
from mini_runtime.frontend.ast_nodes import CallValue, Function, Member
from mini_runtime.frontend.defaults import children


def short_name(method):
    return method.name.rpartition(".")[2]


def owner(method):
    """Return the name of the structure or enum that has a method."""
    return method.name.rpartition(".")[0]


def method_names(nodes):
    """Return the names of the methods of a program, without those of their types."""
    return {short_name(node) for node in nodes if isinstance(node, Function) and node.method}


def chosen_at_run_time(node, names):
    """Tell whether only the value of a call can tell if it names a method, as happens without the checker."""
    return (isinstance(node, CallValue) and node.function is None and isinstance(node.callee, Member)
            and node.callee.name in names)


def default_function(method, name):
    """Return the name of the function that gives the default of a parameter to calls chosen at run time."""
    return f"{method}({name})"


def needs_defaults(nodes):
    """Tell whether a call chosen at run time can leave out arguments."""
    names = {short_name(node) for node in nodes if isinstance(node, Function) and node.method and node.defaults}
    pending = list(nodes) if names else []
    while pending:
        node = pending.pop()
        if chosen_at_run_time(node, names):
            return True
        pending.extend(children(node))
    return False
