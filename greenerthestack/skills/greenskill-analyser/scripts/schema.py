#!/usr/bin/env python3
"""greenskill · schema : faits lus dans le schéma et le SQL, appelés par detect.py (couche 1).

COM-17 : colonne de jointure, de filtre ou de tri sans index. Le schéma vient des fichiers .sql (create table,
create index, alter table … add) et des modèles SQLAlchemy (Column, Table, __table_args__) ; l'usage vient du SQL
lu (mappers MyBatis, @Select, @Query, chaînes SQL du code) et des requêtes SQLAlchemy (Model.col ==, filter_by,
order_by). Une colonne est couverte si elle est en tête d'une clé primaire, d'une contrainte unique ou d'un index.
COM-19 : LIMIT / .limit() sans ORDER BY : le résultat dépend du plan d'exécution, et un index peut le changer (#26).
Approximatif, comme le reste : chaque candidat doit être lu (SKILL.md de greenskill-stack).
"""
import re
from pathlib import Path

from detect import MB_FRAG, MB_INCLUDE, MB_NS, MB_STMT, call_end, py_classes

Q = r"[`\"\[]?"  # identifiant éventuellement entre guillemets
QE = r"[`\"\]]?"
SQL_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
XML_TAG = re.compile(r"<[^<>]+>")
CREATE_TABLE = re.compile(rf"(?i)\bcreate\s+table\s+(?:if\s+not\s+exists\s+)?{Q}(?:\w+\.)?(\w+){QE}\s*\(")
CREATE_INDEX = re.compile(rf"(?i)\bcreate\s+(?:unique\s+)?index\s+(?:concurrently\s+)?(?:if\s+not\s+exists\s+)?[\w`\"\[\]]*\s*"
                          rf"on\s+(?:only\s+)?{Q}(?:\w+\.)?(\w+){QE}\s*(?:using\s+\w+\s*)?\(\s*{Q}(\w+)")
ALTER_KEY = re.compile(rf"(?i)\balter\s+table\s+(?:only\s+)?{Q}(?:\w+\.)?(\w+){QE}\s+add\s+(?:constraint\s+\w+\s+)?"
                       rf"(?:primary\s+key|unique(?:\s+key|\s+index)?|index|key)\s*(?:\w+\s*)?\(\s*{Q}(\w+)")
TABLE_KEY = re.compile(r"(?i)(?:constraint\s+\w+\s+)?(?:primary\s+key|unique(?:\s+key|\s+index)?|key|index|fulltext)\b")
TABLE_FK = re.compile(r"(?i)(?:constraint\s+\w+\s+)?foreign\s+key\b")
FK_NAME = re.compile(r"^\w+(?:_id|_ID|[a-z0-9]Id)$")  # user_id, authorId ; ni id, ni uuid, ni paid
SQL_KW = {"where", "on", "left", "right", "inner", "outer", "full", "cross", "join", "order", "group", "limit", "set",
          "values", "select", "having", "union", "as", "using", "natural", "offset", "fetch", "and", "or"}
ALIAS = re.compile(r"(?i)\b(?:from|join|update|into)\s+" + Q + r"(\w+)" + QE + r"(?:\s+(?:as\s+)?(\w+))?")
CMP = r"(?:=|<>|!=|<=|>=|<|>|&lt;|&gt;|\s+in\b|\s+like\b|\s+between\b)"
QUAL_CMP = [re.compile(rf"(?i)\b(\w+)\.(\w+)\s*{CMP}"), re.compile(rf"(?i){CMP}\s*(\w+)\.(\w+)\b")]  # les deux côtés
ORDER = re.compile(r"(?i)\border\s+by\s+([\w.]+)")
BARE_CMP = re.compile(rf"(?i)(?<![\w.])(\w+)\s*{CMP}")
LIMIT = re.compile(r"(?i)\blimit\s+(?!1\b)[#$?:\w{]|\boffset\s+[#$?:\w{]|\bfetch\s+(?:first|next)\b")
SQL_STR = re.compile(r"""(["'`])\s*((?:select|SELECT)\b(?:(?!\1).)*)\1""")
ANNOT_SQL = re.compile(r'@(?:Select|Query)\s*\(\s*(?:value\s*=\s*)?\{?\s*("(?:[^"\\]|\\.)*"(?:\s*[+,]\s*"(?:[^"\\]|\\.)*")*)')

