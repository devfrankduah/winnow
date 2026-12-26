"""Reads MCP tool definitions out of a server's source code without running it.

definition_changes.py uses this to compare a server's tools between two tagged
releases. docs/definition-changes.md says what it can and can't read.

    read_tools({path: source}) -> {"tools": {name: [definition]}, "unread": [place]}

A definition is {"description": text, "schema": text, "other": text, "code":
[text]}. The first three are source code with the comments, layout, quote style
and key order taken out, and with names replaced by the constants they stand
for, so moving a tool to another file or reformatting it changes nothing. code
is what has to run to finish the definition, such as a helper that builds a
schema, and what a client may never be sent, such as a field that MCP doesn't
have: when only that differs, the tool may or may not have changed. unread
lists the places that register a tool whose name isn't in the source, each with
a hash of what the tool is made from there, such as the table a loop goes over.

It reads Python with the standard library. TypeScript and JavaScript need three
packages that only parse:

    pip install tree-sitter==0.27.0 tree-sitter-typescript==0.23.2 tree-sitter-javascript==0.25.0
"""

from __future__ import annotations

import ast
import functools
import hashlib
import inspect
import json
import posixpath
import re
import warnings

SOURCE = re.compile(r"\.(?:py|[cm]?[jt]s|[jt]sx)$")
# folders and files that hold no tool a user of the server gets
_SKIPPED = re.compile(
    r"(?:^|/)(?:tests?|__tests__|__mocks__|mocks?|spec|e2e|fixtures?|examples?|samples?|demos?|docs?|website"
    r"|benchmarks?|evals?|evaluations?|scripts|node_modules|vendor|third_party|dist|build|out|coverage"
    r"|templates?|\.[^/]+)/"
    r"|(?:^|/)(?:test_[^/]*|conftest|[^/]*_test)\.py$|\.(?:test|spec|stories|config|min|bundle|d)\.[cm]?[jt]sx?$")
_MAX_NESTING = 12           # of constants inside constants
_MAX_LENGTH = 200_000       # characters in one part of one definition

_SCHEMA_KEYS = ("inputSchema", "input_schema", "parameters", "paramsSchema", "schema", "params", "input", "inputs",
                "args", "argsSchema", "inputShape", "zodSchema")
# what MCP and FastMCP send besides those and the name and description
_SENT_KEYS = {"title", "annotations", "outputSchema", "output_schema", "icons", "execution", "_meta", "meta", "tags",
              "returns"}
# a server's library makes the same schema from z.object({...}) as from {...}
_WRAPPED_FIELDS = re.compile(r"call_expression\(z\.object, arguments\((\{.*\})\)\)", re.DOTALL)
_CODE_KEYS = re.compile(r"^(?:handler|handle|execute|exec|run|callback|cb|call|fn|func|function|invoke|action|"
                        r"implementation|impl|annotate|render|onCall|process)$", re.IGNORECASE)


def wanted(path):
    """Whether the file at path can hold one of the server's tools."""
    return bool(SOURCE.search(path)) and not _SKIPPED.search(path)


def read_tools(files):
    tools, unread = {}, []
    python = {p: t for p, t in files.items() if p.endswith(".py")}
    script = {p: t for p, t in files.items() if not p.endswith(".py")}
    for found, missed in (_Python(python).read(), _Script(script).read()):
        for name, definition in found:
            known = tools.setdefault(name, [])
            if definition not in known:
                known.append(definition)
        unread += missed
    for known in tools.values():
        known.sort(key=lambda d: json.dumps(d, sort_keys=True))
    return {"tools": tools, "unread": sorted(unread)}


class _Unreadable(Exception):
    pass


# ---------------------------------------------------------------- Python


