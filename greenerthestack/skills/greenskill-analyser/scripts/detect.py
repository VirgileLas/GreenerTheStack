#!/usr/bin/env python3
"""greenskill · detect : couches 1 et 2a de l'analyse green (Python stdlib, lecture seule).

Usage : python3 detect.py <fichier|dossier> [...] [--projet] [--connecteur FICHIER] [--json] [--tests] [--max N] [--context N]
        python3 detect.py <cible> --batch <dossier|auto> [--lot 30]   gros volume : candidats et chaînes en lots
        python3 detect.py --merge <dossier>                          consolidation des faits établis par lot
Couche 1 : candidats locaux par langage (C#, Java, Python, JS/TS), rattachés à leur fonction et à leurs points
d'entrée. Couche 2a (flows.py) : chaînes « entrée → … → boucle → appel → … → I/O » à travers les fichiers.
Couche 3 (--projet) : appels HTTP clients raccordés aux routes serveur, entre paquets (front → API → BDD).
Tout est CANDIDAT : l'agent établit les faits (SKILL.md, étape 3) puis juge. Résolution des appels par nom, sans
types : approximative, chaque chaîne doit être lue. Python est lu par son arbre syntaxique (pyast.py : boucles,
compréhensions, chaînes, classes), avec repli sur les regex si le fichier ne se parse pas ; les autres langages par regex.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # pyast, à côté (fonctionne aussi en python3 -I)
import pyast  # noqa: E402

SKIP_DIRS = {".git", "node_modules", "bin", "obj", "target", "dist", "build", "out", ".next", ".nuxt", "coverage",
             ".venv", "venv", "env", "__pycache__", ".tox", "vendor", "packages", "migrations", ".gradle", ".idea",
             "bower_components", "jspm_packages", "third_party", "third-party", "wp-includes", "wp-admin"}
EXT = {".cs": "cs", ".java": "java", ".py": "py", ".js": "js", ".mjs": "js", ".cjs": "js", ".jsx": "js",
       ".ts": "js", ".tsx": "js", ".mts": "js", ".cts": "js", ".go": "go"}
# tests et code hors production (outillage, docs, exemples, benchmarks) : exclus sauf --tests
TEST_RE = re.compile(r"(?:^|/)(?:tests?|__tests__|__test-utils__|test-utils|testing|e2e|spec|specs|fixtures?|docs?|examples?|samples?|benchmarks?)/|\.(?:test|spec)\.|_test\.py$|(?:^|/)test_[^/]*\.py$|_test\.go$|Tests?\.(?:cs|java)$")
IMPACT_ORDER = {"élevé": 0, "moyen": 1, "faible": 2}
# code tiers ou généré embarqué dans le dépôt : bannière de licence, bundle UMD/webpack, fichier minifié
VENDORED_HEAD = re.compile(r"^\s*/\*!|@license|webpackUniversalModuleDefinition|Source: \S+\.min\.js|^\s*/\*\s*eslint-disable\s*\*/\s*$")


def vendored(text):
    lines = text.splitlines() or [""]
    return bool(VENDORED_HEAD.search(text[:600])) or sum(map(len, lines)) / len(lines) > 300


REF_FILE = {"COM": "commun.md", "CS": "csharp.md", "JAVA": "java.md", "PY": "python.md", "JS": "javascript.md", "GO": "go.md"}
COMPOSE_RE = re.compile(r"(?:^|/)(?:docker-)?compose[\w.-]*\.ya?ml$")
MANIFEST_RE = re.compile(r"(?:^|/)(?:package\.json|[^/]+\.csproj|pom\.xml|build\.gradle(?:\.kts)?|requirements[^/]*\.txt|pyproject\.toml|Pipfile|go\.mod|Gopkg\.toml|glide\.yaml)$")
# frameworks, ORM et clients qui orientent l'analyse (N+1, cache, files, vectorisation)
KNOWN = ["express", "fastify", "@nestjs/core", "next", "react", "@angular/core", "vue", "mongoose", "prisma", "typeorm",
         "sequelize", "knex", "pg", "mysql2", "redis", "ioredis", "amqplib", "kafkajs", "axios",
         "Microsoft.EntityFrameworkCore", "Dapper", "StackExchange.Redis", "MassTransit", "RabbitMQ.Client",
         "spring-boot-starter-web", "spring-boot-starter-webflux", "spring-boot-starter-data-jpa", "hibernate-core",
         "spring-kafka", "spring-boot-starter-amqp", "jedis", "lettuce-core",
         "django", "flask", "fastapi", "sqlalchemy", "pandas", "numpy", "requests", "httpx", "celery", "redis-py", "pymongo",
         "github.com/jmoiron/sqlx", "gopkg.in/mgo.v2", "go.mongodb.org/mongo-driver", "gorm.io/gorm", "github.com/jinzhu/gorm",
         "github.com/go-kit/kit", "github.com/gin-gonic/gin", "github.com/labstack/echo", "github.com/go-chi/chi",
         "github.com/gorilla/mux", "github.com/streadway/amqp", "github.com/rabbitmq/amqp091-go", "github.com/go-redis/redis",
         "github.com/redis/go-redis", "github.com/segmentio/kafka-go"]
KNOWN_RE = re.compile(r"(?<![\w.-])(" + "|".join(map(re.escape, KNOWN)) + r")(?![\w-])")

LOOP_RE = {
    "cs": re.compile(r"\b(?:for|foreach|while|do)\b|\.ForEach\s*\(|Parallel\.For(?:Each)?\s*\(|"
                     r"\.(?:Select|SelectMany|Where|Any|All|Count|Sum|First|FirstOrDefault|ToDictionary|GroupBy|OrderBy)\s*\(\s*\(?\w*\)?\s*=>"),
    "java": re.compile(r"\b(?:for|while|do)\b|\.(?:forEach|map|filter|flatMap|anyMatch|allMatch|noneMatch|peek|removeIf|mapToInt|mapToObj)\s*\("),
    "js": re.compile(r"\b(?:for|while|do)\b|\.(?:forEach|map|filter|reduce|flatMap|some|every|find|findIndex|sort)\s*\("),
    "go": re.compile(r"\bfor\b"),  # Go n'a que for (range, condition, infinie)
}
# Java : map/filter/flatMap existent aussi sur Optional (au plus un élément) ; ce n'est une boucle que sur un flux
JAVA_AMBIGUOUS = {"map", "filter", "flatMap"}
JAVA_STREAM = re.compile(r"\b(?:stream|parallelStream|chars|codePoints|lines)\s*\(|\b(?:Int|Long|Double)?Stream\b|\bFlux\b|"
                         r"\.(?:boxed|mapToObj|mapToInt|mapToLong|mapToDouble)\s*\(")
PY_LOOP = re.compile(r"^\s*(?:async\s+)?(?:for|while)\b")
PY_COMPREHENSION = re.compile(r"[\[({](?:[^\[\](){}]|[\[(][^\[\]()]*[\])])*?\bfor\s+.+?\s+in\s+")  # élément avec un niveau d'appels

# (règle, impact, dans une boucle seulement, motif) — les identifiants renvoient aux fichiers references/*.md
HTTP = r"\b(?:fetch|axios(?:\.\w+)?|got|superagent|requests\.\w+|httpx\.\w+|urlopen|https?\.(?:get|request)|" \
       r"(?:Get|Post|Put|Patch|Delete|Send)Async|getForObject|getForEntity|postForObject|sendAsync|HttpRequest\.newBuilder|" \
       r"\w*[Tt]emplate(?:\(\))?\.exchange|(?<![\w.$])request(?:\.(?:get|post|put|patch|delete|head))?)\s*\("  # request : npm
DB = r"\b(?:cursor|conn|connection|db|_db|stmt|statement|jdbcTemplate|session|entityManager|em|knex|pool|prisma\.\w+|" \
     r"\w*[Rr]epository|\w*[Rr]epo|\w*[Mm]apper|\w*D[Aa][Oo]|\w+\.objects|\w*(?:[cC]ontext|[cC]tx|[dD]b)\.[A-Z]\w*|\w+Model)\.(?:execute\w*|query\w*|" \
     r"find\w*|get|filter|all|First\w*|Single\w*|Where|Any\w*|Count\w*|Find\w*|save\w*|insert\w*|update\w*|delete\w*|" \
     r"create\w*|upsert|persist|merge|raw|select\w*|fetch\w*|aggregate|Add\w*|Remove\w*|ToList\w*)\s*\(|[\"'`]\s*(?:SELECT|INSERT|UPDATE|DELETE)\s"
# modèles ORM déclarés dans le projet (Mongoose, Sequelize, Objection, TypeORM Active Record ; Peewee, Tortoise,
# MongoEngine) : leurs méthodes statiques sont des requêtes (Product.findOne, User.findAll, Tweet.select)
MODEL_DECL = {
    "js": re.compile(r"(?:\b(?:const|let|var)\s+(\w+)\s*=\s*)?(?<![\w.])(?:mongoose\.)?model\s*(?:<[^>]*>)?\s*\(\s*['\"`](\w+)"
                     r"|\b(?:const|let|var)\s+(\w+)\s*=\s*\w*[sS]equelize\.define\s*\(|\w*[sS]equelize\.define\s*\(\s*['\"`](\w+)"
                     r"|\bclass\s+(\w+)\s+extends\s+(?:Model|BaseEntity)\b"),
}
# Python : classes et bases lues bloc par bloc (orm_models_py) ; un modèle hérite, même indirectement et parmi
# plusieurs bases, de Model / Document / DeclarativeBase ou d'une base `declarative_base()`. BaseModel (Pydantic) exclu.
PY_CLASS = re.compile(r"^([ \t]*)class\s+(\w+)\s*\(([^)]*)\)\s*:", re.M)
PY_ROOT = re.compile(r"^(?:\w+\.)*(?:Model|Document|DynamicDocument|DeclarativeBase)$")
PY_DECLARATIVE = re.compile(r"^\s*(\w+)\s*=\s*(?:\w+\.)*declarative_base\s*\(", re.M)
PY_FIELD = re.compile(r"__tablename__|__collection__|\b(?:Column|mapped_column|relationship|ForeignKey|\w+Field)\s*\(")
MODEL_METHODS = {
    "js": r"find\w*|create\w*|update\w*|delete\w*|insert\w*|upsert\w*|count\w*|aggregate|exists|distinct|bulk\w*|"
          r"destroy|remove\w*|save|query|where|increment|decrement|populate",
    "py": r"select|get|get_or_none|get_or_create|filter|exclude|create|insert\w*|update|delete\w*|bulk_\w+|all|first|"
          r"exists|count|objects\.\w+|query\.\w+|raw",  # query.* : Flask-SQLAlchemy (Article.query.filter_by)
}


def py_classes(text):
    """[(nom, [bases], corps)] des classes d'un fichier Python (corps : lignes plus indentées que `class`).
    Lu par l'AST (pyast) ; regex en repli si le fichier ne se parse pas."""
    found = pyast.classes(text)
    if found is not None:
        return found
    out, lines = [], text.splitlines()
    for m in PY_CLASS.finditer(text):
        start, ind = text.count("\n", 0, m.start()) + 1, len(m.group(1))
        body = []
        for line in lines[start:]:
            if line.strip() and len(line) - len(line.lstrip()) <= ind:
                break
            body.append(line)
        out.append((m.group(2), [b.split("=")[0].strip() for b in m.group(3).split(",") if b.strip()], "\n".join(body)))
    return out