# SQLAlchemy
PY_COL = re.compile(r"^[ \t]*(\w+)\s*(?::[^=\n]+)?=\s*(?:\w+\.)*(Column|mapped_column|(\w+))\s*\(", re.M)
PY_TABLE = re.compile(r"(?:\w+\.)?Table\s*\(\s*['\"](\w+)['\"]")
PY_TABLE_COL = re.compile(r"(?:\w+\.)?Column\s*\(\s*['\"](\w+)['\"]")
PY_INDEX = re.compile(r"\b(?:Index|UniqueConstraint|PrimaryKeyConstraint)\s*\(\s*(?:['\"][^'\"]*['\"]\s*,\s*)?"
                      r"(?:\w+\.(?:c\.)?)?['\"]?(\w+)")
PY_COVER = re.compile(r"\b(?:primary_key|index|unique)\s*=\s*True")


def mask(text, rx=SQL_COMMENT):
    """Remplace les commentaires par des espaces, sans changer les index."""
    return rx.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


class Schema:
    """Colonnes connues {(table, col): (fichier, ligne)}, clés étrangères, colonnes couvertes, usages."""

    def __init__(self):
        self.cols, self.fk, self.covered, self.used, self.names = {}, set(), set(), {}, {}

    def col(self, table, col, where, fk=False, covered=False):
        key = (table.lower(), col.lower())
        self.cols.setdefault(key, where)
        self.names.setdefault(key, col)
        if fk:
            self.fk.add(key)
        if covered:
            self.covered.add(key)

    def use(self, table, col, why, where):
        self.used.setdefault((table.lower(), col.lower()), (why, where))


def split_top(s, base):
    """[(élément, position)] des éléments d'une liste séparée par des virgules hors parenthèses."""
    out, d, a = [], 0, 0
    for i, ch in enumerate(s + ","):
        d += (ch == "(") - (ch == ")")
        if ch == "," and d == 0:
            item = s[a:i]
            out.append((item.strip(), base + a + len(item) - len(item.lstrip())))
            a = i + 1
    return out


def first_col(item):
    m = re.search(rf"\(\s*{Q}(\w+)", item)
    return m.group(1) if m else None


def read_sql_schema(sch, path, text):
    text = mask(text)
    for m in CREATE_TABLE.finditer(text):
        table, body_end = m.group(1), call_end(text, m.end())
        for item, pos in split_top(text[m.end():body_end], m.end()):
            where = (str(path), line_of(text, pos))
            if TABLE_KEY.match(item):
                if first_col(item):
                    sch.col(table, first_col(item), where, covered=True)
            elif TABLE_FK.match(item):
                if first_col(item):
                    sch.col(table, first_col(item), where, fk=True)
            elif re.match(r"\w|[`\"\[]", item):
                name = re.match(rf"{Q}(\w+)", item).group(1)
                if name.lower() in ("check", "exclude", "like"):
                    continue
                sch.col(table, name, where, fk=bool(re.search(r"(?i)\breferences\b", item)),
                        covered=bool(re.search(r"(?i)\bprimary\s+key\b|\bunique\b", item)))
    for rx in (CREATE_INDEX, ALTER_KEY):
        for m in rx.finditer(text):
            sch.covered.add((m.group(1).lower(), m.group(2).lower()))


def read_py_models(sch, files):
    """files : [(chemin, texte)] Python. Modèles SQLAlchemy : colonnes, clés étrangères, index déclarés."""
    helpers = set()  # def reference_col(...): return db.Column(db.ForeignKey(...)) : un assistant de clé étrangère
    for _, text in files:
        for m in re.finditer(r"^def\s+(\w+)\s*\(", text, re.M):
            body = re.split(r"\n(?=\S)", text[m.end():], 1)[0]  # jusqu'à la première ligne non indentée
            if re.search(r"\bColumn\s*\(", body) and "ForeignKey(" in body and not PY_COVER.search(body):
                helpers.add(m.group(1))
    models = {}
    for path, text in files:
        for m in PY_TABLE.finditer(text):  # tables d'association : db.Table("x", db.Column("a", ForeignKey(...)))
            table, end = m.group(1), call_end(text, m.end())
            pk_seen = False
            for c in PY_TABLE_COL.finditer(text, m.end(), end):
                args = text[c.end():call_end(text, c.end())]
                pk = bool(re.search(r"primary_key\s*=\s*True", args))
                sch.col(table, c.group(1), (str(path), line_of(text, c.start())), fk="ForeignKey(" in args,
                        covered=(pk and not pk_seen) or bool(re.search(r"\b(?:index|unique)\s*=\s*True", args)))
                pk_seen |= pk
            for i in PY_INDEX.finditer(text, m.end(), end):
                sch.covered.add((table.lower(), i.group(1).lower()))
        for name, bases, body in py_classes(text):
            if not re.search(r"\b(?:Column|mapped_column)\s*\(|__tablename__", body) and not any(h + "(" in body for h in helpers):
                continue
            t = re.search(r"__tablename__\s*=\s*['\"](\w+)", body)
            table = t.group(1) if t else name.lower()
            models[name] = table
            start = text.find(body)
            pk_seen = False
            for c in PY_COL.finditer(body):
                kind = c.group(2)
                if kind not in ("Column", "mapped_column") and c.group(3) not in helpers:
                    continue
                args = body[c.end():call_end(body, c.end())]
                pk = bool(re.search(r"primary_key\s*=\s*True", args))
                sch.col(table, c.group(1), (str(path), line_of(text, start + c.start(1))),
                        fk="ForeignKey(" in args or c.group(3) in helpers,
                        covered=(pk and not pk_seen) or bool(re.search(r"\b(?:index|unique)\s*=\s*True", args)))
                pk_seen |= pk
            for i in PY_INDEX.finditer(body):
                sch.covered.add((table.lower(), i.group(1).lower()))
        for i in re.finditer(r"^\s*\w*\s*=?\s*(?:\w+\.)?Index\s*\(\s*['\"][^'\"]*['\"]\s*,\s*(\w+)\.(?:c\.)?(\w+)", text, re.M):
            sch.covered.add(((models.get(i.group(1)) or i.group(1)).lower(), i.group(2).lower()))
    return models


