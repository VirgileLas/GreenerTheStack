"""greenskill · flows : couche 2a, cartographie des flux (Python stdlib, lecture seule).

Repère les points d'entrée (routes HTTP, crons, consommateurs de files, résolveurs GraphQL…), les fonctions, leurs
appels (dans une boucle ou non) et leurs I/O (BDD, HTTP), puis en tire des CHAÎNES CANDIDATES :
    entrée → … → fonction contenant une boucle → appel → … → I/O
Ce sont des pistes : la résolution des appels se fait par nom, sans types. L'IA lit chaque chaîne en entier
et remplit sa fiche d'appel (couche 2b) avant tout jugement.
"""
import re
from collections import defaultdict, deque
from pathlib import Path

from detect import DB, GO_DB, GO_HTTP, HTTP, blank_strings, call_end, py_classes, walk

PARAMS = r"\((?:[^()]|\([^()]*\))*\)"  # liste de paramètres, un niveau de parenthèses imbriquées
DEF = {
    "py": re.compile(r"^\s*(?:async\s+)?def\s+(\w+)\s*\("),
    "js": re.compile(r"\bfunction\s*\*?\s*(\w+)\s*\(|\b(\w+)\s*(?::\s*[\w.<>\[\]|, ]+?\s*)?[:=]\s*(?:async\s*)?"
                     r"(?:(?:useCallback|useMemo|React\.memo|memo|forwardRef)\s*\(\s*(?:async\s*)?)?"
                     r"(?:function\b|" + PARAMS + r"\s*(?::\s*[^=;{]+)?=>|\w+\s*=>)"
                     r"|^\s*(?:(?:public|private|protected|static|async|readonly|override)\s+)*"
                     r"(?!(?:if|for|while|switch|catch|return|function|await|new|else|do|try)\b)(\w+)\s*" + PARAMS + r"\s*(?::\s*[^{;=]+)?\{\s*$"),
}
DEF["java"] = DEF["cs"] = re.compile(
    r"^\s*(?:\[[^\]]*\]\s*)*(?:(?:public|private|protected|internal|static|final|abstract|synchronized|async|override|"
    r"virtual|sealed|default|partial|unsafe|extern)\s+)*(?:<[^>]+>\s+)?"
    r"(?!(?:if|for|foreach|while|switch|catch|using|lock|return|new|else|try|throw|await|var|yield|case)\b)"
    r"[\w.]+(?:<[^()]*?>)?(?:\[\])*\??\s+(\w+)\s*\(")
