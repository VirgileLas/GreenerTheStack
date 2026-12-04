"""greenskill · connecteur : inventaire des fins de flux en base, destiné à un autre skill (Python stdlib, lecture seule).

Ce n'est PAS une analyse de la base. On liste où le code atteint la base : quelle entité, en lecture ou en écriture,
depuis quels points d'entrée, en boucle ou non, dans quel service (paquet) et vers quelle base. Les champs « metier »
et « agregat » sont laissés vides : l'agent les remplit (SKILL.md, étape 7b).
Aucun secret n'est recopié : d'une URL de connexion, on ne garde que le type, l'hôte et le nom de la base.
"""
import json
import os
import re
from collections import defaultdict
from pathlib import Path

from flows import package_root

FORMAT = "greenskill.db-connecteur/1"

# entité visée par une ligne d'I/O : premier motif qui répond (groupe 1)
SQL = re.compile(r"(?i)[\"'`]\s*(?:SELECT|INSERT|UPDATE|DELETE)\b.*?\b(?:FROM|INTO|UPDATE)\s+[`\"\[]?(\w+)")
ENTITY = [re.compile(p) for p in (
    r"\bprisma\.(\w+)\.",                                   # prisma.order.findMany
    r"\b(\w+)\.objects\b",                                  # Order.objects.filter
    r"\.collection\(\s*['\"`](\w+)",                        # db.collection('orders')
    r"\b\w*(?:[cC]ontext|[cC]tx|[dD]b)\.([A-Z]\w*)\.",      # _ctx.Orders.Where
    r"\b(\w+?)(?:Repository|Repo|Dao|DAO|Mapper)\b",        # orderRepository.find
    r"\b(\w+?)Model\.",                                     # this.orderModel.find
    r"(?<![\w$.])([A-Z]\w*)\.query\.",                      # Article.query.filter_by (Flask-SQLAlchemy)
    r"\.(?:query|select|get|find|merge|delete)\(\s*([A-Z]\w*)(?:\.class)?\s*[,)]",  # session.query(Order), em.find(Order.class
    r"(?<![\w$.])([A-Z]\w*)\.\w+\s*\(",                     # Order.findOne (modèle du projet)
)]
REL_WRITE = re.compile(r"\.(?:append|extend|remove|add|discard|clear)\s*\(")  # écriture d'une relation (association)
WRITE = re.compile(r"(?i)\b(?:insert|update|delete|save|create|upsert|bulk|destroy|remove|add|persist|merge|"
                   r"execute_?update|increment|decrement)\w*\s*\(|[\"'`]\s*(?:INSERT|UPDATE|DELETE)\s")

# bases : URL de connexion (sans identifiants), Prisma, Django, chaîne .NET, variable d'environnement, image docker
URL = re.compile(r"(?i)\b(?:jdbc:)?(postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|sqlserver|mssql|sqlite|oracle)"
                 r"://(?:[^@/\s'\"]*@)?([^/\s'\"?;:,]*)(?::\d+)?(?:/([\w-]+)|;databaseName=([\w-]+))?")
PRISMA = re.compile(r"provider\s*=\s*\"(postgresql|mysql|mongodb|sqlserver|sqlite|cockroachdb)\"")
DJANGO = re.compile(r"ENGINE['\"]\s*:\s*['\"][\w.]*backends\.(\w+)['\"][^}]*?NAME['\"]\s*:\s*['\"]([\w-]+)", re.S)
DOTNET = re.compile(r"(?i)\b(Host|Server|Data Source)\s*=[^;\"]*;[^\"]*?\b(?:Database|Initial Catalog)\s*=\s*([\w-]+)")
ENV_VAR = re.compile(r"\b(\w*(?:DATABASE|DB|MONGO|POSTGRES|MYSQL|SQL)\w*_(?:URL|URI|HOST|NAME|DSN))\b")
CONFIG = re.compile(r"(?:^|/)(?:\.env[\w.-]*|application[\w-]*\.(?:ya?ml|properties)|appsettings[\w.-]*\.json|schema\.prisma|"
                    r"ormconfig[\w.-]*|knexfile[\w.-]*|settings\.py|data-?source[\w.-]*)$")
COMPOSE = re.compile(r"(?:^|/)(?:docker-)?compose[\w.-]*\.ya?ml$")
IMAGES = {"postgis": "postgres", "postgres": "postgres", "mariadb": "mysql", "mysql": "mysql", "mongo": "mongodb",
          "redis": "redis", "mssql": "sqlserver", "oracle": "oracle", "cassandra": "cassandra", "neo4j": "neo4j",
          "elasticsearch": "elasticsearch", "dynamodb": "dynamodb", "couchdb": "couchdb"}
DEPS = {"postgres": r"\"pg\"|psycopg|Npgsql|postgresql|asyncpg", "mysql": r"mysql2?\b|pymysql|mysqlclient|MySql",
        "mongodb": r"mongoose|\"mongodb\"|pymongo|motor|MongoDB\.Driver|mongodb-driver",
        "sqlserver": r"EntityFrameworkCore\.SqlServer|mssql-jdbc|\"mssql\"|tedious", "sqlite": r"sqlite"}