def orm_models_py(texts):
    """Modèles Python : héritage transitif (bases multiples, mixins, `Base = declarative_base()`). Exclus : les bases
    elles-mêmes (`__abstract__`, DeclarativeBase directe) et les mixins (méthodes sans aucun champ)."""
    classes, roots = {}, set()
    for text in texts:
        roots |= set(PY_DECLARATIVE.findall(text))
        for name, bases, body in py_classes(text):
            classes.setdefault(name, (bases, body))
    models, changed = set(), True
    while changed:
        changed = False
        for name, (bases, _) in classes.items():
            if name not in models and any(PY_ROOT.match(b) or b in roots or b.split(".")[-1] in models for b in bases):
                models.add(name)
                changed = True
    return {n for n in models if not re.search(r"__abstract__\s*=\s*True", classes[n][1])
            and not any(b.endswith("DeclarativeBase") for b in classes[n][0])
            and (PY_FIELD.search(classes[n][1]) or not re.search(r"^\s+def\s", classes[n][1], re.M))}


def orm_models(texts):
    """{langage: noms des modèles ORM déclarés} sur l'ensemble des fichiers [(langage, texte)]."""
    found = {}
    for lang, text in texts:
        rx = MODEL_DECL.get(lang)
        if rx:
            found.setdefault(lang, set()).update(n for m in rx.finditer(text) for n in m.groups() if n)
    py = orm_models_py([t for lang, t in texts if lang == "py"])
    if py:
        found["py"] = py
    return found


def relation_targets(texts):
    """Python (SQLAlchemy) : {nom d'accès à une relation : entité atteinte}, pour attribuer les accès paresseux dans
    le connecteur. Table d'association (`secondary=`) si elle existe, sinon le modèle cible ; un backref atteint la
    classe qui déclare la relation."""
    out = {}
    for lang, text in texts:
        if lang != "py":
            continue
        for owner, _, body in py_classes(text):
            for m in REL_DECL["py"][0].finditer(body):
                args = body[m.end():call_end(body, m.end())]
                sec = re.search(r"secondary\s*=\s*['\"]?(\w+)", args)
                tgt = re.match(r"\s*['\"]?(\w+)", args)
                out.setdefault(m.group(1), sec.group(1) if sec else tgt.group(1) if tgt else None)
                for alias in REL_ALIAS.findall(args):
                    out.setdefault(alias, sec.group(1) if sec else owner)
    return {k: v for k, v in out.items() if v}


# relations chargées à la demande : y accéder pour un élément déclenche une requête (N+1 implicite, sans appel visible)
REL_DECL = {
    "py": [re.compile(r"^\s*(\w+)\s*(?::[^=\n]+)?=\s*(?:\w+\.)?relationship\s*\(", re.M),  # SQLAlchemy
           re.compile(r"^\s*(\w+)\s*=\s*(?:models\.)?(?:ForeignKey|OneToOneField|ManyToManyField)\s*\(", re.M)],  # Django
    "java": [re.compile(r"@(?:ManyToOne|OneToMany|OneToOne|ManyToMany)\b(?:\s*\([^)]*\))?(?:\s*@\w+(?:\s*\([^)]*\))?)*"
                        r"\s*(?:(?:private|protected|public)\s+)?[\w<>, ?.]+?\s+(\w+)\s*[;=]")],  # JPA
    "cs": [re.compile(r"\bpublic\s+virtual\s+[\w<>.,? ]+?\s+(\w+)\s*\{\s*get")],  # EF Core, proxies de chargement paresseux
    "js": [re.compile(r"\.(?:belongsTo|hasOne|hasMany|belongsToMany)\s*\(\s*(\w+)")],  # Sequelize : getters getX()
}
NOT_LAZY = re.compile(r"""lazy\s*=\s*['"](?:joined|selectin|subquery|immediate|raise|raise_on_sql|noload)|FetchType\.EAGER""")
REL_ALIAS = re.compile(r"""\b(?:related_name|backref|as)\s*[=:]\s*(?:(?:\w+\.)?backref\s*\(\s*)?['"](\w+)""")
# objets qui ne sont jamais des entités : request.user, props.items…
NOT_ENTITY = r"(?<![\w$.])(?!(?:request|req|res|response|props|state|info|ctx|context|args|kwargs|options|config|settings)\.)"


def orm_relations(texts):
    """{langage: noms d'accès aux relations paresseuses} : champ, related_name / backref / as. Relations déclarées
    chargées d'avance (lazy="selectin", FetchType.EAGER…) exclues : leur coût est au chargement de la liste."""
    found = {}
    for lang, text in texts:
        for rx in REL_DECL.get(lang, []):
            for m in rx.finditer(text):
                if lang == "java":
                    args = m.group(0)
                else:
                    a = m.end() if lang == "py" else m.start(1)
                    args = text[a:call_end(text, a)]
                if not NOT_LAZY.search(args):
                    found.setdefault(lang, set()).update([m.group(1)] + [x for x in REL_ALIAS.findall(args) if x != "+"])
    return found


# MyBatis : interfaces @Mapper (Java) et namespaces des mappers XML ; chaque méthode → (opération, tables de son SQL)
MB_IFACE = re.compile(r"@Mapper\b(?:\s+@\w+(?:\([^)]*\))?)*\s+(?:public\s+)?interface\s+(\w+)")
MB_NS = re.compile(r'<mapper\s+namespace="([\w.$]+)"')
MB_STMT = re.compile(r'<(select|insert|update|delete)\b[^>]*?\bid="(\w+)"[^>]*>(.*?)</\1>', re.S | re.I)
MB_FRAG = re.compile(r'<sql\b[^>]*?\bid="([\w.]+)"[^>]*>(.*?)</sql>', re.S)
MB_INCLUDE = re.compile(r'<include\s+refid="([\w.]+)"[^>]*?(?:/>|>.*?</include>)', re.S)
MB_ANNOT = re.compile(r'@(Select|Insert|Update|Delete)\s*\(\s*\{?\s*("(?:[^"\\]|\\.)*"(?:\s*[+,]\s*"(?:[^"\\]|\\.)*")*)\s*\}?\s*\)'
                      r'(?:\s*@\w+(?:\([^)]*\))?)*\s*[\w<>\[\],.?\s]+?\s(\w+)\s*\(')
SQL_TABLE = re.compile(r"(?i)\b(from|join|into|update)\s+[`\"\[]?([a-z_]\w*)")


def sql_tables(op, sql):
    """(opération, tables) d'une requête : une lecture lit toutes ses tables ; une écriture écrit sa table cible."""
    found = SQL_TABLE.findall(re.sub(r"<[^>]+>", " ", sql))
    if op == "select":
        return "lecture", list(dict.fromkeys(t for _, t in found))
    return "ecriture", [t for _, t in found[:1]]