DEF["go"] = re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?(\w+)\s*(?:\[[^\]]*\])?\s*\(")  # fonction ou méthode (récepteur)
CLASS = re.compile(r"\bclass\s+\w+")
# annotation, décorateur ou attribut placé juste avant une fonction : (motif, verbe HTTP ?)
ENTRY_DECO = {
    "js": [(re.compile(r"@(Get|Post|Put|Patch|Delete|All)\s*\(\s*(?:['\"`]([^'\"`]*)['\"`])?"), True),
           (re.compile(r"@(Cron|Interval|Timeout|EventPattern|MessagePattern|Process|OnEvent|SubscribeMessage|Query|Mutation|ResolveField)\b"), False)],
    "java": [(re.compile(r"@(Get|Post|Put|Patch|Delete|Request)Mapping\b(?:\s*\(\s*(?:(?:value|path)\s*=\s*)?\{?\s*\"([^\"]*)\")?"), True),
             (re.compile(r"@(Scheduled|KafkaListener|RabbitListener|JmsListener|EventListener|StreamListener|SqsListener|SchemaMapping)\b"), False)],
    "cs": [(re.compile(r"\[Http(Get|Post|Put|Patch|Delete)(?:\s*\(\s*\"([^\"]*)\")?"), True)],
    "py": [(re.compile(r"@\w+(?:\.\w+)*\.(get|post|put|patch|delete|route|api_route|websocket)\s*\(\s*(?:[rf]?['\"]([^'\"]*)['\"])?"), True),
           (re.compile(r"@(?:\w+\.)?(shared_task|task|periodic_task|receiver|api_view)\b"), False)],
}
# route déclarée par un appel : gestionnaire nommé (dernier argument) ou lambda en ligne
ENTRY_INLINE = {
    "js": re.compile(r"\b(?:app|router|\w*[Rr]outer|server|fastify)\.(get|post|put|patch|delete|all)\s*\(\s*['\"`]([^'\"`]+)['\"`]"),
    "cs": re.compile(r"\.Map(Get|Post|Put|Patch|Delete)\s*\(\s*\"([^\"]*)\""),
    "py": re.compile(r"\b(?:path|re_path|url)\s*\(\s*r?['\"]([^'\"]*)['\"]\s*,\s*([\w.]+)"),
    # Go : gin, echo, chi (r.GET("/x", h)), net/http et gorilla (HandleFunc("/x", h)), go-kit + gorilla (Methods("GET").Path("/x"))
    "go": [re.compile(r"\.(GET|POST|PUT|PATCH|DELETE|Get|Post|Put|Patch|Delete|Handle|HandleFunc)\s*\(\s*\"([^\"]+)\""),
           re.compile(r"\.Methods\s*\(\s*\"(\w+)\"[^)]*\)\s*\.(?:Path|PathPrefix)\s*\(\s*\"([^\"]+)\"")],
}
PREFIX = re.compile(r"@Controller\s*\(\s*['\"`]([^'\"`]*)|\[Route\(\s*\"([^\"]*)\"\s*\)\]")
ENTRY_NAMES = {"cs": {"ExecuteAsync": "service d'arrière-plan", "Consume": "consommateur de messages", "Handle": "handler"},
               "py": {"mutate": "mutation GraphQL", "perform_mutation": "mutation GraphQL"}}
CALL = re.compile(r"(?<![\w$])(new\s+)?([A-Za-z_]\w*)\s*\(")
KEYWORDS = {"if", "for", "foreach", "while", "switch", "catch", "return", "function", "typeof", "sizeof", "await",
            "async", "using", "lock", "elif", "def", "class", "print", "super", "this", "base", "yield", "assert",
            "not", "and", "or", "in", "is", "lambda", "with", "except", "del", "nameof", "default", "synchronized",
            "throw", "new", "else", "do", "try", "constructor"}
# producteur de messages (RabbitMQ, Kafka, SQS/SNS, AMQP Go, Celery) : une I/O « msg », raccordée au consommateur en couche 3
MSG_OUT = (r"\b(?:\w*[Tt]emplate|\w*[Pp]roducer|\w*[Pp]ublisher|channel|ch|chan|\w*[Bb]us|sqs|sns|kafka)\."
           r"(?:convertAndSend|send|sendToQueue|publish|basic_publish|Publish|produce|Produce|ProduceAsync|PublishAsync|"
           r"sendMessage|send_message|SendMessageAsync)\s*\(|\.(?:delay|apply_async)\s*\(")
MSG_IN = re.compile(r"\b(?:channel|ch|chan|\w*[Cc]onsumer|\w*[Ss]ubscriber)\.(?:consume|basic_consume|Consume|subscribe|"
                    r"Subscribe|run)\s*\(|@(?:RabbitListener|KafkaListener|JmsListener|SqsListener|StreamListener)\b|"
                    r"@(?:EventPattern|MessagePattern|Process)\s*\(")
MSG_DECL = re.compile(r"\bnew\s+Queue\s*\(|\bQueueDeclare\s*\(|\bassertQueue\s*\(|\bqueue_declare\s*\(|\bsetQueueNames?\s*\(")
STR_CONST = re.compile(r"\b([A-Za-z_]\w*)\s*[:=]\s*(?:util\.format\(\s*|String\.format\(\s*|fmt\.Sprintf\(\s*)?"
                       r"(['\"`])([^'\"`\n]{1,200})\2")
NAME_LIT = re.compile(r"(['\"])([\w.\-/:#]{2,100})\1")
IO = [("http", re.compile(HTTP)), ("db", re.compile(DB)), ("msg", re.compile(MSG_OUT))]
IO_LANG = {"go": [("http", re.compile(GO_HTTP)), ("db", re.compile(GO_DB))]}  # en plus des motifs communs
URL_ARG = re.compile(r"\s*[$@fr]{0,2}(['\"`])((?:\\.|(?!\1).)*)\1")  # 'url', "url", `url`, f"url", $"url"
ROUTE = re.compile(r"(GET|POST|PUT|PATCH|DELETE|ALL|REQUEST|route) (/?\S*)$")  # libellés de points d'entrée HTTP
LOADER = re.compile(r"DataLoader|\b\w*[lL]oader\w*\.load(?:Many|_many)?\s*\(|@BatchMapping")
# résolveurs exécutés une fois par élément parent : la boucle est dans le framework GraphQL
PER_ITEM = re.compile(r"ResolveField|SchemaMapping|résolveur GraphQL")
IMPORT = re.compile(r"\s*(?:from\s+[\w.]+\s+)?import\b")
# sérialiseurs Python : schéma marshmallow ou serializer DRF appliqué à une liste (many=True). La boucle est dans le
# framework ; chaque champ qui lit une relation paresseuse ou une @property à I/O coûte une requête par élément.
SER_BASE = re.compile(r"^(?:\w+\.)*(?:Schema|SQLAlchemy(?:Auto)?Schema|ModelSchema|Serializer|ModelSerializer|"
                      r"HyperlinkedModelSerializer)$")
SER_FIELD = re.compile(r"^(\s+)(\w+)\s*=\s*((?:\w+\.)*\w+)\s*\(([^\n]*)", re.M)
SER_META_FIELDS = re.compile(r"^\s+fields\s*=\s*[\[(]([^\])]*)[\])]", re.M)
SER_INSTANCE = re.compile(r"^(\w+)\s*=\s*(\w+)\s*\(([^)\n]*)\)", re.M)
SER_DECO = re.compile(r"@(?:\w+\.)*marshal_with\s*\(\s*(\w+)")
SER_DUMP = re.compile(r"\b(\w+)\.dumps?\s*\(|\b([A-Z]\w*)\s*\(([^()]*\bmany\s*=\s*True[^()]*)\)")
PROPERTY = re.compile(r"^\s*@(?:\w+\.)*(?:property|cached_property|hybrid_property)\s*$")
MAX_DEFS = 4      # un nom défini plus de 4 fois (get, save…) est trop ambigu pour être suivi
MAX_DEPTH = 6     # profondeur maximale suivie, vers l'I/O comme vers les points d'entrée


def _in_span(pos, span):
    return span is None or any(a <= pos < b for a, b in span)


def map_file(path, lang, lines, models=None, lazy=None, targets=None):
    """Fonctions d'un fichier : nom, lignes, point d'entrée, appels et I/O (avec « dans une boucle »).
    Renvoie (fonctions, renvois) ; renvois = [(nom de fonction, libellé d'entrée)] pour les gestionnaires nommés."""
    file = str(path)
    # requêtes via les modèles ORM du projet (detect.model_rx), accès aux relations paresseuses (detect.lazy_rx)
    io_rx = IO + IO_LANG.get(lang, []) + [("db", rx) for rx in (models, lazy) if rx]
    group = "js" if lang == "js" else lang
    module = {"name": f"<module {path.name}>", "file": file, "lang": group, "start": 1, "end": len(lines),
              "entry": None, "calls": [], "io": []}
    module["consts"] = {}
    for line in lines:  # constantes de chaîne : NOM = "valeur" (URL de base, nom de file), pour la couche 3
        for c in STR_CONST.finditer(line):
            module["consts"].setdefault(c.group(1), c.group(3))
    funcs, refs, scopes = [module], [], []
    pending, entry, prefix = None, None, ""
    deco_dumps, prop = [], False  # décorateurs Python en attente du `def` : @marshal_with(schéma), @property

    def label(verb, route):
        verb = {"HANDLE": "ALL", "HANDLEFUNC": "ALL"}.get(verb.upper(), verb)
        route = (route or "").strip("/")
        if prefix.strip("/"):
            route = f"{prefix.strip('/')}/{route}".rstrip("/")
        return f"{verb.upper()} /{route}"

    def open_func(name, n, lab):
        f = {"name": name, "file": file, "lang": group, "start": n, "end": n, "entry": lab, "calls": [], "io": []}
        funcs.append(f)
        return f

    for n, code, in_loop, span, before, after in walk(lines, lang):
        bare = blank_strings(code)
        # fin des fonctions dont on est sorti
        while scopes and before <= scopes[-1][1]:
            scopes.pop()
        for f, _ in scopes:
            f["end"] = n
        current = scopes[-1][0] if scopes else module

        m = PREFIX.search(code)
        if m:
            prefix = m.group(1) or m.group(2) or ""
        for rx, http in ENTRY_DECO.get(lang, []):
            m = rx.search(code)
            if m:
                verb = m.group(1)
                if MSG_IN.search(code):  # @RabbitListener(queues = "x") : le libellé porte la file
                    names = msg_names(code[m.end():])
                    entry = f"{verb} {','.join(names)}" if names else verb
                    continue
                rm = re.search(r"RequestMethod\.(\w+)", code) if verb == "Request" else None
                verb = rm.group(1) if rm else verb  # Spring : @RequestMapping(method = RequestMethod.GET)
                if lang == "py" and verb in ("route", "api_route"):  # Flask / FastAPI : verbe dans methods=, GET par défaut
                    mm = re.search(r"methods\s*=\s*[\[(]\s*['\"](\w+)", code)
                    verb = mm.group(1) if mm else "GET"
                entry = label(verb, m.group(2) if http else None) if http else m.group(1)
                if not http:
                    entry = {"Scheduled": "cron", "Cron": "cron", "Interval": "intervalle", "shared_task": "tâche Celery",
                             "task": "tâche Celery", "periodic_task": "tâche Celery périodique",
                             "receiver": "signal Django"}.get(entry, entry)
        if entry and CLASS.search(code):  # annotation de classe (Spring @RequestMapping) : préfixe des routes
            prefix, entry = entry.split(" ", 1)[1] if " " in entry else "", None

        if lang == "py":
            dm = SER_DECO.search(code)
            if dm:
                deco_dumps.append((dm.group(1), n, False))
            prop = prop or bool(PROPERTY.match(code))
        name = None
        inline = ENTRY_INLINE.get(lang)
        m = next((x for rx in (inline if isinstance(inline, list) else [inline] if inline else []) for x in [rx.search(code)] if x), None)
        if m and lang == "py":  # urls.py : path("route", views.fonction)
            refs.append((m.group(2).split(".")[-1], f"route {m.group(1) or '/'}"))
        elif m:
            lab = label(m.group(1), m.group(2) + ("/**" if "PathPrefix" in m.group(0) else ""))
            named = re.search(r",\s*([\w.]+)\s*\)\s*;?\s*$", bare) or \
                (re.search(r"\.Handler(?:Func)?\(\s*([\w.]+)\s*\)\s*$", bare) if lang == "go" else None)
            if named and not named.group(1).startswith(("async", "function")):
                refs.append((named.group(1).split(".")[-1], lab))
            elif "{" not in bare:  # route sans corps sur la ligne (go-kit : .Handler(NewServer(…))) : la route existe quand même
                open_func(f"<{lab}>", n, lab)
            else:  # gestionnaire en ligne : une fonction anonyme qui est elle-même le point d'entrée
                name, entry = f"<{lab}>", lab
        if not name:
            d = DEF[lang].search(code)
            name = next((g for g in d.groups() if g), None) if d else None
        if name:
            lab = entry or ENTRY_NAMES.get(lang, {}).get(name)
            if lang == "py":
                if name.startswith("resolve_"):
                    lab = lab or f"résolveur GraphQL {name}"
                elif re.search(r"views?\.py$", file) and name in ("get", "post", "put", "patch", "delete"):
                    lab = lab or f"vue {name.upper()}"
                f = open_func(name, n, lab)
                f["dumps"], f["property"], deco_dumps, prop = deco_dumps, prop, [], False
                scopes.append((f, before))
            else:
                pending = (name, n, before, lab, 0)
            entry = None
        if pending and pending[1] == n and after <= before:  # fonction sur une ligne : `=> expr` ou `{ … }` fermé
            arrow = bare.find("=>")
            body = bare[arrow + 2:].strip() if arrow >= 0 else ""
            if (body and not body.startswith("{")) or ("{" in bare and "}" in bare[bare.index("{"):]):
                current = open_func(pending[0], n, pending[3])  # ses appels et I/O sont les siens, pas ceux du module
                pending = None

        if IMPORT.match(code):  # `from app.user.models import User` : ni appel ni I/O
            continue
        if lang == "py" and not name and current is not module:  # au niveau module : déclaration d'instance, pas un dump
            for dm in SER_DUMP.finditer(bare):
                current.setdefault("dumps", []).append((dm.group(1) or dm.group(2), n, bool(dm.group(2))))
        # appels et I/O de la ligne, rattachés à la fonction courante
        io_spans = [m.span() for _, rx in io_rx for m in rx.finditer(code)]
        for cm in CALL.finditer(bare):
            callee = cm.group(2)
            if cm.group(1) or callee in KEYWORDS or callee == name or any(a <= cm.start() < b for a, b in io_spans):
                continue
            recv = re.search(r"([\w$.]+?)\s*\.\s*$", bare[:cm.start()])
            kind = "bare" if not recv else "self" if recv.group(1) in ("this", "self", "cls", "base") else "method"
            # récepteur d'une méthode : dernier maillon (this.orderService.x → orderService), pour la résolution
            current["calls"].append((callee, n, in_loop and _in_span(cm.start(), span), kind,
                                     recv.group(1).split(".")[-1] if kind == "method" else ""))
        if MSG_IN.search(code) and not code.lstrip().startswith("@"):  # channel.consume("x", handler)
            current.setdefault("msg_in", []).append((n, msg_names(code)))
        if MSG_DECL.search(code):
            current.setdefault("msg_decl", []).append((n, msg_names(code)))
        if LOADER.search(code):  # DataLoader : les accès par élément sont regroupés
            current["loader"] = True
        kinds = set()
        for kind, rx in io_rx:
            im = rx.search(code)
            if im and kind not in kinds:
                kinds.add(kind)
                io = {"kind": kind, "line": n, "in_loop": in_loop and _in_span(im.start(), span), "text": code.strip()[:160]}
                if lazy is not None and rx is lazy:  # accès paresseux : entité atteinte, pour le connecteur
                    io["lazy"] = True
                    hit = next((t for t in reversed(re.findall(r"\.(\w+)", im.group(0))) if t in (targets or {})), None)
                elif kind == "db":  # article.save() : la variable porte le nom du modèle
                    hit = re.match(r"(\w+)\.", im.group(0))
                    hit = hit.group(1) if hit and hit.group(1) in (targets or {}) and not hit.group(1)[0].isupper() else None
                else:
                    hit = None
                if hit:
                    io["entity"] = targets[hit]
                if kind == "http":  # couche 3 : URL littérale (1er argument) et verbe, pour raccorder à une route
                    u = URL_ARG.match(code, im.end())
                    v = re.search(r"(?i)(get|post|put|patch|delete)(?=Async|For|\s*\()", im.group(0)) \
                        or re.search(r"method\s*:\s*['\"`](\w+)", code)
                    io["url"], io["verb"] = (u.group(2) if u else None), (v.group(1).upper() if v else None)
                    if not u:  # URL construite : expression du 1er argument, ou uri/url d'un objet d'options plus haut
                        io["url_expr"], verb = url_expr(code, bare, im.end(), lines, n)
                        io["verb"] = io["verb"] or verb
                if kind == "msg":
                    io["names"] = msg_names(code[im.end():])
                current["io"].append(io)

        # ouverture effective des fonctions à accolades (signature sur plusieurs lignes possible)
        if pending and lang != "py":
            pname, pn, plevel, plab, age = pending
            if after > plevel:
                scopes.append((open_func(pname, pn, plab), plevel))
                pending = None
            elif "{" in bare and "}" in bare[bare.index("{"):]:  # fonction tenant sur une ligne
                open_func(pname, pn, plab)
                pending = None
            elif ";" in bare or age > 10:
                pending = None
            else:
                pending = (pname, pn, plevel, plab, age + 1)
    return funcs, refs


MANIFESTS = ("package.json", "pom.xml", "build.gradle", "build.gradle.kts", "pyproject.toml", "setup.py",
             "requirements.txt", "go.mod", "composer.json")
_roots = {}


def package_root(file):
    """Dossier du manifeste le plus proche (package.json, pom.xml, *.csproj…) : frontière d'un service ou d'un paquet."""
    d = Path(file).parent
    chain = []
    while d not in _roots:
        chain.append(d)
        if any((d / m).exists() for m in MANIFESTS) or next(d.glob("*.csproj"), None) or d.parent == d:
            _roots[d] = d
            break
        d = d.parent
    for c in chain:
        _roots[c] = _roots[d]
    return _roots[d]


def segments(path):
    """/api/orders/${id}?x=1 → ['api', 'orders', '*'] : paramètres (${id}, {id}, :id, <int:id>, (?P<id>…)) en « * »."""
    path = re.sub(r"^\w+://[^/]*", "", path.split("?")[0].split("#")[0])
    return ["*" if re.search(r"[${<(:]", seg) else seg.lower() for seg in path.split("/") if seg]


def msg_names(text):
    """Noms de file ou de topic d'une ligne : littéraux, et identifiants (constantes résolues en couche 3)."""
    lits = [m.group(2) for m in NAME_LIT.finditer(text)]
    ids = [i.split(".")[-1] for i in re.findall(r"(?<![\w\"'.])((?:this\.)?[A-Za-z_][\w.]*)\s*(?=[,)}])", text)
           if not re.match(r"(?:true|false|null|None|this)$", i)]
    return lits + ["$" + i for i in ids]  # « $nom » : à résoudre par les constantes


def url_expr(code, bare, start, lines, n):
    """(expression, verbe) du 1er argument d'un appel HTTP ; si c'est un simple nom (options, url), sa définition plus
    haut, et le `method:` de l'objet d'options. npm request sans objet d'options : GET."""
    expr = code[start:call_end(bare, start, stop=",")].strip()
    if not re.fullmatch(r"[A-Za-z_]\w*", expr):
        return expr, "GET" if re.search(r"(?<![\w.$])request\s*\($", code[:start]) else None
    found, verb = None, None
    for back in range(n - 2, max(n - 25, -1), -1):
        vm = re.search(r"\bmethod\s*:\s*['\"](\w+)", lines[back])
        verb = verb or (vm.group(1).upper() if vm else None)
        m = found or re.search(rf"(?:\b(?:uri|url|baseURL)\s*:|\b{expr}\s*=(?!=))\s*(.+?)[,;]?\s*$", lines[back])
        if m and not found:
            found = m
            if re.search(rf"\b{expr}\s*=", lines[back]) and "{" not in m.group(1):
                break  # var url = … : pas d'objet d'options
        if found and re.search(rf"\b{expr}\s*=", lines[back]):
            break  # début de l'objet d'options
    return (found.group(1) if found else expr), verb


def split_plus(expr):
    """Termes d'une concaténation « a + 'b' + c », hors chaînes et parenthèses."""
    bare, out, d, a = blank_strings(expr), [], 0, 0
    for i, ch in enumerate(bare + "+"):
        d += (ch in "([{") - (ch in ")]}")
        if ch == "+" and d == 0:
            out.append(expr[a:i].strip())
            a = i + 1
    return out


def resolve_url(expr, consts):
    """URL reconstruite : littéraux gardés, constantes du projet remplacées, le reste en « ${x} » (segment variable)."""
    def const(name):
        v = consts.get(name.split(".")[-1])
        return re.sub(r"%[sdv]", "", v) if v else "${x}"
    parts = []
    for t in split_plus(expr or ""):
        lit = re.fullmatch(r"(['\"`])(.*)\1", t, re.S)
        if lit:
            parts.append(re.sub(r"\$\{\s*([\w.]+)\s*\}", lambda m: const(m.group(1)), lit.group(2)) if lit.group(1) == "`" else lit.group(2))
        else:
            parts.append(const(t) if re.fullmatch(r"[\w.]+", t) else "${x}")
    url = "".join(parts)
    return url if re.search(r"/[^/$*]", re.sub(r"^\w+://[^/]*", "", url)) or re.match(r"\w+://", url) else None


def serializers(files):
    """Sérialiseurs Python [(chemin, texte)] → {"schemas": {classe: {"file", "bases", "fields": {nom: (ligne, imbriqué)}}},
    "instances": {variable: (classe, many)}}. Champs load_only / write_only exclus : ils ne sont pas lus au dump."""
    schemas, raw = {}, {}
    for path, text in files:
        for name, bases, body in py_classes(text):
            raw.setdefault(name, (str(path), bases, body, text))
    found, changed = set(), True
    while changed:
        changed = False
        for name, (_, bases, _, _) in raw.items():
            if name not in found and any(SER_BASE.match(b) or b.split(".")[-1] in found for b in bases):
                found.add(name)
                changed = True
    for name in found:
        file, bases, body, text = raw[name]
        first = text.count("\n", 0, text.index(body)) + 1 if body and body in text else 0
        fields, indent = {}, None
        for m in SER_FIELD.finditer(body):
            indent = indent if indent is not None else len(m.group(1))
            if len(m.group(1)) != indent or re.search(r"\b(?:load_only|write_only)\s*=\s*True", m.group(4)):
                continue
            callee = m.group(3).split(".")[-1]
            nested = re.match(r"\s*['\"]?(\w+)", m.group(4)) if callee in ("Nested", "Pluck") else None
            nested = nested.group(1) if nested and nested.group(1) != "self" else (callee if callee in found else None)
            fields[m.group(2)] = (first + body.count("\n", 0, m.start(2)), nested)
        for m in SER_META_FIELDS.finditer(body):  # DRF : Meta.fields = ["a", "b"]
            for f in re.findall(r"['\"](\w+)['\"]", m.group(1)):
                fields.setdefault(f, (first + body.count("\n", 0, m.start()), None))
        schemas[name] = {"file": file, "bases": [b.split(".")[-1] for b in bases], "fields": fields}
    instances = {}
    for _, text in files:
        for m in SER_INSTANCE.finditer(text):
            if m.group(2) in schemas:
                instances[m.group(1)] = (m.group(2), bool(re.search(r"\bmany\s*=\s*True", m.group(3))))
    return {"schemas": schemas, "instances": instances}


def build(funcs, refs, tiers=False, ser=None, lazy_names=()):
    """Graphe d'appels par nom → chaînes candidates, et points d'entrée qui atteignent chaque fonction.
    tiers (portée projet) : couche 3, appels HTTP clients raccordés aux routes serveur.
    ser, lazy_names : sérialiseurs Python (serializers) et relations paresseuses, pour les N+1 implicites de sérialisation."""
    defs = defaultdict(lambda: defaultdict(list))  # (paquet, langage) → nom → fonctions
    for f in funcs:
        f["pkg"] = (package_root(f["file"]), f["lang"])
        if not f["name"].startswith("<"):
            defs[f["pkg"]][f["name"]].append(f)
    for name, lab in refs:
        for by_name in defs.values():
            for f in by_name.get(name, [])[:MAX_DEFS]:
                f["entry"] = f["entry"] or lab

    def norm(s):
        return re.sub(r"[^a-z0-9]", "", s.lower())

    def resolve(name, caller, kind, recv=""):
        """this.x() : même fichier d'abord ; obj.x() : seulement vers un fichier dont le nom correspond au récepteur
        (orderService → order.service.ts, OrderServiceImpl.java ; classList.add → rien) ; x() : même fichier
        d'abord, sinon jusqu'à MAX_DEFS homonymes du paquet."""
        cands = defs[caller["pkg"]].get(name, [])
        same = [g for g in cands if g["file"] == caller["file"]]
        if kind == "method":
            r = norm(recv.lstrip("_"))
            if len(r) < 3:
                return []
            match = [g for g in cands if r in norm(Path(g["file"]).stem) or norm(Path(g["file"]).stem) in r]
            return match[:MAX_DEFS]
        if kind == "self":
            return same or (cands if len(cands) == 1 else [])
        return same or (cands if len(cands) <= MAX_DEFS else [])

    callers = defaultdict(list)
    for f in funcs:
        for name, _, _, kind, recv in f["calls"]:
            for g in resolve(name, f, kind, recv):
                if g is not f:
                    callers[id(g)].append(f)

    memo = {}

    def io_path(f, depth=0):
        """Premier chemin de f vers un I/O : [étapes] (la dernière porte l'I/O), ou None."""
        key = id(f)
        if key in memo:
            return memo[key]
        memo[key] = None  # coupe les cycles
        if f["io"]:
            io = f["io"][0]
            memo[key] = [{"function": f["name"], "file": f["file"], "line": io["line"], "io": io["kind"], "text": io["text"]}]
        elif depth < MAX_DEPTH:
            for name, line, _, kind, recv in f["calls"]:
                for g in resolve(name, f, kind, recv):
                    sub = io_path(g, depth + 1) if g is not f else None
                    if sub:
                        memo[key] = [{"function": f["name"], "file": f["file"], "line": line, "call": name}] + sub
                        return memo[key]
        return memo[key]

    entry_memo = {}

    def entries_of(f):
        """Points d'entrée qui atteignent f en remontant les appelants (3 au plus)."""
        if id(f) in entry_memo:
            return entry_memo[id(f)]
        found, seen, queue = [], {id(f)}, deque([(f, 0)])
        while queue and len(found) < 3:
            g, d = queue.popleft()
            if g["entry"] and g["entry"] not in found:
                found.append(g["entry"])
            if d < MAX_DEPTH:
                for c in callers[id(g)]:
                    if id(c) not in seen:
                        seen.add(id(c))
                        queue.append((c, d + 1))
        entry_memo[id(f)] = found
        return found

    chains, seen = [], set()
    for f in funcs:
        loop_calls = [(name, line, kind, recv) for name, line, loop, kind, recv in f["calls"] if loop]
        for name, line, kind, recv in loop_calls:
            targets = resolve(name, f, kind, recv)
            for g in targets:
                if g is f:
                    continue
                p = io_path(g)
                if p and (f["file"], line, name) not in seen:
                    seen.add((f["file"], line, name))
                    chains.append({"loop": {"function": f["name"], "file": f["file"], "line": line}, "call": name,
                                   "path": p, "entries": entries_of(f), "ambiguous": len(targets) > 1})
        for io in f["io"]:
            if io["in_loop"] and (f["file"], io["line"], None) not in seen:
                seen.add((f["file"], io["line"], None))
                chains.append({"loop": {"function": f["name"], "file": f["file"], "line": io["line"]}, "call": None,
                               "path": [{"function": f["name"], "file": f["file"], "line": io["line"], "io": io["kind"],
                                         "text": io["text"]}], "entries": entries_of(f), "ambiguous": False})
        if PER_ITEM.search(f["entry"] or "") and not f.get("loader") and (f["file"], f["start"], "*") not in seen:
            p = io_path(f)  # N+1 implicite : une I/O par élément parent, sans boucle dans le code
            if p:
                seen.add((f["file"], f["start"], "*"))
                chains.append({"loop": {"function": f["name"], "file": f["file"], "line": f["start"]},
                               "call": p[0].get("call"), "path": p[1:] or p, "entries": entries_of(f), "ambiguous": False,
                               "implicit": "résolveur de champ GraphQL, exécuté une fois par élément parent"})
    chains += serializer_chains(funcs, ser, set(lazy_names), io_path, entries_of, seen)
    # d'abord les chaînes atteintes depuis un point d'entrée, puis les N+1 inter-fonctions (invisibles ligne à ligne)
    chains.sort(key=lambda c: (not c["entries"], c["loop"]["function"].startswith("<"), c["ambiguous"],
                               c["call"] is None, c["loop"]["file"], c["loop"]["line"]))
    for i, c in enumerate(chains, 1):
        c["id"] = f"FLUX-{i:03d}"

    by_file = defaultdict(list)
    for f in funcs:
        by_file[f["file"]].append(f)

    def locate(file, line):
        """Fonction la plus interne qui contient la ligne, et ses points d'entrée."""
        inside = [f for f in by_file.get(file, []) if f["start"] <= line <= f["end"]]
        f = max(inside, key=lambda f: f["start"]) if inside else None
        return (f["name"], entries_of(f)) if f else (None, [])

    return chains, locate, (link_tiers(funcs, chains, io_path) if tiers else None)


def serializer_chains(funcs, ser, lazy_names, io_path, entries_of, seen):
    """N+1 implicite de sérialisation : une fonction qui sérialise une LISTE (schéma many=True, @marshal_with, .dump)
    lit, pour chaque élément, chaque champ du schéma (et des schémas imbriqués). Un champ coûte une I/O par élément
    s'il est une relation paresseuse ou une @property qui atteint une I/O. Une chaîne par (fonction, sérialiseur)."""
    if not ser or not ser["schemas"]:
        return []
    schemas, props = ser["schemas"], defaultdict(list)
    for f in funcs:
        if f.get("property"):
            props[(f["pkg"], f["name"])].append(f)

    def fields(cls, seen_cls=()):
        out = {}
        for b in schemas[cls]["bases"]:
            if b in schemas and b not in seen_cls:
                out.update(fields(b, seen_cls + (cls,)))
        out.update(schemas[cls]["fields"])
        return out

    def io_fields(cls, f, prefix="", depth=0, seen_cls=()):
        found = []
        for name, (line, nested) in sorted(fields(cls).items(), key=lambda kv: kv[1][0]):
            step = None
            for g in props.get((f["pkg"], name), []):
                step = io_path(g)
                if step:
                    break
            if not step and name in lazy_names:
                step = [{"function": name, "file": schemas[cls]["file"], "line": line, "io": "db",
                         "text": f"relation paresseuse « {name} » lue par le sérialiseur {cls}"}]
            if step:
                found.append((prefix + name, step))
            if nested in schemas and nested not in seen_cls and depth < 3:
                found += io_fields(nested, f, f"{prefix}{name}.", depth + 1, seen_cls + (cls,))
        return found

    chains = []
    for f in funcs:
        for name, line, inline_many in f.get("dumps", []):
            cls, many = (name, inline_many) if name in schemas else ser["instances"].get(name, (None, False))
            if not many or (f["file"], line, "ser") in seen:
                continue
            found = io_fields(cls, f)
            if found:
                seen.add((f["file"], line, "ser"))
                chains.append({"loop": {"function": f["name"], "file": f["file"], "line": line}, "call": name,
                               "path": found[0][1], "entries": entries_of(f), "ambiguous": False,
                               "implicit": f"sérialiseur {name} ({cls}, many=True) : {len(found)} champ(s) à I/O, "
                                           f"lus pour chaque élément de la liste",
                               "champs": [f"{fld} → {st[-1]['function']} ({Path(st[-1]['file']).name}:{st[-1]['line']})"
                                          for fld, st in found]})
    return chains


def link_tiers(funcs, chains, io_path):
    """Couche 3 : chaque appel HTTP client est raccordé aux routes serveur dont le chemin termine l'URL (le client peut
    porter un préfixe : base URL, /api monté ailleurs). URL littérale, ou reconstruite depuis une expression avec les
    constantes du projet (endpoints.ordersUrl + "/orders/" + id) ; un hôte connu (http://user/…) restreint aux routes
    du service de ce nom ; une route PathPrefix (/x/**) accepte tout ce qui suit. On ne garde que les raccords où un
    côté boucle : N appels clients, ou une boucle d'I/O dans la route (chaînes de la couche 2), ou les deux (N×M).
    Messages : chaque producteur (I/O « msg ») est raccordé aux consommateurs de la même file ou du même topic
    (@RabbitListener, channel.consume…), sinon à la déclaration de la file ; tous gardés."""
    consts, clash = {}, set()
    for f in funcs:
        for k, v in f.get("consts", {}).items():
            if consts.setdefault(k, v) != v:
                clash.add(k)
    for k in clash:  # même nom, valeurs différentes selon le fichier : ambigu, non résolu
        consts.pop(k)
    routes = []
    for f in funcs:
        m = ROUTE.match(f["entry"] or "")
        segs = segments(m.group(2)) if m else []
        if any(x not in ("*", "**") for x in segs):  # une route sans segment fixe (/:id) raccorderait n'importe quoi
            routes.append((None if m.group(1) in ("ALL", "REQUEST", "route") else m.group(1), segs, f))
    by_io, by_entry = defaultdict(list), defaultdict(list)
    for c in chains:
        if c["path"][-1]["io"] in ("http", "msg"):
            by_io[(c["path"][-1]["file"], c["path"][-1]["line"])].append(c["id"])
        for e in c["entries"]:
            by_entry[e].append(c["id"])

    def fits(segs, cs, anchored):
        if segs and segs[-1] == "**":  # préfixe : /customers/** accepte /customers/42/cards
            head = segs[:-1]
            return len(cs) >= len(head) and all(r == "*" or r == t for r, t in zip(head, cs)) if anchored else \
                any(all(r == "*" or r == t for r, t in zip(head, cs[i:])) for i in range(len(cs) - len(head) + 1))
        if anchored:
            return len(segs) == len(cs) and all(r == "*" or r == t for r, t in zip(segs, cs))
        return len(segs) <= len(cs) and all(r == "*" or r == t for r, t in zip(segs, cs[len(cs) - len(segs):]))

    def service_of(file, host):
        return host in Path(file).parts or any(host in re.split(r"[-_.]", part) for part in Path(file).parts)

    links, stats = [], {"http_calls": 0, "no_literal_url": 0, "built_url": 0, "no_route": 0, "linked": 0,
                        "messages": 0, "messages_linked": 0}
    for f in funcs:
        for io in f["io"]:
            if io["kind"] != "http":
                continue
            stats["http_calls"] += 1
            url = io.get("url")
            if not url and io.get("url_expr"):
                url = resolve_url(io["url_expr"], consts)
                stats["built_url"] += bool(url)
            if not url:
                stats["no_literal_url"] += 1
                continue
            hm = re.match(r"\w+://([\w-]+)", url)
            host = hm.group(1) if hm and hm.group(1) not in ("localhost",) and "${" not in hm.group(1) else None
            cs = segments(url)
            while cs and cs[0] == "*" and not host:  # ${API_URL}/orders : la base variable ne compte pas
                cs = cs[1:]
            cand = [(verb, segs, g) for verb, segs, g in routes
                    if g is not f and (not verb or not io["verb"] or verb == io["verb"])]
            if host and any(service_of(g["file"], host) for _, _, g in cand):
                cand = [x for x in cand if service_of(x[2]["file"], host)]
            hits = [(len(segs) == len(cs), g) for verb, segs, g in cand if fits(segs, cs, bool(host))]
            if not hits:
                stats["no_route"] += 1  # API externe, ou route non reconnue
                continue
            stats["linked"] += 1
            targets = [g for exact, g in hits if exact] or [g for _, g in hits]
            client = by_io.get((f["file"], io["line"]), [])
            for g in targets[:MAX_DEFS]:
                server = list(dict.fromkeys(by_entry.get(g["entry"], [])))
                if not (client or server):
                    continue
                links.append({"kind": "http", "client": {"function": f["name"], "file": f["file"], "line": io["line"],
                                                         "verb": io["verb"], "url": url, "text": io["text"]},
                              "client_chains": client,
                              "route": g["entry"], "handler": {"function": g["name"], "file": g["file"], "line": g["start"]},
                              "server_chains": server, "server_io": io_path(g), "ambiguous": len(targets) > 1,
                              "budget": ("N appels × M I/O par appel" if client and server else
                                         "N appels × " + ("I/O serveur" if io_path(g) else "I/O serveur non reconnue (à lire)")
                                         if client else "1 appel × M I/O")})

    # messages : producteur → consommateur, par nom de file ou de topic
    def names(raw):
        return {consts.get(n[1:], None) if n.startswith("$") else n for n in raw} - {None}
    consumers = defaultdict(list)  # nom → [(fonction, ligne, déclaration seulement)]
    for g in funcs:
        lab = g["entry"] or ""
        if " " in lab and not ROUTE.match(lab):  # « RabbitListener shipping-task »
            for n in names(lab.split(" ", 1)[1].split(",")):
                consumers[n].append((g, g["start"], False))
        for line, raw in g.get("msg_in", []):
            for n in names(raw):
                consumers[n].append((g, line, False))
        for line, raw in g.get("msg_decl", []):
            for n in names(raw):
                consumers[n].append((g, line, True))
    for f in funcs:
        for io in f["io"]:
            if io["kind"] != "msg":
                continue
            stats["messages"] += 1
            for n in sorted(names(io.get("names", []))):
                found = [c for c in consumers.get(n, []) if not c[2]] or consumers.get(n, [])
                found = [c for c in found if package_root(c[0]["file"]) != package_root(f["file"])] or found
                if all(c[2] for c in found):  # seulement des déclarations : une par service suffit
                    found = list({package_root(c[0]["file"]): c for c in reversed(found)}.values())
                if not found:
                    continue
                stats["messages_linked"] += 1
                client = by_io.get((f["file"], io["line"]), [])
                for g, line, decl in found[:MAX_DEFS]:
                    server = [] if decl else list(dict.fromkeys(by_entry.get(g["entry"], []))) if g["entry"] else []
                    links.append({"kind": "message", "client": {"function": f["name"], "file": f["file"], "line": io["line"],
                                                                "verb": None, "url": n, "text": io["text"]},
                                  "client_chains": client, "route": f"file {n}",
                                  "handler": {"function": "(déclaration de la file : consommateur à lire)" if decl else g["name"],
                                              "file": g["file"], "line": line},
                                  "server_chains": server, "server_io": [] if decl else io_path(g), "ambiguous": len(found) > 1,
                                  "budget": ("N messages × M I/O par message" if client and server else
                                             "N messages" if client else "1 message × M I/O" if server else
                                             "1 message × traitement à lire")})
    links.sort(key=lambda l: (not (l["client_chains"] and l["server_chains"]), not l["client_chains"], l["ambiguous"],
                              l["client"]["file"], l["client"]["line"]))
    for i, l in enumerate(links, 1):
        l["id"] = f"XFLUX-{i:03d}"
    return {"links": links, "stats": stats}