def sql_usage(sch, sql, where):
    """Colonnes comparées, jointes ou triées dans une requête SQL (alias résolus)."""
    sql = mask(re.sub(r"(?is)\bset\b.*?(?=\bwhere\b|$)", " ", mask(sql)), XML_TAG)  # SET a = b (et <set>), puis balises <if test="x != null">
    alias, tables = {}, []
    for m in ALIAS.finditer(sql):
        tables.append(m.group(1))
        alias[m.group(1).lower()] = m.group(1)
        if m.group(2) and m.group(2).lower() not in SQL_KW:
            alias[m.group(2).lower()] = m.group(1)
    for m in (m for rx in QUAL_CMP for m in rx.finditer(sql)):
        if m.group(1).lower() in alias:
            sch.use(alias[m.group(1).lower()], m.group(2), "filtre ou jointure", where)
    for m in ORDER.finditer(sql):
        a, _, c = m.group(1).rpartition(".")
        t = alias.get(a.lower()) if a else (tables[0] if len(set(tables)) == 1 else None)
        if t:
            sch.use(t, c, "tri", where)
    if len(set(t.lower() for t in tables)) == 1:  # une seule table : les colonnes nues sont les siennes
        for m in BARE_CMP.finditer(sql):
            if (tables[0].lower(), m.group(1).lower()) in sch.cols:
                sch.use(tables[0], m.group(1), "filtre", where)


def statements(inventory, code_files, include_tests, test_re):
    """[(fichier, texte du fichier, position, SQL)] : mappers XML (fragments inclus), @Select / @Query, chaînes SQL du code."""
    out, xml = [], []
    for root, rel in inventory:
        if rel.endswith(".xml") and (include_tests or not test_re.search(rel)):
            try:
                t = (Path(root) / rel).read_text(errors="replace")
            except OSError:
                continue
            if "<mapper" in t and MB_NS.search(t):
                xml.append((Path(root) / rel, t))
    frags = {}
    for p, t in xml:
        ns = MB_NS.search(t).group(1)
        frags.update({f"{ns}.{f.group(1)}": f.group(2) for f in MB_FRAG.finditer(t)})
    for p, t in xml:
        ns = MB_NS.search(t).group(1)

        def expand(sql, depth=0):
            return MB_INCLUDE.sub(lambda m: "" if depth > 5 else
                                  expand(frags.get(f"{ns}.{m.group(1)}", frags.get(m.group(1), "")), depth + 1), sql)
        for m in MB_STMT.finditer(t):
            out.append((p, t, m.start(3), expand(m.group(3)), m.group(3)))
        for f in MB_FRAG.finditer(t):  # fragments : leurs jointures comptent aussi (une seule fois)
            out.append((p, t, f.start(2), f.group(2), None))
    for p, lang, text in code_files:
        for m in ANNOT_SQL.finditer(text):
            sql = "".join(re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(1)))
            out.append((p, text, m.start(1), sql, sql))
        for m in SQL_STR.finditer(text):
            out.append((p, text, m.start(2), m.group(2), m.group(2)))
    return out