class _Python:
    def __init__(self, files):
        self.trees = {}
        self.unparsed = []
        for path, text in sorted(files.items()):
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    self.trees[path] = ast.parse(text)
            except (SyntaxError, ValueError, RecursionError):
                if re.search(r"\.tool\b|\bTool\(", text):
                    self.unparsed.append(path)
        self.names = {path: self._top_level(tree) for path, tree in self.trees.items()}

    @staticmethod
    def _top_level(tree):
        """{name: what it's bound to}: a value, a class, a function or an import."""
        names = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                names.setdefault(node.targets[0].id, node.value)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value:
                names.setdefault(node.target.id, node.value)
            elif isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                names.setdefault(node.name, node)
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    names.setdefault(alias.asname or alias.name, (node.level, node.module or "", alias.name))
        return names

    def _find(self, name, path, seen=()):
        """(node, its file) for a name used in path, following imports inside the repository."""
        bound = self.names[path].get(name)
        if not isinstance(bound, tuple):
            return bound, path
        level, module, original = bound
        if (path, name) in seen:
            return None, path
        parts = module.replace(".", "/")
        if level:
            base = path
            for _ in range(level):
                base = posixpath.dirname(base)
            choices = [posixpath.join(base, parts) if parts else base]
        else:
            choices = [p[:-3] for p in self.trees if (p[:-3] + "/").endswith("/" + parts + "/") or p[:-3] == parts]
            choices += [posixpath.dirname(p) for p in self.trees
                        if p.endswith("/__init__.py") and ("/" + posixpath.dirname(p)).endswith("/" + parts)]
        for choice in choices:
            for target in (choice + ".py", posixpath.join(choice, "__init__.py")):
                if target in self.trees and original in self.names[target]:
                    return self._find(original, target, (*seen, (path, name)))
        return None, path

    def read(self):
        tools, unread = [], [f"{path}: can't be parsed" for path in self.unparsed]
        for path, tree in self.trees.items():
            if not self._mentions_mcp(path, tree):
                continue
            loops = {id(call): loop for loop in ast.walk(tree) if isinstance(loop, ast.For)
                     for call in ast.walk(loop) if isinstance(call, ast.Call)}
            for node in ast.walk(tree):
                for how in self._registrations(node):
                    if isinstance(node, ast.Expr):
                        node = node.value
                    try:
                        found = how(path)
                        tools.append(found)
                    except _Unreadable as e:
                        try:
                            each = self._from_loop(node, loops.get(id(node)), path)
                        except _Unreadable:
                            each = []
                        tools += each
                        if not each:
                            made_from = self._made_from(node, loops.get(id(node)), path)
                            unread.append(f"{path}:{getattr(node, 'lineno', 0)}: {e} ({made_from})")
        return tools, unread

    @staticmethod
    def _mentions_mcp(path, tree):
        if "mcp" in path.lower():
            return True
        return any("mcp" in (getattr(n, "module", None) or "").lower() or any("mcp" in a.name.lower() for a in n.names)
                   for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))) or any(
                       "mcp" in n.id.lower() for n in ast.walk(tree) if isinstance(n, ast.Name))

    def _registrations(self, node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                call = decorator if isinstance(decorator, ast.Call) else None
                target = call.func if call else decorator
                if isinstance(target, ast.Attribute) and target.attr == "tool":
                    yield lambda path, n=node, c=call: self._from_function(n, c, path)
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value           # server.tool(function), which isn't a decorator
            if isinstance(call.func, ast.Attribute) and call.func.attr == "tool" and call.args and isinstance(
                    call.args[0], (ast.Name, ast.Attribute)):
                yield lambda path, n=call: self._from_added(n, path)
        elif isinstance(node, ast.Call):
            called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            keywords = {k.arg for k in node.keywords}
            if called.endswith("Tool") and "parameters" in keywords or keywords & {"inputSchema", "input_schema"} and (
                    called.endswith("Tool") or {"name", "description"} <= keywords):
                yield lambda path, n=node: self._from_fields(self._call_fields(n), path)
            elif called == "add_tool" and node.args:
                if not isinstance(node.args[0], ast.Call):
                    yield lambda path, n=node: self._from_added(n, path)
            elif (isinstance(node.func, ast.Call) and isinstance(node.func.func, ast.Attribute)
                  and node.func.func.attr == "tool" and node.args):
                yield lambda path, n=node: self._from_added(n, path, n.func)
        elif isinstance(node, ast.Dict):
            fields = self._dict_fields(node)
            if "name" in fields and fields.keys() & {"inputSchema", "input_schema"}:
                yield lambda path, f=fields: self._from_fields(f, path)

    @staticmethod
    def _call_fields(call):
        return {k.arg or "**": k.value for k in call.keywords}

    @staticmethod
    def _dict_fields(node):
        return {k.value if isinstance(k, ast.Constant) else "**": v for k, v in zip(node.keys, node.values)}

    def _from_added(self, call, path, options=None):
        function, where = self._function(call.args[0], path)
        if function is not None:
            return self._from_function(function, options or call, where, skip=0 if options else 1)
        raise _Unreadable("adds a function that isn't named here")

    def _from_loop(self, call, loop, path):
        """The tools that `for f in FUNCTIONS: server.tool()(f)` adds."""
        if loop is None or not isinstance(call, ast.Call) or not isinstance(loop.target, ast.Name):
            return []
        if not call.args or not isinstance(call.args[0], ast.Name) or call.args[0].id != loop.target.id:
            return []
        listed, where = self._find(loop.iter.id, path) if isinstance(loop.iter, ast.Name) else (loop.iter, path)
        tools = []
        for item in listed.elts if isinstance(listed, (ast.List, ast.Tuple, ast.Set)) else []:
            function, file = self._function(item, where)
            if function is None:
                return []
            options = call.func if isinstance(call.func, ast.Call) else None
            tools.append(self._from_function(function, options, file))
        return tools

    def _made_from(self, node, loop, path):
        code = set()
        return _hash([self._text(part, path, code) for part in (node, loop and loop.iter) if isinstance(part, ast.expr)], code)

    def _function(self, node, path):
        """(the function a name or module.name stands for, its file), or (None, path)."""
        found, where = None, path
        if isinstance(node, ast.Name):
            found, where = self._find(node.id, path)
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            module = self.names[path].get(node.value.id)
            if isinstance(module, tuple):
                ends = (module[1].replace(".", "/") + "/" + module[2]).strip("/")
                files = [p for p in self.trees if ("/" + p[:-3]).endswith("/" + ends)
                         or ("/" + p).endswith("/" + ends + "/__init__.py")]
                if files:
                    found, where = self._find(node.attr, files[0])
        return (found, where) if isinstance(found, (ast.FunctionDef, ast.AsyncFunctionDef)) else (None, path)

    def _from_function(self, function, call, path, skip=0):
        options = self._call_fields(call) if call else {}
        first = call.args[skip] if call and len(call.args) > skip else None
        name = options.pop("name", None) or first
        code = set()
        text = function.name
        if name is not None and not (isinstance(name, ast.Constant) and name.value is None):
            text = self._string(name, path)
            if text is None:
                raise _Unreadable("the name isn't in the source")
        description = options.pop("description", None)
        if description is not None:
            shown = self._text(description, path, code)
        else:
            shown = json.dumps(inspect.cleandoc(ast.get_docstring(function, clean=False) or ""))
        a = function.args
        given = [*a.posonlyargs, *a.args, *a.kwonlyargs]
        defaults = [None] * (len(a.posonlyargs) + len(a.args) - len(a.defaults)) + list(a.defaults) + list(a.kw_defaults)
        parts = []
        # a decorator that signs the user in, say, fills in a parameter and hides it
        wrapped = any(getattr(d.func if isinstance(d, ast.Call) else d, "attr", "") != "tool" for d in function.decorator_list)
        for argument, default in zip(given, defaults):
            kind = ast.unparse(argument.annotation) if argument.annotation else ""
            if argument.arg in ("self", "cls") or re.search(r"\bContext\b", kind):
                continue
            part = argument.arg
            if wrapped and not argument.annotation:
                code.add(part)
                continue
            if argument.annotation:
                part += ": " + self._text(argument.annotation, path, code)
            if default is not None:
                part += " = " + self._text(default, path, code)
            parts.append(part)
        if function.returns is not None:
            options["returns"] = function.returns
        other = {k: self._text(v, path, code) for k, v in sorted(options.items())}
        if "**" in options:
            code.add("**")
        return text, _definition(shown, ", ".join(parts), other, code)

    def _from_fields(self, fields, path):
        fields = dict(fields)
        name = self._string(fields.pop("name", None), path)
        if name is None:
            raise _Unreadable("the name isn't in the source")
        code = {"**"} if "**" in fields else set()
        texts = {k: self._text(v, path, code) for k, v in sorted(fields.items()) if not _CODE_KEYS.match(k)}
        schema = next((texts.pop(k) for k in _SCHEMA_KEYS if k in texts), "")
        return name, _definition(texts.pop("description", ""), schema, texts, code)

    def _string(self, node, path, depth=0):
        """The text a node always has, or None."""
        if node is None or depth > _MAX_NESTING:
            return None
        if isinstance(node, ast.Constant):
            return node.value if isinstance(node.value, str) else None
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = self._string(node.left, path, depth + 1), self._string(node.right, path, depth + 1)
            return None if left is None or right is None else left + right
        if isinstance(node, ast.JoinedStr):
            parts = [self._string(v.value if isinstance(v, ast.FormattedValue) else v, path, depth + 1)
                     for v in node.values]
            return None if None in parts else "".join(parts)
        if isinstance(node, ast.Name):
            found, where = self._find(node.id, path)
            return self._string(found, where, depth + 1) if isinstance(found, ast.expr) else None
        if isinstance(node, ast.Attribute):
            if node.attr == "value" and isinstance(node.value, ast.Attribute):
                node = node.value       # an enum member's value
            if isinstance(node.value, ast.Name):
                found, where = self._find(node.value.id, path)
                if isinstance(found, ast.ClassDef):
                    for item in found.body:
                        if isinstance(item, ast.Assign) and any(getattr(t, "id", "") == node.attr for t in item.targets):
                            return self._string(item.value, where, depth + 1)
        return None

    def _text(self, node, path, code, inside=()):
        """node's source with its layout taken out and its names filled in."""
        whole = self._string(node, path)
        if whole is not None:
            return json.dumps(whole)
        if len(inside) > _MAX_NESTING:
            code.add("...")
            return "..."
        if isinstance(node, ast.Name):
            if (path, node.id) in inside:
                return node.id
            found, where = self._find(node.id, path)
            if found is None:
                # an import from another package, or a name such as int
                return node.id
            if isinstance(found, ast.expr):
                return self._text(found, where, code, (*inside, (path, node.id)))
            if isinstance(found, ast.ClassDef):
                return f"{node.id}<{self._class(found, where, code, (*inside, (path, node.id)))}>"
            code.add(ast.unparse(found))        # a function's result
            return node.id
        if isinstance(node, ast.Dict):
            pairs = [("**" if k is None else self._text(k, path, code, inside),
                      self._text(v, path, code, inside)) for k, v in zip(node.keys, node.values)]
            return "{" + ", ".join(sorted(f"{k}: {v}" for k, v in pairs)) + "}"
        if isinstance(node, ast.Constant):
            return repr(node.value)
        if isinstance(node, ast.JoinedStr):
            return "f(" + ", ".join(self._text(v.value if isinstance(v, ast.FormattedValue) else v, path, code, inside)
                                    for v in node.values) + ")"
        if isinstance(node, ast.Lambda):
            return "lambda"
        if isinstance(node, ast.Attribute):
            base = self._text(node.value, path, code, inside) if not isinstance(node.value, ast.Name) else node.value.id
            return f"{base}.{node.attr}"
        parts = []
        for field, value in ast.iter_fields(node):
            if isinstance(value, ast.expr_context):
                continue
            for item in value if isinstance(value, list) else [value]:
                if isinstance(item, ast.expr):
                    parts.append(self._text(item, path, code, inside))
                elif isinstance(item, ast.keyword):
                    parts.append(f"{item.arg}={self._text(item.value, path, code, inside)}")
                elif isinstance(item, ast.AST):
                    parts.append(type(item).__name__)
                elif item is not None:
                    parts.append(str(item))
        return f"{type(node).__name__}({', '.join(parts)})"

    def _class(self, node, path, code, inside):
        """The fields, docstring and bases of a model or an enum."""
        parts = [json.dumps(inspect.cleandoc(ast.get_docstring(node, clean=False) or ""))]
        for base in node.bases:
            parts.append(self._text(base, path, code, inside))
        for item in node.body:
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                value = "" if item.value is None else " = " + self._text(item.value, path, code, inside)
                parts.append(f"{item.target.id}: {self._text(item.annotation, path, code, inside)}{value}")
            elif isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name):
                parts.append(f"{item.targets[0].id} = {self._text(item.value, path, code, inside)}")
        return "; ".join(parts)