TYPE = {"postgresql": "postgres", "postgresql_psycopg2": "postgres", "mariadb": "mysql", "mongodb+srv": "mongodb",
        "mssql": "sqlserver", "sqlite3": "sqlite"}


def kind(t):
    t = t.lower()
    return TYPE.get(t, t)


def entity(text):
    """Nom de l'entité (table, collection, modèle) visée par une ligne d'I/O, ou None."""
    m = SQL.search(text)
    if m:
        return m.group(1)
    for rx in ENTITY:
        m = rx.search(text)
        if m and len(m.group(1)) > 1:
            return m.group(1)[0].upper() + m.group(1)[1:]  # orderRepository, orderModel → Order
    return None


def bases_in(text, where):
    """Bases déclarées dans un fichier de configuration, sans identifiants."""
    out = []
    for m in URL.finditer(text):
        out.append({"type": kind(m.group(1)), "hote": m.group(2) or None, "nom": m.group(3) or m.group(4), "source": where})
    for m in PRISMA.finditer(text):
        out.append({"type": kind(m.group(1)), "hote": None, "nom": None, "source": where})
    for m in DJANGO.finditer(text):
        out.append({"type": kind(m.group(1)), "hote": None, "nom": m.group(2), "source": where})
    for m in DOTNET.finditer(text):
        out.append({"type": "postgres" if m.group(1).lower() == "host" else "sqlserver", "hote": None,
                    "nom": m.group(2), "source": where})
    if not out:  # base passée par variable d'environnement : on donne le nom de la variable, jamais sa valeur
        out = [{"type": None, "hote": None, "nom": None, "variable": v, "source": where}
               for v in dict.fromkeys(ENV_VAR.findall(text))]
    return out


def compose(text, where):
    """docker-compose lu ligne à ligne : {dossier de build: [bases de son environnement]} et services de base."""
    services, build, found, dbs, indent, cur = False, {}, defaultdict(list), [], None, None
    for line in text.splitlines():
        if re.match(r"^services\s*:", line):
            services = True
            continue
        if services and re.match(r"^\S", line):
            services = False
        m = re.match(r"^(\s+)([\w.-]+)\s*:\s*$", line) if services else None
        if m and (indent is None or len(m.group(1)) == indent):
            indent, cur = len(m.group(1)), m.group(2)
            continue
        if not cur:
            continue
        b = re.search(r"\b(?:build|context)\s*:\s*['\"]?([./\w-]+)", line)
        if b:
            build[cur] = b.group(1)
        img = re.search(r"\bimage\s*:\s*['\"]?([\w./:-]+)", line)
        if img:
            t = next((v for k, v in IMAGES.items() if k in img.group(1).split("/")[-1]), None)
            if t:
                dbs.append({"type": t, "service_compose": cur, "source": where})
        found[cur] += bases_in(line, where) if URL.search(line) else []
    return {build[s]: found[s] for s in found if s in build and found[s]}, dbs