def mybatis(texts, xml):
    """{interface: {méthode: (opération, [tables])}} ; texts : [(langage, texte)], xml : [texte des .xml du projet]."""
    out = {}
    for lang, text in texts:
        if lang != "java":
            continue
        ifaces = [m.group(1) for m in MB_IFACE.finditer(text)]
        for n in ifaces:
            out.setdefault(n, {})
        stmts = list(MB_ANNOT.finditer(text))
        iface = ifaces[0] if ifaces else (re.search(r"\binterface\s+(\w+)", text) or [None, None])[1] if stmts else None
        for m in stmts if iface else ():
            sql = "".join(re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(2)))
            out.setdefault(iface, {})[m.group(3)] = sql_tables(m.group(1).lower(), sql)
    docs = [(m.group(1), x) for m, x in ((MB_NS.search(x), x) for x in xml) if m]
    frags = {f"{ns}.{f.group(1)}": f.group(2) for ns, x in docs for f in MB_FRAG.finditer(x)}

    def expand(ns, sql, depth=0):  # <include refid="x"/> : fragment du même mapper, ou namespace.x
        return MB_INCLUDE.sub(lambda m: "" if depth > 5 else expand(ns, frags.get(f"{ns}.{m.group(1)}", frags.get(m.group(1), "")),
                                                                     depth + 1), sql)
    for ns, x in docs:  # namespace = interface Java (transfer.data, qui ne porte que des resultMap, n'en est pas une)
        stmts = {m.group(2): sql_tables(m.group(1).lower(), expand(ns, m.group(3))) for m in MB_STMT.finditer(x)}
        if stmts and ns.split(".")[-1][0].isupper():
            out.setdefault(ns.split(".")[-1], {}).update(stmts)
    return out


def mapper_vars(texts, mappers):
    """{variable: interface} : nom par défaut (tagReadService) et champs, paramètres, variables déclarés avec ce type."""
    names = {n[0].lower() + n[1:]: n for n in mappers}
    if mappers:
        rx = re.compile(rf"\b({'|'.join(map(re.escape, mappers))})\s+(\w+)\s*[;=,)]")
        for lang, text in texts:
            if lang == "java":
                names.update({m.group(2): m.group(1) for m in rx.finditer(text)})
    return names


def mapper_rx(names):
    """Motif « appel d'une méthode d'un mapper MyBatis » (tags.all(, this.articleMapper.link(), ou None."""
    if not names:
        return None
    alt = "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
    return re.compile(rf"(?:(?<=this\.)|(?<![\w$.]))(?:{alt})\.\w+\s*\(")


def lazy_rx(rels, lang):
    """Motif « accès à une relation paresseuse » : o.customer (py, C#), o.getCustomer() (JPA, Sequelize),
    o.comment_set.all() (Django). Ni appel de méthode, ni affectation."""
    names, pats = sorted(rels.get(lang, ()), key=len, reverse=True), []
    cap = [n[0].upper() + n[1:] for n in names]
    if names and lang == "java":
        pats.append(rf"\.get(?:{'|'.join(cap)})\s*\(\s*\)")
    elif names and lang == "js":
        pats.append(rf"\.get(?:{'|'.join(cap)})s?\s*\(")
    elif names:
        pats.append(rf"{NOT_ENTITY}\w+\.(?:{'|'.join(map(re.escape, names))})\b(?!\s*\(|\s*=[^=])")
    if lang == "py":
        pats.append(r"\.\w+_set\.(?:all|filter|exclude|count|first|last|exists|order_by|values\w*|get)\s*\(")
    return re.compile("|".join(pats)) if pats else None


def model_rx(models, lang):
    """Motif « requête via un modèle » pour un langage, ou None : Product.findOne(, Tweet.select(."""
    names = models.get(lang)
    if not names:
        return None
    alt = "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
    inst = ""
    if lang == "py":  # Active Record : article.save() sur une variable nommée comme le modèle (CRUDMixin, Peewee)
        inst = "|(?<![\\w$.])(?:" + "|".join(sorted({n.lower() for n in names}, key=len, reverse=True)) + \
               r")\.(?:save|delete|update|delete_instance)\s*\("
    return re.compile(rf"(?<![\w$])(?:{alt})\.(?:{MODEL_METHODS[lang]})\s*\({inst}")
# Go : méthodes en majuscules (database/sql, sqlx, GORM ; mgo et mongo-driver), donc des motifs à part, partagés avec flows.py
GO_HTTP = r"\bhttp\.(?:Get|Post|Head|PostForm)\s*\(|\.Do\s*\(\s*req\w*\s*\)"
GO_DB = (r"\b(?:\w*[dD][bB]|tx|stmt|conn|\w*[Rr]epo\w*|\w*[Ss]tore)\.(?:Query|QueryRow|Exec|Get|Select|NamedExec|NamedQuery|"
         r"Prepare|Find|First|Create|Save|Delete|Model)(?:Context|x)?\s*\(|"
         r"(?<![Rr]e)(?<!regexp)\.(?:Find|FindId|FindOne|Insert|InsertOne|InsertMany|Update|UpdateId|UpdateOne|UpdateMany|"
         r"Upsert|UpsertId|Remove|RemoveId|RemoveAll|DeleteOne|DeleteMany|Aggregate|Pipe|CountDocuments|ReplaceOne)\s*\(")
