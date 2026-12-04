"""greenskill · pyast : lecture syntaxique du Python avec le module ast (stdlib), pour detect.py et flows.py.

Remplace les regex là où elles se trompent : ce qui s'exécute à chaque tour de boucle (corps de for, condition et
corps de while, élément et filtres d'une compréhension sur plusieurs lignes, générateurs passés à sum/any, lambda
passée à map/filter/sorted), chaînes sur plusieurs lignes, classes et leurs bases. Si le fichier ne se parse pas
(Python 2, fichier modèle), parse() renvoie None et detect.py garde les regex.
"""
import ast
from functools import lru_cache

# fonctions qui appellent leur argument lambda une fois par élément
PER_ITEM_CALLS = {"map", "filter", "sorted", "sort", "min", "max", "reduce", "starmap", "apply", "applymap", "groupby",
                  "transform", "agg", "aggregate", "pipe"}
COMPS = (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


@lru_cache(maxsize=512)
def parse(text):
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def _col(line, col):
    """Décalage ast (octets UTF-8) → index de caractère dans la ligne."""
    return len(line.encode()[:col].decode(errors="ignore"))


def loop_regions(tree, lines):
    """{ligne: [(début, fin)]} : parties de chaque ligne exécutées à chaque tour d'une boucle (index de caractères)."""
    out = {}

    def mark(node):
        l1, l2 = node.lineno, node.end_lineno
        c1, c2 = _col(lines[l1 - 1], node.col_offset), _col(lines[l2 - 1], node.end_col_offset)
        for n in range(l1, l2 + 1):
            out.setdefault(n, []).append((c1 if n == l1 else 0, c2 if n == l2 else len(lines[n - 1])))

    def visit(node, inloop):
        if isinstance(node, DEFS):  # une fonction définie dans une boucle n'exécute pas son corps à chaque tour
            for d in getattr(node, "decorator_list", []):
                visit(d, inloop)
            for s in node.body:
                visit(s, False)
            return
        if inloop and isinstance(node, (ast.stmt, ast.expr)):
            if any(isinstance(x, DEFS) for x in ast.walk(node)):  # rare : un def imbriqué dans l'instruction
                for c in ast.iter_child_nodes(node):
                    visit(c, True)
            else:
                mark(node)
            return
        if isinstance(node, (ast.For, ast.AsyncFor)):
            visit(node.iter, inloop)  # l'itérable est évalué une fois
            for s in node.body:
                visit(s, True)
            for s in node.orelse:
                visit(s, inloop)
        elif isinstance(node, ast.While):
            visit(node.test, True)
            for s in node.body:
                visit(s, True)
            for s in node.orelse:
                visit(s, inloop)
        elif isinstance(node, COMPS):
            first, *rest = node.generators
            visit(first.iter, inloop)
            per_item = [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
            per_item += first.ifs + [x for g in rest for x in (g.iter, *g.ifs)]
            for x in per_item:
                visit(x, True)
        elif isinstance(node, ast.Call):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            visit(f, inloop)
            for a in [*node.args, *(k.value for k in node.keywords)]:
                if name in PER_ITEM_CALLS and isinstance(a, ast.Lambda):
                    visit(a.body, True)
                else:
                    visit(a, inloop)
        else:
            for c in ast.iter_child_nodes(node):
                visit(c, inloop)

    visit(tree, False)
    return out


def string_lines(tree):
    """Lignes à ignorer : docstrings et chaînes seules en instruction (en entier), suite des chaînes multi-lignes."""
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            skip.update(range(node.lineno, node.end_lineno + 1))
        elif isinstance(node, (ast.Constant, ast.JoinedStr)) and node.end_lineno > node.lineno and \
                (isinstance(node, ast.JoinedStr) or isinstance(node.value, (str, bytes))):
            skip.update(range(node.lineno + 1, node.end_lineno + 1))
    return skip


def classes(text):
    """[(nom, [bases], corps)] comme detect.py_classes, ou None si le fichier ne se parse pas. Bases sur plusieurs
    lignes, classes sans parenthèses et imbriquées comprises ; mots-clés (metaclass=) exclus."""
    tree = parse(text)
    if tree is None:
        return None
    lines, out = text.splitlines(), []
    for node in sorted((n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)), key=lambda n: n.lineno):
        first = node.body[0]
        start = min([first.lineno] + [d.lineno for d in getattr(first, "decorator_list", [])])
        bases = [ast.get_source_segment(text, b) or "" for b in node.bases]
        out.append((node.name, [" ".join(b.split()) for b in bases], "\n".join(lines[start - 1:node.end_lineno])))
    return out