def inventory(paths, funcs, chains, locate, files):
    """Inventaire des fins de flux en base. files : [(racine, chemin relatif)] de tous les fichiers de la cible."""
    roots = [str(Path(p).expanduser().resolve()) for p in paths]
    top = os.path.commonpath(roots) if roots else ""
    top = top if Path(top).is_dir() else str(Path(top).parent)

    def rel(p):
        return os.path.relpath(str(Path(p).resolve()), top)  # resolve : /var → /private/var sous macOS

    services = {}

    def service(path):
        r = package_root(str(Path(path).resolve()))
        sid = rel(r) if not rel(r).startswith("..") else "."  # pas de manifeste dans la cible : un seul service
        return services.setdefault(sid, {"id": sid, "bases": [], "entites": 0, "acces_non_attribues": []})

    # bases de chaque service : configuration du paquet, docker-compose, puis dépendances en dernier recours
    compose_dbs = []
    for root, f in files:
        full = Path(root) / f
        if not (CONFIG.search(f) or COMPOSE.search(f)):
            continue
        try:
            text = full.read_text(errors="replace")
        except OSError:
            continue
        if COMPOSE.search(f):
            by_build, dbs = compose(text, rel(full))
            compose_dbs += dbs
            for b, found in by_build.items():
                service(full.parent / b / "x")["bases"] += found
        else:
            service(full)["bases"] += bases_in(text, rel(full))

    by_site = defaultdict(list)  # I/O BDD atteinte par une chaîne (boucle en amont)
    for c in chains:
        last = c["path"][-1]
        if last["io"] == "db":
            by_site[(last["file"], last["line"])].append(c["id"])

    entities = {}
    for f in funcs:
        for io in f["io"]:
            if io["kind"] != "db":
                continue
            s = service(f["file"])
            fn, entries = locate(f["file"], io["line"])
            site = by_site.get((f["file"], io["line"]), [])
            acc = {"fichier": rel(f["file"]), "ligne": io["line"], "fonction": fn,
                   "operation": io.get("operation") or
                   ("ecriture" if (REL_WRITE if io.get("lazy") else WRITE).search(io["text"]) else "lecture"),
                   "en_boucle": io["in_loop"] or bool(site), "chaines": site, "points_entree": entries, "texte": io["text"]}
            names = io.get("entities") or [io.get("entity") or entity(io["text"])]  # mapper MyBatis : tables de son SQL
            if not names[0]:
                s["acces_non_attribues"].append(acc)
                continue
            for name in names:
                key = name.lower().replace("_", "")
                key = key[:-1] if len(key) > 3 and key.endswith("s") else key  # Orders, orders, Order, article_favorites, ArticleFavorite : une entité
                e = entities.setdefault((s["id"], key), {"entite": name, "service": s["id"], "noms_vus": [], "acces": []})
                if name[0].isupper() and not e["entite"][0].isupper():
                    e["entite"] = name  # nom de modèle plutôt que nom de table
                if name not in e["noms_vus"]:
                    e["noms_vus"].append(name)
                e["acces"].append(acc)

    # dépendances, si aucune configuration n'a donné de base
    for root, f in files:
        if Path(f).name in ("package.json", "pom.xml", "build.gradle", "requirements.txt", "pyproject.toml") or f.endswith(".csproj"):
            sid = rel(package_root(str((Path(root) / f).resolve())))
            if sid in services and not services[sid]["bases"]:
                text = (Path(root) / f).read_text(errors="replace")
                services[sid]["bases"] = [{"type": t, "hote": None, "nom": None, "source": f"dépendance ({rel(Path(root) / f)})"}
                                        for t, rx in DEPS.items() if re.search(rx, text)]

    for s in services.values():  # une base par (type, hôte, nom), première source gardée
        seen, uniq = set(), []
        for b in s["bases"]:
            k = (b.get("type"), b.get("hote"), b.get("nom"), b.get("variable"))
            if k not in seen:
                seen.add(k)
                uniq.append(b)
        s["bases"] = uniq

    out, co = [], defaultdict(lambda: {"lues": set(), "ecrites": set()})
    names = defaultdict(set)
    for (sid, _), e in entities.items():
        names[e["entite"].lower()].add(sid)
    for (sid, _), e in sorted(entities.items(), key=lambda kv: (kv[0][0], kv[1]["entite"].lower())):
        acc = e["acces"]
        entries = list(dict.fromkeys(x for a in acc for x in a["points_entree"]))
        for a in acc:
            for x in a["points_entree"]:
                co[(sid, x)]["ecrites" if a["operation"] == "ecriture" else "lues"].add(e["entite"])
        bases = [b for b in services[sid]["bases"] if b.get("type") != "redis"]  # redis : cache, pas le stockage
        out.append({**e, "lectures": sum(a["operation"] == "lecture" for a in acc),
                    "ecritures": sum(a["operation"] == "ecriture" for a in acc),
                    "en_boucle": any(a["en_boucle"] for a in acc),
                    "chaines": list(dict.fromkeys(c for a in acc for c in a["chaines"])), "points_entree": entries,
                    "base": bases[0] if len(bases) == 1 else None,
                    "aussi_dans": sorted(names[e["entite"].lower()] - {sid}),
                    "metier": None, "agregat": None, "agregat_raison": None})
        services[sid]["entites"] += 1

    shared = defaultdict(set)
    for s in services.values():
        for b in s["bases"]:
            if b.get("nom") and s["entites"]:
                shared[(b["type"], b.get("hote"), b["nom"])].add(s["id"])
    return {
        "format": FORMAT,
        "cible": top,
        "services": sorted((s for s in services.values() if s["entites"] or s["acces_non_attribues"] or s["bases"]),
                           key=lambda s: s["id"]),
        "bases_docker_compose": compose_dbs,
        "bases_partagees": [{"base": {"type": t, "hote": h, "nom": n}, "services": sorted(ids)}
                            for (t, h, n), ids in shared.items() if len(ids) > 1],
        "entites": out,
        "co_acces": [{"service": sid, "point_entree": x, "lues": sorted(v["lues"] - v["ecrites"]),
                      "ecrites": sorted(v["ecrites"])}
                     for (sid, x), v in sorted(co.items()) if len(v["lues"] | v["ecrites"]) > 1],
    }


def write(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)  # <out> pas encore créé quand --batch écrit au même endroit
    Path(path).write_text(json.dumps(data, indent=1, ensure_ascii=False))
    n_na = sum(len(s["acces_non_attribues"]) for s in data["services"])
    return (f"connecteur BDD : {len(data['entites'])} entité(s), {len(data['services'])} service(s), "
            f"{len(data['bases_partagees'])} base(s) partagée(s), {n_na} accès non attribué(s) → {path}")