# ---------------------------------------------------------------- TypeScript and JavaScript


_FUNCTIONS = ("arrow_function", "function_expression", "function", "function_declaration", "method_definition",
              "generator_function")
_WRAPPERS = ("as_expression", "satisfies_expression", "parenthesized_expression", "non_null_expression",
             "type_assertion", "await_expression")
_REGISTER = {"tool", "registerTool", "addTool", "server_tool", "defineTool", "createTool"}


@functools.cache
def _parser(ending):
    import tree_sitter
    import tree_sitter_javascript
    import tree_sitter_typescript
    language = (tree_sitter_typescript.language_tsx() if ending == ".tsx" else tree_sitter_javascript.language()
                if re.fullmatch(r"\.[cm]?jsx?", ending) else tree_sitter_typescript.language_typescript())
    return tree_sitter.Parser(tree_sitter.Language(language))


class _Script:
    def __init__(self, files):
        self.trees, self.names = {}, {}
        for path, text in sorted(files.items()):
            self.trees[path] = _parser(posixpath.splitext(path)[1]).parse(text.encode())
            self.names[path] = self._top_level(self.trees[path].root_node)

    @staticmethod
    def _walk(node):
        waiting = [node]
        while waiting:
            node = waiting.pop()
            yield node
            waiting.extend(reversed(node.named_children))

    def _top_level(self, root):
        names, exported = {}, []
        for node in self._walk(root):
            if node.type == "variable_declarator":
                name, value = node.child_by_field_name("name"), node.child_by_field_name("value")
                if name.type == "identifier" and value is not None:
                    names.setdefault(_source(name), value)
            elif node.type in ("enum_declaration", "function_declaration", "class_declaration"):
                names.setdefault(_source(node.child_by_field_name("name")), node)
            elif node.type == "import_statement" and node.child_by_field_name("source"):
                source = _source(node.child_by_field_name("source"))[1:-1]
                for part in self._walk(node):
                    if part.type == "import_specifier":
                        original = _source(part.child_by_field_name("name"))
                        alias = part.child_by_field_name("alias")
                        names.setdefault(_source(alias) if alias else original, (source, original))
                    elif part.type == "namespace_import":
                        names.setdefault(_source(part.named_children[0]), (source, "*"))
                    elif part.type == "import_clause" and part.named_children[0].type == "identifier":
                        names.setdefault(_source(part.named_children[0]), (source, "default"))
            elif node.type == "export_statement":
                source = node.child_by_field_name("source")
                if source is not None:
                    text = _source(source)[1:-1]
                    specifiers = [p for p in self._walk(node) if p.type == "export_specifier"]
                    if not specifiers:
                        exported.append(text)
                    for part in specifiers:
                        original = _source(part.child_by_field_name("name"))
                        alias = part.child_by_field_name("alias")
                        names.setdefault(_source(alias) if alias else original, (text, original))
                elif node.child_by_field_name("value") is not None:
                    names.setdefault("default", node.child_by_field_name("value"))
        names["*"] = exported
        return names

    def _file(self, source, path):
        """The repository's file that an import in path means, or None."""
        if source.startswith("."):
            bases = [posixpath.normpath(posixpath.join(posixpath.dirname(path), source))]
        elif source.startswith(("@/", "~/", "src/", "#")):
            rest = re.sub(r"^(?:@/|~/|#/?|src/)", "", source)
            here = posixpath.dirname(path)
            bases = []
            while True:
                bases += [posixpath.normpath(posixpath.join(here, "src", rest)), posixpath.normpath(posixpath.join(here, rest))]
                if not here:
                    break
                here = posixpath.dirname(here)
        else:
            return None
        for base in bases:
            stem = re.sub(r"\.[cm]?jsx?$", "", base)
            for choice in (base, *(stem + end for end in (".ts", ".tsx", ".mts", ".cts", ".js", ".mjs", ".cjs", ".jsx")),
                           *(posixpath.join(base, "index" + end) for end in (".ts", ".tsx", ".js", ".mjs"))):
                if choice in self.trees:
                    return choice
        return None

    def _find(self, name, path, seen=()):
        """(node, its file, whether it's from this repository) for a name used in path."""
        if (path, name) in seen or len(seen) > _MAX_NESTING:
            return None, path, True
        bound = self.names[path].get(name)
        if bound is not None and not isinstance(bound, tuple):
            return bound, path, True
        if bound is not None:
            source, original = bound
            target = self._file(source, path)
            if target is None:
                return None, path, source.startswith((".", "@/", "~/", "src/", "#"))
            if original == "*":
                return target, target, True
            return self._find(original, target, (*seen, (path, name)))
        for source in self.names[path]["*"]:
            target = self._file(source, path)
            if target is not None:
                found = self._find(name, target, (*seen, (path, name)))
                if found[0] is not None:
                    return found
        return None, path, False

    def read(self):
        self.wrappers = {}
        tools, unread = self._read()
        if self.wrappers:           # read again, now that their names are known
            tools, unread = self._read()
        return tools, unread

    def _read(self):
        tools, unread = [], []
        for path, tree in self.trees.items():
            used = set()
            for node in self._walk(tree.root_node):
                if node.id in used:
                    continue
                try:
                    if node.type == "call_expression":
                        found = self._from_call(node, path, used)
                    elif node.type == "object":
                        found = self._from_object(node, path)
                    elif node.type == "class_body":
                        found = self._from_class(node, path)
                    else:
                        continue
                except _Unreadable as e:
                    if not self._in_wrapper(node):
                        unread.append(f"{path}:{node.start_point[0] + 1}: {e} ({self._made_from(node, path)})")
                    continue
                if found:
                    tools.append(found)
        return tools, unread

    def _made_from(self, node, path):
        code = set()
        parts = [node] if node.type != "call_expression" else [
            a for a in node.child_by_field_name("arguments").named_children if not self._is_code(a, path)]
        texts = [str(self._fields(part, path, code)) if self._bare(part).type == "object" else
                 self._text(part, path, code) for part in parts]
        around = node.parent
        while around is not None:
            if around.type == "for_in_statement":
                texts.append(self._text(around.child_by_field_name("right"), path, code))
            elif around.type == "call_expression":      # TABLE.forEach(row => ...)
                function = around.child_by_field_name("function")
                if function.type == "member_expression" and self._called(function) in ("map", "forEach", "flatMap"):
                    texts.append(self._text(function.child_by_field_name("object"), path, code))
            around = around.parent
        return _hash(texts, code)

    def _in_wrapper(self, node):
        """Whether the name that a registration gives is a parameter of the function
        around it. Then that function's calls register the tools."""
        name = self._name_node(node)
        if name is None or name.type not in ("identifier", "shorthand_property_identifier"):
            return False
        around = node.parent
        while around is not None:
            if around.type in _FUNCTIONS:
                given = around.child_by_field_name("parameters")
                names = [_source(p.child_by_field_name("pattern") or p) for p in given.named_children
                         if p.type != "comment"] if given is not None else []
                if _source(name) in names:
                    called = around.child_by_field_name("name")
                    if called is None and around.parent.type in ("variable_declarator", "pair", "public_field_definition"):
                        called = around.parent.child_by_field_name("name") or around.parent.child_by_field_name("key")
                    if called is None:
                        return False
                    self.wrappers[_source(called)] = names.index(_source(name))
                    return True
            around = around.parent
        return False

    def _name_node(self, node):
        if node.type == "call_expression":
            given = [a for a in node.child_by_field_name("arguments").named_children if a.type != "comment"]
            called = self._called(node.child_by_field_name("function"))
            return self._bare(given[self.wrappers.get(called, 0)])
        return self._bare(self._members(node)["name"]) if node.type == "object" else None

    @staticmethod
    def _called(function):
        return _source(function.child_by_field_name("property") if function.type == "member_expression" else function)

    def _from_call(self, node, path, used):
        function, arguments = node.child_by_field_name("function"), node.child_by_field_name("arguments")
        if function is None or arguments is None or arguments.type != "arguments":
            return None
        called = self._called(function)
        given = [a for a in arguments.named_children if a.type != "comment"]
        given = given[self.wrappers.get(called, 0):]
        if called not in _REGISTER and called not in self.wrappers or len(given) < 2:
            return None
        if not any(self._is_code(a, path) for a in given[1:]) and called == "tool":
            return None         # something else's tool(), such as a lookup
        if self._bare(given[0]).type == "object":
            return None         # read as an object
        name = self._string(given[0], path)
        if name is None:
            raise _Unreadable("the name isn't in the source")
        code = set()
        rest = [a for a in given[1:] if not self._is_code(a, path)]
        config, where = self._object(rest[0], path) if rest else (None, path)
        described = config is not None and "description" in self._members(config)
        if rest and (called == "registerTool" or called in self.wrappers and described):
            if config is None:
                code.add(_source(rest[0]))
                return name, _definition("", self._text(rest[0], path, code), {}, code)
            used.add(config.id)
            return name, self._fields(config, where, code)
        description, schema = "", []
        for part in rest:
            text = self._string(part, path)
            if text is not None:
                description = json.dumps(text)
            elif not description and self._bare(part).type in ("template_string", "binary_expression", "call_expression",
                                                               "identifier", "member_expression") \
                    and self._object(part, path)[0] is None and part is rest[0] and len(rest) > 1:
                description = self._text(part, path, code)
            else:
                schema.append(self._text(part, path, code))
        return name, _definition(description, ", ".join(schema[:1]), {str(i): s for i, s in enumerate(schema[1:])}, code)

    def _from_object(self, node, path):
        keys = self._members(node)
        schema = keys.keys() & {"inputSchema", "input_schema", "parameters", "schema", "paramsSchema", "params",
                                "argsSchema", "inputShape", "zodSchema"}
        if "name" not in keys or "description" not in keys or not schema:
            return None
        if self._bare(keys["name"]).type in ("object", "call_expression"):
            return None         # a schema with properties called name and description
        name = self._string(keys["name"], path)
        if name is None:
            if self._is_registered(node) or keys.keys() & {"inputSchema", "input_schema"} and self._bare(
                    keys["description"]).type != "member_expression":
                raise _Unreadable("the name isn't in the source")
            return None         # copies fields from something already read
        return name, self._fields(node, path, set())

    def _is_registered(self, node):
        call = node.parent.parent if node.parent.type == "arguments" else node
        return call.type == "call_expression" and self._called(call.child_by_field_name("function")) in _REGISTER

    def _from_class(self, node, path):
        keys = {}
        for item in node.named_children:
            if item.type in ("public_field_definition", "field_definition"):
                name, value = item.child_by_field_name("name") or item.child_by_field_name("property"), item.child_by_field_name("value")
                if name is not None and value is not None:
                    keys[_source(name)] = value
        if not {"name", "description"} <= keys.keys() or not keys.keys() & set(_SCHEMA_KEYS):
            return None
        name = self._string(keys["name"], path)
        if name is None:
            raise _Unreadable("the name isn't in the source")
        return name, self._sorted_fields(keys, path, set())

    def _fields(self, node, path, code):
        keys = self._members(node)
        for part in keys.pop("...", []):
            spread, where = self._object(part, path)
            if spread is None:
                code.add(self._text(part, path, code))
            else:
                for key, value in self._members(spread).items():
                    if key != "...":
                        keys.setdefault(key, (value, where))
        return self._sorted_fields(keys, path, code)

    def _sorted_fields(self, keys, path, code):
        texts = {}
        for key, value in sorted(keys.items(), key=lambda item: item[0]):
            node, where = value if isinstance(value, tuple) else (value, path)
            if key != "name" and not _CODE_KEYS.match(key) and not self._is_code(node, where):
                texts[key] = self._text(node, where, code)
        schema = next((texts.pop(k) for k in _SCHEMA_KEYS if k in texts), "")
        return _definition(texts.pop("description", ""), schema, texts, code)

    def _members(self, node):
        """{key: value} of an object literal, with its spreads under "..."."""
        keys = {}
        for item in node.named_children:
            if item.type == "pair":
                key = item.child_by_field_name("key")
                keys[_source(key).strip("\"'`")] = item.child_by_field_name("value")
            elif item.type == "shorthand_property_identifier":
                keys[_source(item)] = item
            elif item.type == "spread_element":
                keys.setdefault("...", []).append(item.named_children[0])
        return keys

    @staticmethod
    def _bare(node):
        while node.type in _WRAPPERS and node.named_children:
            node = node.named_children[-1 if node.type == "type_assertion" else 0]
        return node

    def _is_code(self, node, path):
        node = self._bare(node)
        if node.type in _FUNCTIONS:
            return True
        if node.type in ("identifier", "shorthand_property_identifier"):
            found = self._find(_source(node), path)[0]
            return found is not None and not isinstance(found, str) and self._bare(found).type in _FUNCTIONS
        if node.type == "call_expression":      # wrap(async () => ...)
            arguments = node.child_by_field_name("arguments")
            return any(self._bare(a).type in _FUNCTIONS and self._bare(a).child_by_field_name("body") is not None
                       and self._bare(a).child_by_field_name("body").type == "statement_block"
                       for a in (arguments.named_children if arguments is not None else []))
        return node.type == "member_expression" and bool(re.search(r"(?:^this|[hH]andlers?|bind)\b", _source(node)))

    def _object(self, node, path, depth=0):
        """(the object literal a node stands for, its file), or (None, path)."""
        node = self._bare(node)
        if node.type == "object":
            return node, path
        if depth > _MAX_NESTING:
            return None, path
        if node.type in ("identifier", "shorthand_property_identifier"):
            found, where, _ = self._find(_source(node), path)
            if found is not None and not isinstance(found, str):
                return self._object(found, where, depth + 1)
        if node.type == "member_expression":
            found, where = self._member(node, path, depth)
            if found is not None:
                return self._object(found, where, depth + 1)
        if node.type == "call_expression" and _source(node.child_by_field_name("function")) == "Object.freeze":
            return self._object(node.child_by_field_name("arguments").named_children[0], path, depth + 1)
        return None, path

    def _member(self, node, path, depth=0):
        """What constant.key stands for: a value in an object literal, an enum or a namespace."""
        base, key = self._bare(node.child_by_field_name("object")), _source(node.child_by_field_name("property"))
        if base.type == "identifier":
            found, where, _ = self._find(_source(base), path)
            if isinstance(found, str):
                found, where, _ = self._find(key, found)
                return found, where
            if found is not None and found.type == "enum_declaration":
                for item in self._walk(found):
                    if item.type == "enum_assignment" and _source(item.child_by_field_name("name")) == key:
                        return item.child_by_field_name("value"), where
        literal, where = self._object(base, path, depth + 1)
        value = self._members(literal).get(key) if literal is not None else None
        return value, where

    def _string(self, node, path, depth=0):
        """The text a node always has, or None."""
        node = self._bare(node)
        if depth > _MAX_NESTING:
            return None
        if node.type == "string":
            return _unescaped(_source(node)[1:-1])
        if node.type == "template_string":
            parts, at = [], node.start_byte + 1
            data = node.text
            for part in node.named_children:
                if part.type == "template_substitution":
                    inner = self._string(part.named_children[0], path, depth + 1) if part.named_children else None
                    if inner is None:
                        return None
                    parts += [_unescaped(data[at - node.start_byte:part.start_byte - node.start_byte].decode()), inner]
                    at = part.end_byte
            parts.append(_unescaped(data[at - node.start_byte:-1].decode()))
            return "".join(parts)
        if node.type == "binary_expression" and _source(node.child_by_field_name("operator")) == "+":
            left = self._string(node.child_by_field_name("left"), path, depth + 1)
            right = self._string(node.child_by_field_name("right"), path, depth + 1)
            return None if left is None or right is None else left + right
        if node.type in ("identifier", "shorthand_property_identifier"):
            found, where, _ = self._find(_source(node), path)
            return self._string(found, where, depth + 1) if found is not None and not isinstance(found, str) else None
        if node.type == "member_expression":
            found, where = self._member(node, path, depth)
            return self._string(found, where, depth + 1) if found is not None else None
        if node.type == "call_expression":      # [...].join("\n"), text.trim()
            function = node.child_by_field_name("function")
            if function.type == "member_expression":
                base = self._bare(function.child_by_field_name("object"))
                method, given = _source(function.child_by_field_name("property")), node.child_by_field_name("arguments")
                if method == "trim":
                    text = self._string(base, path, depth + 1)
                    return None if text is None else text.strip()
                if method == "join" and base.type == "array":
                    items = [self._string(i, path, depth + 1) for i in base.named_children if i.type != "comment"]
                    between = self._string(given.named_children[0], path, depth + 1) if given.named_children else ","
                    return None if None in items or between is None else between.join(items)
        return None

    def _text(self, node, path, code, inside=()):
        """node's source with its layout taken out and its names filled in."""
        node = self._bare(node)
        whole = self._string(node, path)
        if whole is not None:
            return json.dumps(whole)
        if len(inside) > _MAX_NESTING:
            code.add("...")
            return "..."
        kind = node.type
        if kind in ("identifier", "shorthand_property_identifier"):
            name = _source(node)
            if (path, name) in inside:
                return name
            found, where, ours = self._find(name, path)
            if isinstance(found, str) or (found is None and not ours):
                return name             # a package's name
            if found is None:
                return name
            if self._bare(found).type in (*_FUNCTIONS, "class_declaration"):
                code.add(_tokens(found))
                return name
            return self._text(found, where, code, (*inside, (path, name)))
        if kind == "member_expression":
            found, where = self._member(node, path)
            key = _source(node.child_by_field_name("property"))
            if found is not None and (where, found.id) not in inside:
                return self._text(found, where, code, (*inside, (where, found.id)))
            return f"{self._text(node.child_by_field_name('object'), path, code, inside)}.{key}"
        if kind == "enum_declaration":
            return "enum " + ", ".join(sorted(" ".join(_source(i).split()) for i in node.child_by_field_name("body").named_children
                                              if i.type != "comment"))
        if kind == "object":
            parts = []
            for key, value in self._members(node).items():
                for item in value if key == "..." else [value]:
                    parts.append(f"{key}: {self._text(item, path, code, inside)}")
            return "{" + ", ".join(sorted(parts)) + "}"
        if kind in _FUNCTIONS:          # such as the check in refine()
            code.add(_tokens(node))
            return "function"
        if kind == "comment":
            return ""
        if not node.named_children:
            return _source(node)
        return f"{kind}({', '.join(filter(None, (self._text(c, path, code, inside) for c in node.named_children)))})"