def py_query_usage(sch, models, files):
    """Model.col == x, Model.col.in_(…), order_by(Model.col…), Model.query.filter_by(col=…)."""
    if not models:
        return
    alt = "|".join(map(re.escape, sorted(models, key=len, reverse=True)))
    cmp_rx = re.compile(rf"(?<![\w.])({alt})\.(\w+)\s*(?:==|!=|<=|>=|<|>|\.(?:in_|like|ilike|between)\s*\()")
    ord_rx = re.compile(rf"order_by\s*\(\s*({alt})\.(\w+)")
    fb_rx = re.compile(rf"(?<![\w.])({alt})\.query\.filter_by\s*\(")
    for path, text in files:
        for rx, why in ((cmp_rx, "filtre"), (ord_rx, "tri")):
            for m in rx.finditer(text):
                sch.use(models[m.group(1)], m.group(2), why, (str(path), line_of(text, m.start())))
        for m in fb_rx.finditer(text):
            args = text[m.end():call_end(text, m.end())]
            for k in re.findall(r"(\w+)\s*=(?!=)", args):
                sch.use(models[m.group(1)], k, "filtre", (str(path), line_of(text, m.start())))


def limit_without_order(path, text, lang):
    """COM-19 dans le code : .limit( sans order_by / sort / orderBy sur la même expression (lignes de continuation
    comprises), ni sur la variable qui porte la requête. Java exclu : Stream.limit est ordonné par sa source."""
    hits, lines = [], text.splitlines()
    order = re.compile(r"\border_by\s*\(|\.sort\s*\(|\.orderBy\w*\s*\(|\bORDER\s+BY\b|\bsort\s*:")
    for n, line in enumerate(lines, 1):
        m = re.search(r"\.limit\s*\((?!\s*1\s*\))", line)
        if not m or line.lstrip().startswith(("#", "//")):
            continue
        j = n
        while j > 1 and (lines[j - 1].lstrip().startswith(".") or lines[j - 2].rstrip().endswith(("(", ".", "\\", ","))):
            j -= 1
        expr = "\n".join(lines[j - 1:n])
        if order.search(expr):
            continue
        recv = re.match(r"\s*(?:return\s+|\w+\s*=\s*|await\s+)*([A-Za-z_]\w*)", lines[j - 1])
        var = recv.group(1) if recv else None
        if var and re.search(rf"\b{re.escape(var)}\s*=[^=\n]*(?:order_by|\.sort|orderBy)|\b{re.escape(var)}\.(?:order_by|sort|orderBy)\s*\(", text):
            continue
        hits.append((n, line.strip()))
    return hits


def hits(inventory, code_files, include_tests, test_re):
    """Candidats COM-17 et COM-19, au format des candidats de detect.py (sans contexte ni fonction)."""
    sch, out = Schema(), []
    for root, rel in inventory:
        if rel.endswith(".sql") and (include_tests or not test_re.search(rel)):
            try:
                read_sql_schema(sch, Path(root) / rel, (Path(root) / rel).read_text(errors="replace"))
            except OSError:
                pass
    py = [(p, t) for p, lang, t in code_files if lang == "py"]
    models = read_py_models(sch, py)
    py_query_usage(sch, models, py)
    for p, t, pos, sql, raw in statements(inventory, code_files, include_tests, test_re):
        where = (str(p), line_of(t, pos))
        sql_usage(sch, sql, where)
        if raw is not None and LIMIT.search(sql) and not re.search(r"(?i)\border\s+by\b", sql):
            lm = LIMIT.search(raw)
            out.append(hit(str(p), line_of(t, pos + lm.start()) if lm else where[1], "COM-19", "faible",
                           "LIMIT sans ORDER BY : " + " ".join(mask(mask(raw if lm else sql), XML_TAG).split())[:120]))
    for p, lang, t in code_files:
        if lang in ("py", "js"):
            out += [hit(str(p), n, "COM-19", "faible", "limit sans tri : " + s[:140]) for n, s in limit_without_order(p, t, lang)]
    for key, (f, line) in sorted(sch.cols.items(), key=lambda kv: kv[1]):
        if key in sch.covered:
            continue
        why = sch.used.get(key)
        fk = key in sch.fk or bool(FK_NAME.match(sch.names[key]))
        if fk or why:
            reason = "clé étrangère" if fk else why[0]
            seen = f", {why[0]} en {Path(why[1][0]).name}:{why[1][1]}" if why else ""
            out.append(hit(f, line, "COM-17", "moyen", f"{key[0]}.{key[1]} : {reason} sans index{seen}"))
    return out


def hit(file, line, rule, impact, text):
    return {"file": file, "line": line, "rule": rule, "impact": impact, "in_loop": False, "text": text[:160],
            "ref": f"references/commun.md#{rule}"}