COMMON = [
    ("COM-01", "élevé", True, HTTP),
    ("COM-02", "élevé", True, DB),
    ("COM-03", "moyen", True, r"\b(?:Thread\.[sS]leep|time\.sleep|Task\.Delay|asyncio\.sleep|setTimeout|usleep|sleep)\s*\("),
    ("COM-04", "moyen", True, r"\b(?:open|File\.(?:Read|Write|Append|Open)\w*|Files\.(?:read|write|lines|newBuffered)\w*|"
                             r"new\s+(?:FileInputStream|FileOutputStream|FileReader|FileWriter|StreamReader|StreamWriter)|"
                             r"fs\.\w+|readFileSync|writeFileSync|readFile|writeFile|appendFile\w*)\s*\("),
    ("COM-05", "faible", True, r"\b(?:console\.(?:log|debug|info)|print|println|System\.out\.print\w*|Console\.Write\w*|"
                              r"(?:log|logger|_logger|LOG|LOGGER)\.(?:debug|info|trace|log|Log\w+|Debug|Info|Trace))\s*\("),
    ("COM-06", "moyen", False, r"(?i)\bselect\s+\*\s+from\b"),
    ("COM-07", "moyen", False, r"\bFile\.ReadAll(?:Text|Lines|Bytes)(?:Async)?\s*\(|\bFiles\.(?:readAllLines|readAllBytes|readString)\s*\(|"
                              r"\.readlines\s*\(\s*\)|\.read\s*\(\s*\)|\breadFileSync\s*\(|\breadFile\s*\("),
]
RULES = {
    "cs": [
        ("CS-01", "élevé", True, r"\b\w+\s*\+=[^;]*\"|\+=\s*[\w.]+\.ToString\s*\(|\b(\w+)\s*=\s*\1\s*\+[^;]*\""),
        ("CS-02", "élevé", False, r"\bnew\s+HttpClient\s*\("),
        ("CS-03", "moyen", False, r"\.Count\(\)\s*(?:>|!=)\s*0|\.Count\(\)\s*>=\s*1|\.Count\(\)\s*==\s*0"),
        ("CS-04", "moyen", False, r"\.Result\b|\.Wait\(\)|\.GetAwaiter\(\)\.GetResult\(\)"),
        ("CS-05", "moyen", True, r"\bnew\s+Regex\s*\(|\bRegex\.(?:IsMatch|Match|Matches|Replace|Split)\s*\("),
        ("CS-06", "moyen", False, r"\.(?:ToList|ToArray|AsEnumerable)\(\)\s*\.\s*(?:Where|Select|Count|Any|First\w*|OrderBy\w*|Sum|Take|Skip)\b"),
        ("CS-07", "élevé", True, r"(?P<c>[\w.]+)\.(?:Contains|IndexOf|(?:Find|First|FirstOrDefault|Single|SingleOrDefault|Any|Where)(?=\s*\(\s*\(?\w+\)?\s*=>))\s*\("),
        ("CS-08", "moyen", False, r"catch\s*\(\s*(?:FormatException|InvalidCastException|KeyNotFoundException|OverflowException)"),
        ("CS-09", "moyen", False, r"\b(?:ArrayList|Hashtable)\b"),
        ("CS-10", "faible", False, r"\.(?:Log(?:Trace|Debug|Information|Warning|Error)?|Debug|Info|Trace)\s*\(\s*\$\""),
        ("CS-11", "moyen", False, r"\bGC\.Collect\s*\("),
    ],
    "java": [
        ("JAVA-01", "élevé", True, r"\b\w+\s*\+=[^;]*\"|\+=\s*String\.valueOf\s*\(|\b(\w+)\s*=\s*\1\s*\+[^;]*\""),
        ("JAVA-02", "moyen", True, r"\bPattern\.compile\s*\(|\.(?:matches|replaceAll|replaceFirst|split)\s*\("),
        ("JAVA-03", "moyen", False, r"\b(?:Long|Integer|Double|Float)\s+\w+\s*=\s*0[LlDdFf]?\s*;"),
        ("JAVA-04", "faible", False, r"\bnew\s+(?:Vector|Hashtable|StringBuffer)\b"),
        ("JAVA-05", "moyen", False, r"^(?!.*Buffered).*\bnew\s+(?:FileInputStream|FileOutputStream|FileReader|FileWriter)\s*\("),
        ("JAVA-06", "élevé", True, r"(?P<c>[\w.]+)\.(?:contains|indexOf|lastIndexOf)\s*\("),
        ("JAVA-06", "élevé", True, r"\.remove\s*\(\s*0\s*\)"),
        ("JAVA-07", "moyen", False, r"^(?!.*\bstatic\b).*\bnew\s+(?:ObjectMapper|Gson|XmlMapper|SimpleDateFormat|RestTemplate)\s*\(|"
                                   r"JAXBContext\.newInstance|HttpClient\.newHttpClient\s*\(|HttpClients\.create\w*\s*\("),
        ("JAVA-08", "faible", False, r"\b(?:log|logger|LOG|LOGGER)\.(?:trace|debug|info)\s*\(\s*\"[^\"]*\"\s*\+"),
        ("JAVA-09", "élevé", False, r"FetchType\.EAGER"),
        ("JAVA-10", "élevé", False, r"\.findAll\s*\(\s*\)"),
        ("JAVA-11", "moyen", False, r"\bSystem\.gc\s*\("),
    ],
    "py": [
        ("PY-01", "moyen", True, r"\b\w+\s*\+=[^\n]*[\"']|\b\w+\s*\+=\s*str\s*\("),
        ("PY-02", "élevé", True, r"(?:^|\b(?:if|elif|while|and|or|not)\b)(?:(?!\bfor\b)[^#])*?\bin\s+(?P<c>[\w.]+)"),
        ("PY-03", "élevé", False, r"\.iterrows\s*\(|\.itertuples\s*\(|\.apply\s*\([^)]*axis\s*=\s*1"),
        ("PY-04", "élevé", True, r"\b(?:pd\.concat|np\.(?:append|concatenate|vstack|hstack))\s*\("),
        ("PY-05", "faible", False, r"\b(?:sum|min|max|any|all|set|tuple)\s*\(\s*\[[^\]]*\bfor\b"),
        ("PY-06", "faible", False, r"\b(?:log|logger|logging|_logger|LOG)\.(?:debug|info|warning|error|exception|critical)\s*\(\s*f[\"']"),
        ("PY-07", "moyen", False, r"\.pop\s*\(\s*0\s*\)|\.insert\s*\(\s*0\s*,"),
        ("PY-08", "moyen", False, r"\.count\s*\(\s*\)\s*(?:>|>=|!=|==)\s*[01]\b|\blen\s*\(\s*\w+\.objects\.|"
                                  r"\blen\s*\(\s*[\w.]+\.all\s*\(\s*\)\s*\)"),
        ("PY-09", "moyen", True, r"\bdeepcopy\s*\("),
        ("PY-10", "faible", True, r"\bre\.compile\s*\("),
        ("PY-11", "moyen", False, r"\brequests\.(?:get|post|put|patch|delete|head)\s*\("),
        ("PY-12", "élevé", True, r"\b(\w+)\s*=\s*\1\s*\+\s*\["),
    ],
    "js": [
        ("JS-01", "élevé", True, r"^(?!.*\bfor\s+await\b)(?!\s*async\b).*\bawait\b"),
        ("JS-02", "élevé", False, r"\.forEach\s*\(\s*async\b"),
        ("JS-03", "élevé", True, r"(?P<c>[\w.]+)\.(?:includes|indexOf|find|findIndex|some|filter)\s*\("),
        ("JS-04", "moyen", False, r"JSON\.parse\s*\(\s*JSON\.stringify\s*\("),
        ("JS-05", "moyen", False, r"\b(?:readFileSync|writeFileSync|appendFileSync|readdirSync|statSync|existsSync|execSync|spawnSync)\s*\("),
        ("JS-06", "élevé", True, r"\.\.\.\s*(?:acc|accumulator|memo|prev|previous|carry)\b|\b(\w+)\s*=\s*[\[{]\s*\.\.\.\s*\1\b|\b(\w+)\s*=\s*\2\.concat\s*\("),
        ("JS-07", "moyen", True, r"\bnew\s+RegExp\s*\("),
        ("JS-08", "moyen", False, r"\bsetInterval\s*\("),
        ("JS-09", "moyen", False, r"(?:from\s+|require\(\s*)['\"](?:lodash|moment)['\"]"),
    ],
    "go": [  # COMMON vise surtout des noms en minuscules : équivalents Go des règles communes, puis règles GO
        ("COM-01", "élevé", True, GO_HTTP),
        ("COM-02", "élevé", True, GO_DB),
        ("COM-03", "moyen", True, r"\btime\.Sleep\s*\("),
        ("COM-04", "moyen", True, r"\b(?:os\.(?:Open|OpenFile|Create|ReadFile|WriteFile)|ioutil\.(?:ReadFile|WriteFile))\s*\("),
        ("COM-05", "faible", True, r"\b(?:fmt\.Print\w*|log\.Print\w*|\w*[lL]ogger\.(?:Log|Info\w*|Debug\w*|Print\w*))\s*\("),
        ("COM-07", "moyen", False, r"\b(?:io|ioutil)\.ReadAll\s*\(|\b(?:os|ioutil)\.ReadFile\s*\("),
        ("GO-01", "élevé", True, r"\b\w+\s*\+=[^\n]*[\"`]|\b(\w+)\s*=\s*\1\s*\+[^\n]*[\"`]|\+=\s*(?:fmt\.Sprint\w*|strconv\.\w+|string\()"),
        ("GO-02", "moyen", False, r":=\s*regexp\.(?:Must)?Compile(?:POSIX)?\s*\("),  # := : seulement dans une fonction
        ("GO-03", "élevé", False, r":=\s*&?http\.(?:Client|Transport)\s*\{"),
        ("GO-05", "moyen", True, r"^\s*defer\b"),
        ("GO-07", "élevé", True, r"^\s*go\s+(?:func\b|[\w.]+\s*\()"),
        ("GO-08", "moyen", True, r"\bjson\.(?:Marshal|Unmarshal|NewEncoder|NewDecoder)\s*\(|\bfmt\.Sprintf\s*\("),
    ],
}
COMPILED = {lang: [(r, i, loop, re.compile(p)) for r, i, loop, p in COMMON + rules] for lang, rules in RULES.items()}

# noms déclarés comme listes ou tableaux dans le fichier : les motifs à groupe (?P<c>) ne visent qu'eux
LIST_DECL = {
    "py": re.compile(r"\b(\w+)\s*(?::\s*(?:list|List)\b[^=\n]*)?=\s*(?:\[|list\(|sorted\(|[\w.]+\.(?:split|splitlines|readlines)\()"
                     r"|\b(\w+)\s*:\s*(?:list|List)\b"),
    "js": re.compile(r"\b(\w+)\s*(?::\s*[\w<>|\s]*(?:\[\]|Array<[^=]*))?\s*=\s*(?:\[|Array\.from\(|new\s+Array\(|[\w.]+\.(?:map|filter|slice|concat|split)\()"
                     r"|\b(\w+)\??\s*:\s*(?:[\w<>]+\[\]|Array<)"),
    "cs": re.compile(r"\b(?:List|IList|IEnumerable|ICollection|IReadOnlyList|IReadOnlyCollection)<[^>]+>\s+(\w+)|\w+\[\]\s+(\w+)"
                     r"|\b(\w+)\s*=\s*(?:new\s+List<|new\s+\w+\[|[^;]*\.ToList\(\)|[^;]*\.ToArray\(\))"),
    "go": re.compile(r"(?!)"),  # pas de règle à groupe (?P<c>) en Go
    "java": re.compile(r"\b(?:List|ArrayList|LinkedList|Collection)<[^>]*>\s+(\w+)|\w+\[\]\s+(\w+)"
                       r"|\b(\w+)\s*=\s*(?:new\s+(?:ArrayList|LinkedList)|Arrays\.asList|List\.of|[^;]*\.(?:toList\(\)|collect\(Collectors\.toList))"),
}