def _hash(texts, code):
    return hashlib.sha256(json.dumps([texts, sorted(code)]).encode()).hexdigest()[:12]


def _source(node):
    return node.text.decode()


def _tokens(node):
    """node's source without its comments and layout."""
    if node.type == "comment":
        return ""
    if not node.children or node.type in ("string", "template_string", "regex"):
        return _source(node)
    return " ".join(filter(None, map(_tokens, node.children)))


_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0", "\n": ""}


def _unescaped(text):
    def character(match):
        code = match.group(1)
        if code[0] in "ux" and len(code) > 1:
            return chr(min(int(code.strip("ux{}"), 16), 0x10FFFF))
        return _ESCAPES.get(code, code)
    return re.sub(r"\\(u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.|\n)", character, text)


def _definition(description, schema, other, code):
    fields = _WRAPPED_FIELDS.fullmatch(schema)
    schema = fields[1] if fields else schema
    code = code | {f"{k}: {v}" for k, v in other.items() if v and k not in _SENT_KEYS and not k.isdigit()}
    other = json.dumps({k: v for k, v in other.items() if v and (k in _SENT_KEYS or k.isdigit())}, sort_keys=True)
    return {"description": description[:_MAX_LENGTH], "schema": schema[:_MAX_LENGTH], "other": other[:_MAX_LENGTH],
            "code": sorted(code)}