STR_RE = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|`(?:\\.|[^`\\])*`')


def blank_strings(s):
    """Vide le contenu des chaînes en gardant la longueur (les index restent valables)."""
    return STR_RE.sub(lambda m: m.group(0)[0] + " " * (len(m.group(0)) - 2) + m.group(0)[-1], s)


def strip_brace_comments(line, state):
    """Remplace // et /* */ par des espaces (state["block"] suit les commentaires multi-lignes).
    Renvoie (code, code aux chaînes vidées), de même longueur pour que les index concordent."""
    bare = blank_strings(line)
    out = list(line)
    i = 0
    while i < len(bare):
        if state["block"]:
            j = bare.find("*/", i)
            end = len(bare) if j < 0 else j + 2
            out[i:end] = " " * (end - i)
            if j < 0:
                break
            state["block"] = False
            i = end
            continue
        a, b = bare.find("//", i), bare.find("/*", i)
        if a >= 0 and (b < 0 or a < b):
            out[a:] = " " * (len(out) - a)
            break
        if b < 0:
            break
        out[b:b + 2] = "  "
        state["block"] = True
        i = b + 2
    code = "".join(out)
    return code, blank_strings(code)


def call_end(bare, start, stop=""):
    """Index de la parenthèse fermant l'appel ouvert juste avant start, ou du premier `stop` hors parenthèses
    (fin de ligne si non trouvé)."""
    d = 0
    for i in range(start, len(bare)):
        if d == 0 and bare[i] == stop:
            return i
        if bare[i] in "([{":
            d += 1
        elif bare[i] in ")]}":
            if d == 0:
                return i
            d -= 1
    return len(bare)


def scan_file(path, lang, ctx=0, text=None, models=None, lazy=None):
    """Candidats d'un fichier, avec le pointeur vers leur section de fiche et ctx lignes de code autour."""
    if text is None:
        try:
            text = path.read_text(errors="replace")
        except OSError:
            return []
    lines = text.splitlines()
    hits = scan_lines(lines, path, lang, models, lazy)
    for h in hits:
        h["ref"] = f"references/{REF_FILE[h['rule'].split('-')[0]]}#{h['rule']}"
        if ctx:
            a, b = max(h["line"] - 1 - ctx, 0), min(h["line"] + ctx, len(lines))
            h["context"] = "\n".join(f"{i + 1:>5}{'>' if i + 1 == h['line'] else '|'} {lines[i]}" for i in range(a, b))
    return hits


def _statement(stmts, text, whole=False):
    """Fait avancer la pile d'instructions sur text : « ; » termine une instruction, « { » en ouvre une imbriquée.
    Renvoie l'instruction en cours (ou, avec whole, la nouvelle pile)."""
    stack = list(stmts)
    for ch in text:
        if ch == "{":
            stack.append("")
        elif ch == "}":
            stack = stack[:-1] or [""]
        elif ch == ";":
            stack[-1] = ""
        else:
            stack[-1] += ch
    return stack if whole else stack[-1]


def walk_py_ast(lines, tree):
    """walk() pour Python, d'après l'arbre syntaxique : ce qui s'exécute à chaque tour vient de pyast.loop_regions."""
    regions, skip = pyast.loop_regions(tree, lines), pyast.string_lines(tree)
    for n, line in enumerate(lines, 1):
        if n in skip:
            continue
        bare = blank_strings(line)
        code = line[:bare.index("#")] if "#" in bare else line
        if not code.strip():
            continue
        indent = len(line) - len(line.lstrip())
        spans = sorted((max(a, 0), min(b, len(code))) for a, b in regions.get(n, []) if min(b, len(code)) > a)
        whole = any(a <= indent and b >= len(code.rstrip()) for a, b in spans)
        yield n, code, bool(spans), None if whole or not spans else spans, indent, indent


def walk(lines, lang):
    """Parcours commun aux deux couches. Pour chaque ligne de code (commentaires et docstrings exclus), produit
    (n, code, dans_une_boucle, span, niveau_avant, niveau_après). span : sur l'en-tête d'une boucle, les plages
    [(début, fin)] qui s'exécutent à chaque itération (None : toute la ligne). niveau : indentation (Python) ou profondeur d'accolades (autres langages)."""
    if lang == "py":
        tree = pyast.parse("\n".join(lines))
        if tree is not None:
            yield from walk_py_ast(lines, tree)
            return
        loops, triple = [], None  # repli regex : fichier qui ne se parse pas (Python 2…)
        for n, line in enumerate(lines, 1):
            if triple:
                if triple in line:
                    triple = None
                continue
            for q in ('"""', "'''"):
                if line.count(q) % 2:
                    triple = q
            bare = blank_strings(line)
            code = line[:bare.index("#")] if "#" in bare else line
            if not code.strip() or triple:
                continue
            indent = len(line) - len(line.lstrip())
            while loops and indent <= loops[-1]:
                loops.pop()
            b = blank_strings(code)
            header = PY_LOOP.match(b)
            comp = None if header else PY_COMPREHENSION.search(b)
            span = None
            if loops:
                pass
            elif header:  # for : seul le corps compte (l'itérable n'est évalué qu'une fois) ; while : la condition aussi
                start = call_end(b + ":", header.end(), stop=":") if "for" in header.group(0) else header.end()
                span = [(start, len(code))]
            elif comp:  # [élément for x in itérable if condition] : élément et condition à chaque tour, pas l'itérable
                for_pos = comp.start() + comp.group(0).rfind("for")
                close = call_end(b, comp.end())
                cond = re.search(r"\bif\b", b[comp.end():close])
                span = [(comp.start(), for_pos), (comp.end() + cond.start() if cond else close, close)]
            yield n, code, bool(loops or header or comp), span, indent, indent
            if header:
                loops.append(indent)
        return

    # langages à accolades : une boucle reste active tant que la profondeur dépasse celle de son en-tête
    loops, depth, pending, state = [], 0, False, {"block": False}
    loop_re = LOOP_RE[lang]
    stmts = [""]  # java : texte de l'instruction en cours, par niveau d'accolades (chaîne d'appels sur plusieurs lignes)
    for n, line in enumerate(lines, 1):
        code, bare = strip_brace_comments(line, state)
        if not bare.strip():
            continue
        while loops and depth <= loops[-1] and not pending:
            loops.pop()
        if lang == "java":
            header = next((m for m in loop_re.finditer(bare) if m.group(0).strip(" .(") not in JAVA_AMBIGUOUS
                           or JAVA_STREAM.search(_statement(stmts, bare[:m.start()]))), None)
            stmts = _statement(stmts, bare, whole=True)
        else:
            header = loop_re.search(bare)
        keyword = bool(header) and header.group(0) in ("for", "foreach", "while", "do")
        outer = bool(loops) or pending
        if outer or not header:
            span = None
        elif header.group(0) in ("for", "foreach") and lang != "go" and "(" in bare[header.end():]:
            span = [(call_end(bare, bare.index("(", header.end()) + 1) + 1, len(code))]  # corps après la parenthèse
        else:  # while/do : tout ce qui suit ; méthode (.map…) : seulement le callback, pas le reste de la chaîne
            span = [(header.end(), len(code) if keyword else call_end(bare, header.end()))]
        before = depth
        depth = max(depth + bare.count("{") - bare.count("}"), 0)
        yield n, code, outer or bool(header), span, before, depth
        if header and (keyword or call_end(bare, header.end()) == len(bare)):  # .every(...) fermé sur la ligne : rien ne suit
            loops.append(before)
            tail = bare.rstrip()
            if "{" in bare[header.start():]:
                pending = False
            else:  # corps sans accolades sur la ligne suivante
                pending = not tail.endswith(";") if keyword else not tail.endswith((")", ";"))
        else:
            pending = False


def scan_lines(lines, path, lang, models=None, lazy=None):
    """models : « requête via un modèle ORM du projet » (model_rx), un COM-02 de plus.
    lazy : « accès à une relation paresseuse » (lazy_rx), COM-15."""
    rules = COMPILED[lang] + ([("COM-02", "élevé", True, models)] if models else [])         + ([("COM-15", "élevé", True, lazy)] if lazy else [])
    hits, seen = [], set()
    lists = {name for m in LIST_DECL[lang].finditer("\n".join(lines)) for name in m.groups() if name}

    def matches(rx, text):
        if "c" not in rx.groupindex:
            return rx.search(text)
        return any(m.group("c").split(".")[-1] in lists for m in rx.finditer(text))

    def check(n, code, in_loop, span=None):
        """span : sur la ligne d'en-tête d'une boucle, la partie qui s'exécute à chaque itération."""
        for rule, impact, loop_only, rx in rules:
            if loop_only and not in_loop:
                continue
            text = " ".join(code[a:b] for a, b in span) if loop_only and span else code
            if (n, rule) not in seen and matches(rx, text):
                seen.add((n, rule))
                hits.append({"file": str(path), "line": n, "rule": rule, "impact": impact, "in_loop": in_loop,
                             "text": code.strip()[:160]})

    for n, code, in_loop, span, _, _ in walk(lines, lang):
        check(n, code, in_loop, span)
    if lang == "go":  # GO-06 : rows, err := db.Query(…) sans rows.Close() dans le fichier
        text = "\n".join(lines)
        for m in re.finditer(r"\b(\w+)\s*,\s*\w+\s*:?=\s*[\w.]+\.Query(?:Context|x)?\s*\(", text):
            if not re.search(rf"\b{m.group(1)}\.Close\s*\(", text):
                n = text.count("\n", 0, m.start()) + 1
                hits.append({"file": str(path), "line": n, "rule": "GO-06", "impact": "élevé", "in_loop": False,
                             "text": lines[n - 1].strip()[:160]})
    return hits


def list_dir(p):
    """Fichiers d'un dossier, relatifs : git ls-files (rapide, respecte .gitignore, inclut les fichiers non encore
    ajoutés), sinon parcours du disque. Les dossiers générés ou vendored sont exclus dans les deux cas."""
    r = subprocess.run(["git", "-C", str(p), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                       capture_output=True, text=True, errors="replace")
    if r.returncode == 0:
        files = []
        for f in sorted({f.rstrip("/") for f in r.stdout.split("\0") if f}):
            entry = p / f
            if entry.is_symlink():  # un lien (souvent vers un dossier du même dépôt) : ne pas suivre, risque de boucle
                continue
            if entry.is_dir():  # dépôt imbriqué (clone, worktree, sous-module) : git ne le détaille pas, on y descend
                if (entry / ".git").exists() and f.rsplit("/", 1)[-1] not in SKIP_DIRS:
                    files += [f"{f}/{x}" for x in list_dir(entry)]
            else:
                files.append(f)
    else:
        files = []
        for dirpath, dirnames, filenames in os.walk(p):
            here = Path(dirpath)
            if here != p and (here / ".git").exists():  # dépôt rencontré sous un dossier non-git : listing git
                rel = here.relative_to(p).as_posix()
                files += [f"{rel}/{x}" for x in list_dir(here)]
                dirnames[:] = []
                continue
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
            files += [(here / f).relative_to(p).as_posix() for f in sorted(filenames)]
    # les .sql d'un dossier migrations/ restent : c'est souvent là qu'est le schéma (Prisma, Knex, Rails, Flyway)
    return [f for f in files if not any((d in SKIP_DIRS and not (d == "migrations" and f.endswith(".sql")))
                                        or d.startswith(".") for d in f.split("/")[:-1])]


def stack(roots):
    """Résumé de la stack : langages, frameworks/ORM des manifestes, services des docker-compose."""
    langs, known, services, pkgs = Counter(), set(), set(), set()
    for root, rel in roots:
        if EXT.get(Path(rel).suffix):
            langs[EXT[Path(rel).suffix]] += 1
        if COMPOSE_RE.search(rel) or MANIFEST_RE.search(rel):
            try:
                text = (root / rel).read_text(errors="replace")
            except OSError:
                continue
            if COMPOSE_RE.search(rel):
                services |= {m.split("/")[-1].split(":")[0] for m in re.findall(r"(?m)^\s*image:\s*[\"']?([^\s\"']+)", text)}
            else:
                known |= set(KNOWN_RE.findall(text))
                pkgs.add((root / rel).parent)  # un manifeste = un paquet ou un service : base de la portée « projet »
    return {"languages": dict(langs.most_common()), "frameworks": sorted(known), "compose_services": sorted(services),
            "packages": len(pkgs)}


def iter_files(paths, include_tests, inventory):
    for p in paths:
        p = Path(p).expanduser()
        if p.is_file():
            inventory.append((p.parent, p.name))
            if p.suffix in EXT:
                yield p, EXT[p.suffix]
            continue
        for rel in list_dir(p):
            inventory.append((p, rel))
            if Path(rel).suffix in EXT and not rel.endswith(".min.js") and (include_tests or not TEST_RE.search(rel)):
                yield p / rel, EXT[Path(rel).suffix]


def excerpt(file, line, ctx):
    try:
        lines = Path(file).read_text(errors="replace").splitlines()
    except OSError:
        return ""
    a, b = max(line - 1 - ctx, 0), min(line + ctx, len(lines))
    return "\n".join(f"{i + 1:>5}{'>' if i + 1 == line else '|'} {lines[i]}" for i in range(a, b))


def chain_str(c, short):
    """« fichier:ligne fonction → appelé (fichier:ligne) → … [db] requête » pour l'affichage texte."""
    loop = f"{short(c['loop']['file'])}:{c['loop']['line']} {c['loop']['function']}"
    last = c["path"][-1]
    steps = "".join(f" → {s['function']} ({short(s['file'])}:{s['line']})" for s in c["path"]) if c["call"] else ""
    return f"{loop}{steps}  [{last['io']}] {last['text']}"


def write_batches(out, hits, chains, st, files, size, ctx, xflows=None):
    """Couche 1 : lot-NNN.json (≈ size candidats, un fichier n'est jamais coupé, plus gros impacts d'abord).
    Couche 2 : flux-NNN.json (10 chaînes, avec un extrait de code à chaque étape)."""
    by_file = {}
    for h in hits:  # hits déjà triés : l'ordre d'insertion classe les fichiers
        by_file.setdefault(h["file"], []).append(h)
    lots, cur = [], []
    for hs in by_file.values():
        if cur and len(cur) + len(hs) > size:
            lots.append(cur)
            cur = []
        cur += hs
    if cur:
        lots.append(cur)
    out.mkdir(parents=True, exist_ok=True)
    index, flux_index = [], []
    for i, lot in enumerate(lots, 1):
        name = f"lot-{i:03d}"
        rules = sorted({h["rule"] for h in lot})
        refs = sorted({h["ref"].split("#")[0] for h in lot})
        (out / f"{name}.json").write_text(json.dumps(
            {"lot": name, "rules": rules, "references": refs, "candidates": lot}, indent=1, ensure_ascii=False))
        index.append({"lot": name, "path": str(out / f"{name}.json"), "candidates": len(lot),
                      "files": len({h["file"] for h in lot}), "rules": rules})
    for i in range(0, len(chains), 10):
        name = f"flux-{i // 10 + 1:03d}"
        lot = chains[i:i + 10]
        for c in lot:
            c["loop"]["context"] = excerpt(c["loop"]["file"], c["loop"]["line"], ctx)
            for step in c["path"]:
                step["context"] = excerpt(step["file"], step["line"], ctx)
        (out / f"{name}.json").write_text(json.dumps({"lot": name, "chains": lot}, indent=1, ensure_ascii=False))
        flux_index.append({"lot": name, "path": str(out / f"{name}.json"), "chains": len(lot),
                           "with_entry": sum(bool(c["entries"]) for c in lot)})
    couche3 = None
    if xflows:  # peu de raccords (seuls ceux où un côté boucle) : un seul fichier, établi par l'agent principal
        for l in xflows["links"]:
            l["client"]["context"] = excerpt(l["client"]["file"], l["client"]["line"], ctx)
            l["handler"]["context"] = excerpt(l["handler"]["file"], l["handler"]["line"], ctx)
        couche3 = str(out / "couche3.json")
        Path(couche3).write_text(json.dumps(xflows, indent=1, ensure_ascii=False))
    (out / "index.json").write_text(json.dumps(
        {"stack": st, "files": files, "candidates": len(hits), "chains": len(chains), "lots": index,
         "flux_lots": flux_index, "couche3": couche3}, indent=1, ensure_ascii=False))
    return index, flux_index


def merge(out):
    """Consolidation : faits de la couche 1 (lot-*.faits.json, transversal.faits.json), fiches d'appel de la couche 2
    (flux-*.faits.json), raccords de la couche 3 (couche3.faits.json), constats CI (ci/*.json, contrat green-audit)
    → consolide.json, un constat par problème (doublons L1/L2/L3 fusionnés), questions ouvertes regroupées."""
    index = json.loads((out / "index.json").read_text())
    meta, chains = {}, {}
    for l in index["lots"]:
        for h in json.loads(Path(l["path"]).read_text())["candidates"]:
            meta[(h["file"], h["line"], h["rule"])] = h
    for l in index.get("flux_lots", []):
        for c in json.loads(Path(l["path"]).read_text())["chains"]:
            chains[c["id"]] = c
    facts, fiches, raccords, done, errors = [], [], [], set(), []
    for f in sorted(out.glob("*.faits.json")):
        try:
            d = json.loads(f.read_text())
        except (json.JSONDecodeError, OSError) as e:
            errors.append(f"{f.name} : {e}")
            continue
        done.add(f.name.split(".")[0])
        facts += d.get("candidats", [])
        fiches += d.get("fiches", [])
        raccords += d.get("raccords", [])

    constats, by_chain = [], {}
    for fi in fiches:
        c = chains.get(fi.get("id"), {})
        if fi.get("chaine") != "confirmée":
            continue
        k = {"source": "L2", "flux": fi.get("id"), "rules": c.get("rules", []), "file": c.get("loop", {}).get("file"),
             "line": c.get("loop", {}).get("line"), "function": c.get("loop", {}).get("function"),
             "entries": c.get("entries", []), "fiche": fi, "faits": None, "questions": list(fi.get("questions", []))}
        by_chain[fi.get("id")] = k
        constats.append(k)
    # couche 3 : une chaîne confirmée atteinte à travers les couches (client en boucle, ou route qui boucle)
    links = json.loads(Path(index["couche3"]).read_text())["links"] if index.get("couche3") else []
    xfacts = {r.get("id"): r for r in raccords}
    for l in links:
        rf = xfacts.get(l["id"])
        if rf and rf.get("raccord") != "confirmé":  # raccord écarté à la lecture
            continue
        for cid in l["client_chains"] + l["server_chains"]:
            k = by_chain.get(cid)
            if k:
                k.setdefault("couche3", []).append(l["id"])
                if rf:
                    k.setdefault("raccords", []).append(rf)
                    k["questions"] += [q for q in rf.get("questions", []) if q not in k["questions"]]
                k["nxm"] = k.get("nxm") or bool(l["client_chains"] and l["server_chains"])
                if "L3" not in k["source"]:
                    k["source"] += "+L3"
    for fa in facts:
        if fa.get("motif") != "confirmé":
            continue
        h = meta.get((fa.get("file"), fa.get("line"), fa.get("rule")), {})
        k = by_chain.get(h.get("chain"))
        if k:  # même problème vu par les deux couches : un seul constat
            k["source"] = "L1+L2"
            k["rules"] = sorted(set(k["rules"]) | {fa["rule"]})
            k["faits"] = fa.get("faits")
            k["questions"] += [q for q in fa.get("questions", []) if q not in k["questions"]]
            continue
        constats.append({"source": "L1", "flux": h.get("chain"), "rules": [fa.get("rule")], "file": fa.get("file"),
                         "line": fa.get("line"), "function": h.get("function"), "entries": h.get("flows", []),
                         "impact": h.get("impact"), "faits": fa.get("faits"), "fiche": None,
                         "questions": list(fa.get("questions", []))})
    # faits par dépôt (<audit>/depots/<id>/findings : hygiène, green-ci, green-test-node…), à côté de <audit>/code :
    # checks notés 0/1 ou non vérifiables ; la note est un fait. greenskill.json est produit après le jugement : ignoré.
    n_spec = Counter()
    for f in sorted(out.parent.glob("depots/*/findings/*.json")):
        try:
            d = json.loads(f.read_text())
        except (json.JSONDecodeError, OSError) as e:
            errors.append(f"depots/{f.parent.parent.name}/{f.name} : {e}")
            continue
        if d.get("skill") == "greenskill":
            continue
        for i, ch in enumerate(d.get("checks", [])):
            if ch.get("note") not in (0, 1, "NV"):
                continue
            ev = (ch.get("evidence") or [""])[0]
            m = re.match(r"(.+):(\d+)$", ev)
            source = {"ci": "CI", "tests": "TESTS"}.get(ch.get("domain"), str(ch.get("domain", "?")).upper())
            n_spec[source] += 1
            constats.append({"source": source, "flux": None, "rules": [ch.get("rule")], "file": m.group(1) if m else ev or None,
                             "line": int(m.group(2)) if m else None, "function": None, "entries": [],
                             "impact": {"P1": "élevé", "P2": "moyen"}.get(ch.get("priority"), "faible"),
                             "faits": ch, "fiche": None, "questions": [], "repo": d.get("repo"),
                             "spec_file": str(f), "spec_index": i})
    # flux atteints depuis un point d'entrée d'abord, puis par impact
    constats.sort(key=lambda k: (not k.get("nxm"), not k["entries"], k["source"] == "L1" and IMPACT_ORDER.get(k.get("impact"), 1),
                                 k["file"] or "", k["line"] or 0))
    for i, k in enumerate(constats, 1):
        k["id"] = f"C-{i:03d}"
    questions = {}
    for k in constats:
        for q in dict.fromkeys(k["questions"]):
            questions.setdefault(q, []).append(k["id"])
    (out / "consolide.json").write_text(json.dumps(
        {"constats": constats, "questions": [{"question": q, "constats": ids} for q, ids in questions.items()]},
        indent=1, ensure_ascii=False))

    expected = [l["lot"] for l in index["lots"]] + [l["lot"] for l in index.get("flux_lots", [])]
    missing = [l for l in expected if l not in done]
    ok = Counter(fa["rule"] for fa in facts if fa.get("motif") == "confirmé")
    ko = Counter(fa["rule"] for fa in facts if fa.get("motif") != "confirmé")
    spec = ", ".join(f"{n} {s}" for s, n in sorted(n_spec.items()))
    print(f"{len(constats)} constat(s) consolidé(s)" + (f", dont {spec}" if spec else "") + f" · lots traités {len(done & set(expected))}/{len(expected)}"
          + (f" · manquants : {', '.join(missing)}" if missing else ""))
    for e in errors:
        print(f"Erreur : {e}")
    if ok or ko:
        print("Couche 1, motif confirmé par règle : " + " · ".join(f"{r} {ok[r]}/{ok[r] + ko[r]}" for r in sorted(set(ok) | set(ko))))
    if fiches:
        print(f"Couche 2, chaînes confirmées : {sum(f.get('chaine') == 'confirmée' for f in fiches)}/{len(fiches)}")
    print("\n| # | Source | Règles / flux | Emplacement | Points d'entrée | Faits manquants |\n|---|---|---|---|---|---|")
    for k in constats:
        print(f"| {k['id']} | {k['source']} | {', '.join(filter(None, k['rules'] + [k['flux']] + k.get('couche3', [])))} | "
              f"{k['file']}{':' + str(k['line']) if k['line'] else ''} | {', '.join(k['entries']) or '—'} | {len(k['questions'])} |")
    if questions:
        print("\nQuestions ouvertes (à regrouper pour l'utilisateur) :")
        for q, ids in questions.items():
            print(f"- {q} ({', '.join(ids)})")
    print(f"\n(détail : {out / 'consolide.json'})")


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))  # fonctionne aussi en python3 -I
    from flows import build, map_file, serializers  # import tardif : flows réutilise les briques de ce module
    import schema

    ap = argparse.ArgumentParser(description="pré-détection des structures de code énergivores (couches 1 et 2)")
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--json", action="store_true", help="sortie JSON (pour un agent ou un script)")
    ap.add_argument("--tests", action="store_true", help="inclure tests, docs, exemples et benchmarks (exclus par défaut)")
    ap.add_argument("--max", type=int, default=300, help="nombre maximal de candidats et de chaînes affichés")
    ap.add_argument("--context", type=int, default=3, help="lignes de code autour de chaque candidat (JSON et lots)")
    ap.add_argument("--batch", metavar="DOSSIER", help="écrit les candidats et les chaînes en lots ; « auto » = dossier temporaire")
    ap.add_argument("--lot", type=int, default=30, help="taille visée d'un lot de candidats (défaut 30)")
    ap.add_argument("--merge", metavar="DOSSIER", help="consolide les faits et fiches d'appel des lots traités")
    ap.add_argument("--connecteur", metavar="FICHIER",
                    help="écrit l'inventaire des fins de flux en base (JSON pour un autre skill), hors de la cible")
    ap.add_argument("--projet", action="store_true",
                    help="portée projet complet : ajoute la couche 3 (appels HTTP clients raccordés aux routes serveur)")
    a = ap.parse_args()
    if a.merge:
        return merge(Path(a.merge).expanduser())
    if not a.paths:
        ap.error("indiquer au moins un fichier ou dossier")
    for p in [a.connecteur] if a.connecteur else []:
        cp = Path(p).expanduser().resolve()
        if any(Path(t).expanduser().resolve() in cp.parents for t in a.paths):
            sys.exit(f"--connecteur ({cp}) est dans la cible : choisir un fichier hors du code analysé.")
    out = None
    if a.batch:
        out = Path(tempfile.mkdtemp(prefix="greenskill-") if a.batch == "auto" else a.batch).expanduser().resolve()
        for p in a.paths:
            rp = Path(p).expanduser().resolve()
            if out == rp or rp in out.parents:
                sys.exit(f"--batch ({out}) est dans la cible {rp} : choisir un dossier hors du code analysé (ou « auto »).")

    hits, files, inventory, copies, skipped, funcs, refs, todo = [], 0, [], {}, 0, [], [], []
    ctx = a.context if (a.json or a.batch) else 0
    for path, lang in iter_files(a.paths, a.tests, inventory):
        files += 1
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        if vendored(text):
            skipped += 1
            continue
        digest = hashlib.sha1(text.encode()).hexdigest()
        if digest in copies:  # fichier identique déjà analysé : on note la copie, on ne le réanalyse pas
            copies[digest].append(str(path))
            continue
        copies[digest] = []
        todo.append((path, lang, text, copies[digest]))
    # 2e passe : les modèles ORM déclarés n'importe où dans le projet font de Product.findOne( une requête
    src = [(lang, text) for _, lang, text, _ in todo]
    models, rels, targets = orm_models(src), orm_relations(src), relation_targets(src)
    for m in models.get("py", ()):  # variable nommée comme le modèle (article.save()) → entité Article
        targets.setdefault(m.lower(), m)
    rx = {lang: model_rx(models, lang) for lang in models}
    xml = [t for root, f in inventory if f.endswith(".xml") and (a.tests or not TEST_RE.search(f))
           and "<mapper" in (t := (Path(root) / f).read_text(errors="replace"))]
    mappers = mybatis(src, xml)
    mvars = mapper_vars(src, mappers)
    mrx = mapper_rx(mvars)
    if mrx:  # appels des mappers MyBatis : des requêtes, en plus des modèles ORM
        rx["java"] = re.compile("|".join(p.pattern for p in (rx.get("java"), mrx) if p))
    lz = {lang: lazy_rx(rels, lang) for lang in set(EXT.values())}
    for path, lang, text, dup in todo:
        found = scan_file(path, lang, ctx, text, rx.get(lang), lz[lang])
        for h in found:
            h["copies"] = dup  # même liste : se remplit si des copies suivent
        hits += found
        f, r = map_file(path, lang, text.splitlines(), rx.get(lang), lz[lang], targets if lang == "py" else None)
        for io in (io for fn in f for io in fn["io"] if lang == "java" and mappers and io["kind"] == "db"):
            sql = next((mappers[mvars[v]][m] for v, m in re.findall(r"(\w+)\.(\w+)\s*\(", io["text"])
                        if v in mvars and m in mappers[mvars[v]]), None)
            if sql:  # tables lues dans le SQL du mapper, pour le connecteur
                io["operation"], io["entities"] = sql
        funcs += f
        refs += r
    # schéma et SQL : index manquants (COM-17), pagination sans ordre (COM-19)
    for h in schema.hits(inventory, [(p, lang, t) for p, lang, t, _ in todo], a.tests, TEST_RE):
        h["copies"] = []
        if ctx:
            h["context"] = excerpt(h["file"], h["line"], ctx)
        hits.append(h)

    # couche 2a : chaînes candidates ; chaque candidat local est rattaché à sa fonction et à ses points d'entrée
    st = stack(inventory)
    st["ci"] = sorted({ci for p in a.paths for ci, marker in (("github-actions", ".github/workflows"), ("gitlab-ci", ".gitlab-ci.yml"),
                                                           ("azure-pipelines", "azure-pipelines.yml"), ("jenkins", "Jenkinsfile"),
                                                           ("circleci", ".circleci/config.yml"), ("travis", ".travis.yml"),
                                                           ("bitbucket-pipelines", "bitbucket-pipelines.yml"))
                       if (Path(p).expanduser() / marker).exists()})
    st["tests_js"] = sum(1 for _, f in inventory if EXT.get(Path(f).suffix) == "js" and TEST_RE.search(f))  # → green-test-node
    st["orm_models"], st["orm_relations"] = sum(map(len, models.values())), sum(map(len, rels.values()))
    st["mybatis_mappers"] = len(mappers)
    # couche 3 : seulement en portée projet, et s'il y a plusieurs paquets ou services entre lesquels circuler
    tiers = a.projet and (st["packages"] >= 2 or bool(st["compose_services"]))
    ser = serializers([(path, text) for path, lang, text, _ in todo if lang == "py"])
    chains, locate, xflows = build(funcs, refs, tiers, ser, rels.get("py", ()))
    if a.connecteur:  # fins de flux en base, pour un autre skill
        from connecteur import inventory as db_inventory, write as write_connecteur
        print(write_connecteur(Path(a.connecteur).expanduser(), db_inventory(a.paths, funcs, chains, locate, inventory)),
              file=sys.stderr if a.json else sys.stdout)
    direct = {(c["loop"]["file"], c["loop"]["line"]): c for c in chains if c["call"] is None}
    for c in chains:
        c["rules"] = []
    for h in hits:
        h["function"], h["flows"] = locate(h["file"], h["line"])
        c = direct.get((h["file"], h["line"]))
        if c:
            h["chain"] = c["id"]
            c["rules"].append(h["rule"])
    hits.sort(key=lambda h: (IMPACT_ORDER[h["impact"]], not h["flows"], not h["in_loop"], h["file"], h["line"]))
    n_copies = sum(len(v) for v in copies.values())
    n_entry = sum(bool(c["entries"]) for c in chains)
    n_inter = sum(c["call"] is not None for c in chains)
    summary = (f"{files} fichier(s), dont {n_copies} copie(s) identique(s) et {skipped} tiers/minifié(s) ignorés · "
               f"couche 1 : {len(hits)} candidat(s) · couche 2 : {len(chains)} chaîne(s) "
               f"({n_entry} depuis un point d'entrée, {n_inter} inter-fonctions)")
    if xflows:
        xs = xflows["stats"]
        n_amp = sum(bool(l["client_chains"] and l["server_chains"]) for l in xflows["links"])
        summary += (f" · couche 3 : {len(xflows['links'])} raccord(s) à risque, dont {n_amp} N×M "
                    f"({xs['linked']}/{xs['http_calls']} appels HTTP raccordés, {xs['built_url']} URL reconstruites, "
                    f"{xs['no_literal_url']} sans URL lisible, {xs['no_route']} sans route trouvée ; "
                    f"{xs['messages_linked']}/{xs['messages']} envois de messages raccordés)")
    elif a.projet:
        summary += " · couche 3 : non lancée, un seul paquet et aucun service docker-compose"

    stack_line = ("Stack : " + " · ".join(f"{l} {n}" for l, n in st["languages"].items())
                  + f" | paquets : {st['packages']}" + (f" | modèles ORM : {st['orm_models']}" if st["orm_models"] else "")
                  + (f" | mappers MyBatis : {st['mybatis_mappers']}" if st["mybatis_mappers"] else "")
                  + (f" | relations paresseuses : {st['orm_relations']}" if st["orm_relations"] else "")
                  + (f" | CI : {', '.join(st['ci'])}" if st["ci"] else "")
                  + (f" | tests JS : {st['tests_js']}" if st["tests_js"] else "")
                  + (f" | frameworks/ORM : {', '.join(st['frameworks'])}" if st["frameworks"] else "")
                  + (f" | services : {', '.join(st['compose_services'])}" if st["compose_services"] else ""))
    if out:
        index, flux_index = write_batches(out, hits, chains, st, files, a.lot, a.context, xflows)
        print(stack_line)
        print(f"{summary} → {out}")
        if xflows:
            print(f"  couche3.json : {len(xflows['links'])} raccord(s) entre couches")
        for l in index:
            print(f"  {l['lot']} : {l['candidates']} candidats, {l['files']} fichier(s), règles {', '.join(l['rules'])}")
        for l in flux_index:
            print(f"  {l['lot']} : {l['chains']} chaînes, dont {l['with_entry']} depuis un point d'entrée")
        return
    if a.json:
        json.dump({"stack": st, "files": files, "identical_copies": n_copies, "vendored_skipped": skipped,
                   "candidates": len(hits), "results": hits[:a.max], "chains": chains[:a.max],
                   "xflows": xflows},
                  sys.stdout, indent=1, ensure_ascii=False)
        print()
        return
    roots = [str(Path(p).expanduser().resolve()) for p in a.paths]
    root = os.path.commonpath(roots) if roots else ""
    root = root if Path(root).is_dir() else str(Path(root).parent)

    def short(f):
        return os.path.relpath(f, root)

    by_rule = Counter(h["rule"] for h in hits)
    print(stack_line)
    print(summary)
    print("\n## Couche 1 — usages de la stack  (" + " ".join(f"{r}×{n}" for r, n in sorted(by_rule.items())) + ")")
    for h in hits[:a.max]:
        dup = f"  (+{len(h['copies'])} copie(s))" if h["copies"] else ""
        ent = f"  [{', '.join(h['flows'])}]" if h["flows"] else ""
        print(f"{short(h['file'])}:{h['line']}  {h['rule']}  {h['impact']}{'  [boucle]' if h['in_loop'] else ''}{ent}{dup}  {h['text']}")
    if len(hits) > a.max:
        print(f"… {len(hits) - a.max} autres (--max pour tout voir, --json pour un traitement automatique)")
    print("\n## Couche 2 — flux : boucle → appel → … → I/O")
    for c in chains[:a.max]:
        print(f"{c['id']}  [{', '.join(c['entries']) or 'entrée non identifiée'}]{'  (nom ambigu)' if c['ambiguous'] else ''}"
              f"{'  (implicite : ' + c['implicit'] + ')' if c.get('implicit') else ''}"
              f"  {chain_str(c, short)}")
    if len(chains) > a.max:
        print(f"… {len(chains) - a.max} autres chaînes")
    if xflows:
        print("\n## Couche 3 — flux entre couches : appel client → route → I/O serveur")
        for l in xflows["links"][:a.max]:
            cl, h = l["client"], l["handler"]
            sides = " · ".join(filter(None, [f"client {', '.join(l['client_chains'])}" if l["client_chains"] else "",
                                             f"serveur {', '.join(l['server_chains'])}" if l["server_chains"] else ""]))
            print(f"{l['id']}  [{l['budget']}]{'  (route ambiguë)' if l['ambiguous'] else ''}  "
                  f"{short(cl['file'])}:{cl['line']} {cl['function']} → {l['route']} ({short(h['file'])}:{h['line']} {h['function']})"
                  f"  · {sides}")


if __name__ == "__main__":
    main()
