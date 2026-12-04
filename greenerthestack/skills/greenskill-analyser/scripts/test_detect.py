#!/usr/bin/env python3
"""Self-check de detect.py : vrais positifs et faux positifs connus, par langage. Usage : python3 test_detect.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from detect import scan_file  # noqa: E402

CASES = {
    "Demo.cs": ('''
using System.Text;
class Demo {
    string Csv(List<Row> rows, List<int> ids) {
        string csv = "";            // CS-01 hors boucle : rien
        foreach (var r in rows)
        {
            csv += r.Id + ";";      // CS-01 (accolade à la ligne : style Allman)
            if (ids.Contains(r.Id)) { }   // CS-07
        }
        for (int i = 0; i < 3; i++) total = total + "x";   // CS-01 sur la ligne d'en-tête
        var client = new HttpClient();   // CS-02
        var ok = rows.Where(r => r.Ok).FirstOrDefault();   // chaîne : pas de CS-07
        /* foreach (var x in y) { csv += "x"; } */
        return csv;
    }
}''', {("CS-01", 8), ("CS-07", 9), ("CS-01", 11), ("CS-02", 12)}),

    "Demo.java": ('''
class Demo {
    String join(List<String> names, Set<String> seen) {
        List<String> list = new ArrayList<>();
        for (String n : names) {
            s += "," + n;                       // JAVA-01
            Pattern p = Pattern.compile("a+");  // JAVA-02
            if (list.contains(n)) {}            // JAVA-06
            if (seen.contains(n)) {}            // Set : rien
        }
        names.stream().map(n -> n.trim()).filter(n -> !n.isEmpty());   // chaîne : rien
        String url = "http://x.org/for/while";  // chaînes et URL : pas de boucle fantôme
        ObjectMapper m = new ObjectMapper();    // JAVA-07
        return s;
    }
}''', {("JAVA-01", 6), ("JAVA-02", 7), ("JAVA-06", 8), ("JAVA-07", 13)}),

    "Optional.java": ('''
class Api {
    Object follow(String username) {
        return userRepository
            .findByUsername(username)
            .map(
                target -> {
                    userRepository.saveRelation(target);   // Optional.map : pas une boucle
                    return target;
                })
            .orElseThrow(ResourceNotFoundException::new);
    }
    void all(List<Long> ids) {
        ids.stream()
            .map(id -> userRepository.findById(id))      // COM-02 : Stream.map, une vraie boucle
            .collect(Collectors.toList());
        repo.findById(1L).filter(u -> repo.findAllBy(u).isEmpty()).isPresent();   // Optional.filter : rien
    }
}''', {("COM-02", 15)}),

    "demo.py": ('''
def report(rows, seen_list: list, df):
    """for each row we build a string (docstring : pas une boucle)"""
    out = ""
    for r in rows:
        out += f"{r.id};"            # PY-01
        if r.id in seen_list:        # PY-02
            pass
        user = User.objects.get(id=r.user_id)   # COM-02 (N+1)
    total = sum([x.amount for x in rows])        # PY-05
    dup = [x for x in rows if x.id in seen_list] # PY-02 dans une compréhension
    for _, row in df.iterrows():                 # PY-03
        if "x" in row.name: pass                 # chaîne : rien
    for line in open("big.txt"):                 # itérable évalué une fois : pas de COM-04
        pass
    out += "fin"                                 # hors boucle : rien
    return out
''', {("PY-01", 6), ("PY-02", 7), ("COM-02", 9), ("PY-05", 10), ("PY-02", 11), ("PY-03", 12)}),

    "ast_demo.py": ('''
def models_and_rows(db, ids, seen: list):
    for model, path in (
        (Site, "site"),                                  # itérable sur plusieurs lignes : évalué une fois
        (Tenant, "tenant"),
    ):
        pks = model.objects.filter(path=path)            # COM-02 : corps d'un for à en-tête multi-lignes
    rows = [
        db.execute(i)                                    # COM-02 : élément d'une compréhension multi-lignes
        for i in ids
        if i not in seen                                 # PY-02 : filtre, sans le mot if dans la plage
    ]
    total = sum(
        db.query(i)                                      # COM-02 : générateur passé à sum
        for i in ids
    )
    names = list(map(lambda i: db.get(i), ids))          # COM-02 : lambda appelée par élément
    for i in ids:
        def later():
            return db.get(i)                             # corps d'une fonction définie dans la boucle : rien
    sql = """
        for x in y: db.get(x)
    """                                                  # chaîne multi-lignes : rien
    while db.get(1):                                     # COM-02 : condition du while
        pass
    return rows
''', {("COM-02", 7), ("COM-02", 9), ("PY-02", 11), ("COM-02", 14), ("COM-02", 17), ("COM-02", 24)}),

    "py2.py": ('''
def legacy(db, ids):
    print "pas du Python 3"
    for i in ids:
        db.get(i)                                        # repli regex : toujours vu
''', {("COM-02", 5)}),

    "demo.ts": ('''
async function load(ids: string[], known: string[]) {
  for (const id of ids) {
    const r = await fetch(`/api/items/${id}`);   // JS-01 + COM-01
  }
  const ok = ids.filter(id => id.length > 0).map(id => id.trim());   // chaîne : rien
  const dup = ids.filter(id => known.includes(id));   // JS-03 dans le callback
  ids.forEach(async (id) => { await save(id); });     // JS-02
  const copy = JSON.parse(JSON.stringify(known));     // JS-04
  let acc: string[] = [];
  for (const id of ids) acc = [...acc, id];           // JS-06
  if (ids.every(id => id.length > 0)) {               // callback fermé sur la ligne : le if n'est pas une boucle
    await save(ids);
  }
  ids.forEach((id) => {
    other.push(id);
  });
}''', {("JS-01", 4), ("COM-01", 4), ("JS-03", 7), ("JS-02", 8), ("JS-04", 9), ("JS-06", 11)}),

    "demo.go": ('''
package demo

var reKey = regexp.MustCompile(`^k`)   // variable de paquet : rien

func Save(db *sqlx.DB, c *mgo.Collection, items []Item) (string, error) {
	defer db.Close()                       // hors boucle : rien
	out := ""
	for _, it := range items {
		out += it.Name + ","                 // GO-01
		_, err := c.UpsertId(it.ID, it)      // COM-02 (mgo)
		f, _ := os.Open(it.Path)             // COM-04
		defer f.Close()                      // GO-05
		go notify(it)                        // GO-07
		re := regexp.MustCompile("x")        // GO-02
		_ = re
	}
	client := &http.Client{}                // GO-03
	rows, err := db.Query("SELECT id FROM t")   // GO-06 : jamais fermé
	ok, err := db.Query("SELECT 1")
	defer ok.Close()
	_ = reKey.MatchString(out)
	return out, err
}''', {("GO-01", 10), ("COM-02", 11), ("COM-04", 12), ("GO-05", 13), ("GO-07", 14), ("GO-02", 15),
      ("GO-03", 18), ("GO-06", 19)}),
}

LANG = {".cs": "cs", ".java": "java", ".py": "py", ".ts": "js", ".go": "go"}
failed = False
with tempfile.TemporaryDirectory() as tmp:
    for name, (src, expected) in CASES.items():
        path = Path(tmp) / name
        path.write_text(src)  # src commence par un saut de ligne : la ligne 1 est vide
        got = {(h["rule"], h["line"]) for h in scan_file(path, LANG[path.suffix])}
        if got != expected:
            failed = True
            print(f"{name}\n  manquants : {sorted(expected - got)}\n  en trop   : {sorted(got - expected)}")

# --- mode lots : extraits, pointeurs de fiche, copies identiques, garde-fou, fusion ---
import json  # noqa: E402
import subprocess  # noqa: E402

DETECT = Path(__file__).parent / "detect.py"
with tempfile.TemporaryDirectory() as tmp:
    proj, out = Path(tmp) / "proj", Path(tmp) / "out"
    (proj / "copie").mkdir(parents=True)
    src = CASES["demo.py"][0]
    (proj / "demo.py").write_text(src)
    (proj / "copie" / "demo.py").write_text(src)  # copie identique : analysée une seule fois
    (proj / "demo.ts").write_text(CASES["demo.ts"][0])
    (proj / "lib.js").write_text("/*! SuperLib v1.0 | MIT */\n" + CASES["demo.ts"][0])  # bibliothèque tierce : ignorée
    (proj / "app.min.js").write_text("for(;;){x+=1}" * 100)                               # minifié : ignoré
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    (proj / "boucle").symlink_to(proj, target_is_directory=True)  # lien suivi par git vers son propre dépôt
    subprocess.run(["git", "-C", str(proj), "add", "boucle"], check=True)
    r = subprocess.run([sys.executable, DETECT, proj, "--batch", out, "--lot", "4"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    index = json.loads((out / "index.json").read_text())
    n_py, n_ts = len(CASES["demo.py"][1]), len(CASES["demo.ts"][1])
    assert index["candidates"] == n_py + n_ts, index["candidates"]
    assert [l["candidates"] for l in index["lots"]] in ([n_ts, n_py], [n_py, n_ts]), index["lots"]  # un fichier n'est jamais coupé
    lot = json.loads(Path(index["lots"][0]["path"]).read_text())
    c = lot["candidates"][0]
    assert c["ref"].startswith("references/") and "#" in c["ref"] and f"{c['line']:>5}>" in c["context"], c
    py = next(json.loads(Path(l["path"]).read_text()) for l in index["lots"] if "PY-01" in l["rules"])
    assert all(len(x["copies"]) == 1 for x in py["candidates"]), py["candidates"][0]["copies"]

    bad = subprocess.run([sys.executable, DETECT, proj, "--batch", proj / "lots"], capture_output=True, text=True)
    assert bad.returncode != 0 and "hors du code" in bad.stderr, bad  # jamais d'écriture dans la cible

    # consolidation : le COM-01 (couche 1) et la chaîne directe qu'il forme (couche 2) ne font qu'un constat
    ts_lot = next(l for l in index["lots"] if "JS-01" in l["rules"])
    com01 = next(c for c in json.loads(Path(ts_lot["path"]).read_text())["candidates"] if c["rule"] == "COM-01")
    flux = json.loads(Path(index["flux_lots"][0]["path"]).read_text())
    assert com01.get("chain") and any(c["id"] == com01["chain"] for c in flux["chains"]), com01
    (out / f"{ts_lot['lot']}.faits.json").write_text(json.dumps({"lot": ts_lot["lot"], "candidats": [
        {"file": com01["file"], "line": com01["line"], "rule": "COM-01", "motif": "confirmé",
         "faits": {"contexte": "prod"}, "questions": ["Combien d'ids par appel ?"]},
        {"file": com01["file"], "line": 9, "rule": "JS-04", "motif": "faux positif", "raison": "objet minuscule"}]}))
    (out / "flux-001.faits.json").write_text(json.dumps({"lot": "flux-001", "fiches": [
        {"id": com01["chain"], "chaine": "confirmée", "mode_appel": "séquentiel", "questions": ["Combien d'ids par appel ?"]}]}))
    m = subprocess.run([sys.executable, DETECT, "--merge", out], capture_output=True, text=True).stdout
    assert "1 constat(s) consolidé(s)" in m and "COM-01 1/1" in m and "JS-04 0/1" in m and "manquants" in m, m
    k = json.loads((out / "consolide.json").read_text())
    assert k["constats"][0]["source"] == "L1+L2" and k["questions"][0]["constats"] == ["C-001"], k

# --- couche 2 : chaînes entre fichiers, points d'entrée, frontière de paquet ---
NEST_CTRL = """
@Controller('orders')
export class OrdersController {
  @Get(':id/lines')
  async lines(@Param('id') id: string): Promise<Line[]> {
    return this.service.listLines(id);
  }
}
"""
NEST_SVC = """
export class OrdersService {
  async listLines(id: string) {
    const lines = await this.lineModel.find({ orderId: id });
    for (const line of lines) {
      line.product = await this.loadProduct(line.productId);
    }
    return lines;
  }

  async loadProduct(pid: string) {
    return this.productRepository.findOne({ id: pid });
  }
}
"""
FASTAPI = """
@router.get("/users")
def list_users(db):
    users = db.query(User).all()
    return [enrich(u) for u in users]

def enrich(u):
    return requests.get(f"https://x/{u.id}").json()
"""
FRONT_CLIENT = """
export const getLines = (id: string) => axios.get(`${API}/orders/${id}/lines`);
export const pay = () => fetch('https://api.stripe.com/v1/charges', { method: 'POST' });
"""
FRONT_SCREEN = """
export function Lines({ ids, users }) {
  for (const id of ids) {
    getLines(id);
  }
  for (const u of users) {
    fetch(`/users?id=${u}`);
  }
}
"""
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for d, files in {"shop": {"package.json": "{}", "orders.controller.ts": NEST_CTRL, "orders.service.ts": NEST_SVC},
                     "other": {"package.json": "{}", "x.ts": "function loadProduct(p) { return fetch(p); }\n"},
                     "api": {"pyproject.toml": "", "users.py": FASTAPI},
                     "front": {"package.json": "{}", "client.ts": FRONT_CLIENT, "Lines.tsx": FRONT_SCREEN}}.items():
        (root / d).mkdir()
        for name, text in files.items():
            (root / d / name).write_text(text)
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "ci.yml").write_text("on: [push, pull_request]\n")
    (root / "front" / "Lines.test.tsx").write_text("it('rend', () => {});\n")
    r = json.loads(subprocess.run([sys.executable, DETECT, root, "--json"], capture_output=True, text=True).stdout)
    assert r["stack"]["packages"] == 4, r["stack"]  # shop, other, api, front : portée « projet » possible
    assert r["stack"]["ci"] == ["github-actions"] and r["stack"]["tests_js"] == 1, r["stack"]  # conditions CI et tests
    assert r["xflows"] is None, r["xflows"]  # couche 3 seulement avec --projet
    chains = {(Path(c["loop"]["file"]).name, c["call"]): c for c in r["chains"]}
    nest = chains.get(("orders.service.ts", "loadProduct"))
    assert nest and nest["entries"] == ["GET /orders/:id/lines"], r["chains"]
    assert [Path(s["file"]).parent.name for s in nest["path"]] == ["shop"], nest  # jamais résolu vers « other »
    assert nest["path"][-1]["io"] == "db" and nest["loop"]["line"] == 6, nest
    py = chains.get(("users.py", "enrich"))  # appel dans l'élément d'une compréhension
    assert py and py["entries"] == ["GET /users"] and py["path"][-1]["io"] == "http", r["chains"]

    # --- couche 3 : front → API → BDD, à travers les paquets ---
    x = json.loads(subprocess.run([sys.executable, DETECT, root, "--json", "--projet"], capture_output=True, text=True).stdout)["xflows"]
    by_route = {l["route"]: l for l in x["links"]}
    lines = by_route.get("GET /orders/:id/lines")  # ${API}/orders/${id}/lines, getLines appelée en boucle (fonction d'une ligne)
    assert lines and Path(lines["client"]["file"]).name == "client.ts" and lines["client_chains"], x
    assert nest["id"] in lines["server_chains"] and lines["budget"].startswith("N appels × M"), lines
    users = by_route.get("GET /users")  # /users?id=… en boucle → route qui appelle une API en boucle : N×M
    assert users and users["client_chains"] and py["id"] in users["server_chains"], x
    # stripe et https://x/… : API externes ; fetch(p) : URL non littérale
    assert x["stats"] == {"http_calls": 5, "no_literal_url": 1, "built_url": 0, "no_route": 2, "linked": 2,
                          "messages": 0, "messages_linked": 0}, x["stats"]
    assert lines["id"] in ("XFLUX-001", "XFLUX-002"), x  # les N×M d'abord
    # consolidation : la chaîne serveur confirmée, atteinte depuis une boucle du front, devient L2+L3 et passe en tête
    with tempfile.TemporaryDirectory() as lots:  # hors de la cible, nettoyé
        out = Path(lots) / "code"  # <audit>/code ; les faits des spécialistes sont dans <audit>/depots/<id>/findings
        subprocess.run([sys.executable, DETECT, root, "--projet", "--batch", out], capture_output=True, check=True)
        lot = next(l for l in json.loads((out / "index.json").read_text())["flux_lots"]
                   if any(c["id"] == nest["id"] for c in json.loads(Path(l["path"]).read_text())["chains"]))
        (out / f"{lot['lot']}.faits.json").write_text(json.dumps({"lot": lot["lot"], "fiches": [
            {"id": nest["id"], "chaine": "confirmée", "questions": []}]}))
        users = next(l for l in x["links"] if l["route"] == "GET /users")
        (out / "couche3.faits.json").write_text(json.dumps({"lot": "couche3", "raccords": [
            {"id": lines["id"], "raccord": "confirmé", "questions": ["Combien de lignes par écran ?"]},
            {"id": users["id"], "raccord": "fausse piste", "raison": "autre route"}]}))
        spec = Path(lots) / "depots" / "projet" / "findings"
        spec.mkdir(parents=True)
        (spec / "green-test-node.json").write_text(json.dumps({"skill": "green-test-node", "checks": [
            {"rule": "TEST-E4", "domain": "tests", "title": "Réseau sortant bloqué", "note": 0,
             "evidence": ["test/setup.js:3"], "priority": "P1"}]}))
        (spec / "green-ci.json").write_text(json.dumps({"skill": "green-ci", "checks": [
            {"rule": "CI-02", "domain": "ci", "title": "Cache", "note": 0, "evidence": [".github/workflows/ci.yml:24"],
             "priority": "P1", "finding": "npm ci sans cache"},
            {"rule": "CI-04", "domain": "ci", "title": "Timeout", "note": 2, "evidence": [".github/workflows/ci.yml:8"]},
            {"rule": "CI-12", "domain": "ci", "title": "Échecs", "note": "NV", "evidence": ["gh indisponible"]}]}))
        m = subprocess.run([sys.executable, DETECT, "--merge", out], capture_output=True, text=True, check=True).stdout
        assert "dont 2 CI, 1 TESTS" in m and "lots traités 1/" in m and "None" not in m, m  # CI-04 conforme : pas un constat
        cons = json.loads((out / "consolide.json").read_text())["constats"]
        k = cons[0]
        assert k["source"] == "L2+L3" and k["nxm"] and lines["id"] in k["couche3"], k
        assert k["raccords"][0]["id"] == lines["id"] and "Combien de lignes par écran ?" in k["questions"], k
        gha = next(c for c in cons if c["rules"] == ["CI-02"])
        assert next(c for c in cons if c["rules"] == ["TEST-E4"])["source"] == "TESTS", cons
        assert gha["spec_file"].endswith("green-ci.json") and gha["spec_index"] == 0, gha  # pour qu'un « Justifié » passe à 2
        assert gha["source"] == "CI" and (gha["file"], gha["line"], gha["impact"]) == (".github/workflows/ci.yml", 24, "élevé"), gha

# --- modèles ORM du projet : leurs méthodes statiques sont des requêtes (COM-02 et I/O de la couche 2) ---
from detect import model_rx, orm_models  # noqa: E402

DECLS = [("js", "const Order = mongoose.model('Order', schema);\nmodule.exports = { Product: model<IP>('Product', s) };\n"
                "class User extends Model {}\nconst Tag = sequelize.define('Tag', {});\ncustomElements.define('x-foo', X);\n"),
         ("py", "class Tweet(Model):\n    pass\nclass Item(BaseModel):\n    pass\nclass Doc(me.Document):\n    pass\n")]
models = orm_models(DECLS)
assert models == {"js": {"Order", "Product", "User", "Tag"}, "py": {"Tweet", "Doc"}}, models
ORM_CASES = {
    "routes.js": ("js", """
async function enrich(lines, users) {
  for (const l of lines) {
    l.product = await Product.findOne({ _id: l.productId });
  }
  users.forEach(u => Tag.findAll({ where: { userId: u.id } }));
  const all = await Order.find({});
}""", {("COM-02", 4), ("COM-02", 6)}),
    "feed.py": ("py", """
def feed(users):
    for u in users:
        tweets = Tweet.select().where(Tweet.user == u)
        item = Item.get(u.id)
""", {("COM-02", 4)}),
    "Svc.cs": ("cs", """
class Svc {
    void Run(List<int> ids) {
        foreach (var id in ids)
        {
            var o = _appDbContext.Orders.Where(x => x.Id == id).ToList();
        }
    }
}""", {("COM-02", 6)}),
}
with tempfile.TemporaryDirectory() as tmp:
    for name, (lang, code, want) in ORM_CASES.items():
        f = Path(tmp) / name
        f.write_text(code)
        got = {(h["rule"], h["line"]) for h in scan_file(f, lang, models=model_rx(models, lang)) if h["rule"] == "COM-02"}
        if got != want:
            failed = True
            print(f"ÉCHEC modèles ORM {name} : attendu {sorted(want)}, obtenu {sorted(got)}")

# --- N+1 implicites : relations paresseuses (COM-15) ---
from detect import lazy_rx, orm_relations  # noqa: E402

RELS = [("py", """
class Order(Base):
    items = relationship("Item")
    tags: Mapped[list["Tag"]] = relationship("Tag", lazy="selectin")
    owner = relationship("User", backref=backref("orders", lazy="dynamic"))
class Comment(models.Model):
    post = models.ForeignKey(Post, related_name="comments", on_delete=models.CASCADE)
    author = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
"""), ("java", """
    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "customer_id")
    private Customer customer;
    @OneToMany(mappedBy = "order")
    private List<Line> lines;
    @ManyToOne(fetch = FetchType.EAGER)
    private Shop shop;
"""), ("cs", "public virtual Customer Customer { get; set; }\npublic virtual ICollection<Line> Lines { get; set; }\n"),
        ("js", "Order.belongsTo(Customer);\nOrder.hasMany(Line, { as: 'lines' });\n")]
rels = orm_relations(RELS)
assert rels == {"py": {"items", "owner", "orders", "post", "comments", "author"}, "java": {"customer", "lines"},
                "cs": {"Customer", "Lines"}, "js": {"Customer", "Line", "lines"}}, rels
LAZY_CASES = {
    "views.py": ("py", """
def report(request, orders, posts):
    for o in orders:
        total = len(o.items)
        o.owner = request.user
        n = o.owner_id + request.user.id
        tags = o.tags
    for p in posts:
        c = p.comments.count()
        k = p.comment_set.filter(ok=True)
    name = orders[0].items
""", {("COM-15", 4), ("COM-15", 9), ("COM-15", 10)}),
    "Report.java": ("java", """
class Report {
    void run(List<Order> orders) {
        for (Order o : orders) {
            String n = o.getCustomer().getName();
            Shop s = o.getShop();
        }
    }
}""", {("COM-15", 5)}),
    "Report.cs": ("cs", """
class Report {
    void Run(List<Order> orders) {
        foreach (var o in orders)
        {
            var n = o.Customer.Name + o.Lines.Count;
        }
    }
}""", {("COM-15", 6)}),
    "report.js": ("js", """
async function run(orders) {
  for (const o of orders) {
    const c = await o.getCustomer();
    const ls = await o.getLines();
  }
}""", {("COM-15", 4), ("COM-15", 5)}),
}
with tempfile.TemporaryDirectory() as tmp:
    for name, (lang, code, want) in LAZY_CASES.items():
        f = Path(tmp) / name
        f.write_text(code)
        got = {(h["rule"], h["line"]) for h in scan_file(f, lang, lazy=lazy_rx(rels, lang)) if h["rule"] == "COM-15"}
        if got != want:
            failed = True
            print(f"ÉCHEC relations paresseuses {name} : attendu {sorted(want)}, obtenu {sorted(got)}")

# --- N+1 implicites en couche 2 : accès paresseux dans une fonction appelée par élément, résolveurs GraphQL ---
RESOLVER = """
@Resolver(() => Order)
export class OrderResolver {
  @ResolveField()
  async customer(@Parent() o: Order) {
    return this.customerRepository.findOne({ where: { id: o.customerId } });
  }

  @ResolveField()
  async shop(@Parent() o: Order) {
    return this.shopLoader.load(o.shopId);
  }
}
"""
SERIALIZE = """
class Order(Base):
    customer = relationship("Customer")

def serialize(o):
    return {"customer": o.customer.name}

@router.get("/orders")
def list_orders(db):
    return [serialize(o) for o in db.query(Order).all()]
"""
with tempfile.TemporaryDirectory() as tmp:
    for d, name, code in [("gql", "order.resolver.ts", RESOLVER), ("api", "orders.py", SERIALIZE)]:
        (Path(tmp) / d).mkdir()
        (Path(tmp) / d / name).write_text(code)
    r = json.loads(subprocess.run([sys.executable, DETECT, tmp, "--json"], capture_output=True, text=True).stdout)
    gql = [c for c in r["chains"] if c.get("implicit")]
    assert [(c["loop"]["function"], c["path"][-1]["io"]) for c in gql] == [("customer", "db")], r["chains"]  # shop : DataLoader
    ser = next((c for c in r["chains"] if c["call"] == "serialize"), None)
    assert ser and ser["entries"] == ["GET /orders"] and "o.customer" in ser["path"][-1]["text"], r["chains"]
    assert r["stack"]["orm_relations"] == 1, r["stack"]

# --- connecteur : fins de flux en base, par service, sans secret ---
ORDERS = """
@Controller('orders')
export class OrdersController {
  @Post()
  async create(@Body() dto) {
    const o = await this.orderRepository.save(dto);
    for (const l of dto.lines) {
      await this.lineRepository.insert(l);
    }
    return o;
  }

  @Get()
  async list() {
    return this.db.query("SELECT id FROM orders");
  }
}
"""
COMPOSE_YML = """services:
  orders:
    build: ./orders
    environment:
      DATABASE_URL: postgres://app:pa55word@db:5432/shop
  billing:
    build:
      context: ./billing
    environment:
      - DATABASE_URL=postgres://app:pa55word@db:5432/shop
  db:
    image: postgres:16
"""
with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outdir:
    root = Path(tmp)
    for d, name, code in [("orders", "orders.controller.ts", ORDERS),
                          ("billing", "invoices.ts", "@Get('invoices')\nasync invoices() {\n  return this.invoiceRepository.find();\n}\n")]:
        (root / d).mkdir()
        (root / d / "package.json").write_text('{"dependencies": {"pg": "8"}}')
        (root / d / name).write_text(code)
    (root / "docker-compose.yml").write_text(COMPOSE_YML)
    cfile = Path(outdir) / "out" / "db-connecteur.json"  # dossier pas encore créé, comme avec --batch <out>
    subprocess.run([sys.executable, DETECT, root, "--connecteur", cfile], capture_output=True, check=True)
    raw = cfile.read_text()
    assert "pa55word" not in raw and "app:" not in raw, raw  # jamais d'identifiants
    c = json.loads(raw)
    assert c["format"] == "greenskill.db-connecteur/1", c
    ent = {(e["service"], e["entite"]): e for e in c["entites"]}
    assert set(ent) == {("orders", "Order"), ("orders", "Line"), ("billing", "Invoice")}, ent
    order, line = ent[("orders", "Order")], ent[("orders", "Line")]
    assert order["noms_vus"] == ["Order", "orders"] and (order["lectures"], order["ecritures"]) == (1, 1), order
    assert line["en_boucle"] and line["chaines"] and line["points_entree"] == ["POST /orders"], line
    assert order["base"] == {"type": "postgres", "hote": "db", "nom": "shop", "source": "docker-compose.yml"}, order
    assert order["metier"] is None and order["agregat"] is None, order  # à remplir par l'agent
    assert c["bases_partagees"] == [{"base": {"type": "postgres", "hote": "db", "nom": "shop"},
                                     "services": ["billing", "orders"]}], c["bases_partagees"]
    assert c["bases_docker_compose"] == [{"type": "postgres", "service_compose": "db", "source": "docker-compose.yml"}], c
    assert c["co_acces"] == [{"service": "orders", "point_entree": "POST /orders", "lues": [],
                              "ecrites": ["Line", "Order"]}], c["co_acces"]
    bad = subprocess.run([sys.executable, DETECT, root, "--connecteur", root / "c.json"], capture_output=True, text=True)
    assert bad.returncode != 0 and "dans la cible" in bad.stderr, bad

with tempfile.TemporaryDirectory() as tmp:  # un seul paquet : pas de couche 3, même avec --projet
    (Path(tmp) / "package.json").write_text("{}")
    (Path(tmp) / "a.ts").write_text(FRONT_SCREEN)
    out = subprocess.run([sys.executable, DETECT, tmp, "--projet"], capture_output=True, text=True).stdout
    assert "couche 3 : non lancée" in out, out

# --- Flask-SQLAlchemy + marshmallow (retour terrain flask-realworld) : modèles à bases multiples, Model.query,
#     N+1 implicite d'un sérialiseur many=True, verbes Flask, imports, Active Record, CI CircleCI/Travis ---
FLASK = {
    "database.py": "Model = db.Model\nBase = declarative_base()\nclass CRUDMixin(Model):\n    def save(self):\n"
                   "        db.session.add(self)\n",
    "models.py": """from app.database import Model, SurrogatePK, Base
class Profile(Model, SurrogatePK):
    __tablename__ = 'profile'
    user = relationship('User', backref=db.backref('profile', uselist=False))
    @property
    def name(self):
        return self.user.name
class Article(SurrogatePK, Model):
    author = relationship('Profile')
    likers = relationship('Profile', secondary=likes, lazy='dynamic')
    @property
    def likes(self):
        return len(self.likers.all())
class Legacy(Base):
    id = Column(Integer, primary_key=True)
""",
    "serializers.py": """class ProfileSchema(Schema):
    name = fields.Str()
    password = fields.Str(load_only=True)
class ArticleSchema(Schema):
    author = fields.Nested(ProfileSchema)
    likes = fields.Int()
    title = fields.Str()
class ArticlesSchema(ArticleSchema):
    pass
articles_schema = ArticlesSchema(many=True)
article_schema = ArticleSchema()
""",
    "views.py": """from app.models import Article
@bp.route('/api/articles', methods=('GET',))
@marshal_with(articles_schema)
def list_articles():
    return Article.query.limit(20).all()

@bp.route('/api/articles/<slug>')
@marshal_with(article_schema)
def one(slug):
    return Article.query.filter_by(slug=slug).first()

@bp.route('/api/articles', methods=('POST',))
def create():
    article = Article()
    article.save()
    return ArticlesSchema(many=True).dump([article])
""",
}
with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outdir:
    root = Path(tmp)
    (root / "requirements.txt").write_text("flask\nsqlalchemy\nmarshmallow\n")
    for name, code in FLASK.items():
        (root / name).write_text(code)
    (root / ".circleci").mkdir()
    (root / ".circleci" / "config.yml").write_text("version: 2\n")
    (root / ".travis.yml").write_text("language: python\n")
    cfile = Path(outdir) / "c.json"
    r = json.loads(subprocess.run([sys.executable, DETECT, root, "--json", "--connecteur", cfile],
                                  capture_output=True, text=True).stdout)
    assert r["stack"]["orm_models"] == 3 and r["stack"]["ci"] == ["circleci", "travis"], r["stack"]  # CRUDMixin exclu
    ser = {c["loop"]["function"]: c for c in r["chains"] if (c.get("implicit") or "").startswith("sérialiseur")}
    assert set(ser) == {"list_articles", "create"}, r["chains"]  # one : many=False ; instance de module : pas un dump
    lst = ser["list_articles"]
    assert lst["entries"] == ["GET /api/articles"], lst  # verbe lu dans methods=
    assert [x.split(" →")[0] for x in lst["champs"]] == ["author", "author.name", "likes"], lst["champs"]
    assert any(h["rule"] == "PY-08" and h["line"] == 13 for h in r["results"]), r["results"]  # len(x.all())
    c = json.loads(cfile.read_text())
    ent = {e["entite"]: e for e in c["entites"]}
    assert {"Article", "likes"} <= set(ent) and ent["Article"]["ecritures"] == 1, ent  # Article.query, article.save()
    assert not any("import" in a["texte"] for s in c["services"] for a in s["acces_non_attribues"]), c["services"]

# --- MyBatis : interfaces @Mapper (XML ou annotations) = accès base ; tables lues dans le SQL ---
MYBATIS = {
    "src/main/java/io/x/TagReadService.java": """package io.x;
@Mapper
public interface TagReadService {
  List<String> all();
}
""",
    "src/main/java/io/x/ArticleMapper.java": """package io.x;
@Mapper
public interface ArticleMapper {
  @Insert("insert into article_tags (article_id, tag_id) " + "values (#{a}, #{t})")
  void link(@Param("a") String a, @Param("t") String t);
}
""",
    "src/main/resources/mapper/TagReadService.xml": """<?xml version="1.0" encoding="UTF-8" ?>
<mapper namespace="io.x.TagReadService">
  <sql id="cols">select T.name</sql>
  <select id="all" resultType="string">
    <include refid="cols"/> from tags T left join article_tags AT on AT.tag_id = T.id
  </select>
</mapper>
""",
    "src/main/resources/mapper/TransferData.xml": """<mapper namespace="transfer.data">
  <resultMap id="tagData" type="io.x.Tag"><id column="id" property="id"/></resultMap>
</mapper>
""",
    "src/main/java/io/x/TagsService.java": """package io.x;
@Service
public class TagsService {
  private TagReadService tags;
  private ArticleMapper articleMapper;
  public void run(List<String> ids) {
    for (String id : ids) {
      tags.all();
      articleMapper.link(id, id);
      String data = id;
      data.toString();
    }
  }
}
""",
}
with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outdir:
    root = Path(tmp)
    for name, code in MYBATIS.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(code)
    cfile = Path(outdir) / "c.json"
    r = json.loads(subprocess.run([sys.executable, DETECT, root, "--json", "--connecteur", cfile],
                                  capture_output=True, text=True).stdout)
    assert r["stack"]["mybatis_mappers"] == 2, r["stack"]
    com02 = {h["text"] for h in r["results"] if h["rule"] == "COM-02"}
    assert com02 == {"tags.all();", "articleMapper.link(id, id);"}, com02  # « link » : pas un verbe BDD ; data : pas un mapper
    c = json.loads(cfile.read_text())
    ent = {e["entite"]: e for e in c["entites"]}
    assert set(ent) == {"tags", "article_tags"}, ent
    assert ent["tags"]["lectures"] == 1 and ent["tags"]["ecritures"] == 0 and ent["tags"]["en_boucle"], ent["tags"]
    assert ent["article_tags"]["lectures"] == 1 and ent["article_tags"]["ecritures"] == 1, ent["article_tags"]
    assert not any(s["acces_non_attribues"] for s in c["services"]), c["services"]

# --- schéma et SQL : index manquants (COM-17), pagination sans ordre (COM-19) ---
SCHEMA = {
    "db/migration/V1__init.sql": """create table users (id varchar(255) primary key, username varchar(255) UNIQUE, bio text);
create table articles (
  id varchar(255) primary key,
  user_id varchar(255),
  title varchar(255),
  created_at TIMESTAMP NOT NULL
);
create table favorites (
  article_id varchar(255) not null,
  user_id varchar(255) not null,
  primary key(article_id, user_id)
);
create table tags (id varchar(255) primary key, name varchar(255) not null, uuid varchar(36));
-- create table ghost (owner_id int);
""",
    "db/migration/V2__idx.sql": "create index if not exists idx_fav_user on favorites(user_id);\n",
    "mapper/ArticleMapper.xml": """<mapper namespace="io.x.ArticleMapper">
    <update id="update">
        update articles <set><if test="title != null">title = #{title},</if></set> where id = #{id}
    </update>
    <select id="byTag" resultType="string">
        select A.id from articles A left join tags T on T.name = #{tag} order by A.created_at desc limit #{n}
    </select>
    <select id="feed" resultType="string">
        select id from articles where user_id = #{u} limit #{offset}, #{n}
    </select>
    <select id="one" resultType="string">select id from articles where user_id = #{u} limit 1</select>
</mapper>""",
    "models.py": """from sqlalchemy import Column, ForeignKey, Integer, String, Table
assoc = Table("assoc",
              Column("left_id", Integer, ForeignKey("users.id"), primary_key=True),
              Column("right_id", Integer, ForeignKey("tags.id"), primary_key=True))
def ref(table):
    return Column(ForeignKey(table + ".id"))
class Post(Model):
    __tablename__ = "posts"
    id = Column(Integer, primary_key=True)
    owner_id = ref("users")
    slug = Column(String, unique=True)
    status = Column(String)
    rank = Column(Integer, index=True)
    def run(self, q):
        Post.query.filter_by(status=q).first()
        Post.query.order_by(Post.rank).limit(10).all()
        Post.query.filter(Post.slug == q).limit(5).all()
        rows = Post.query.order_by(Post.id)
        return rows.limit(20).all()
""",
}
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for name, code in SCHEMA.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(code)
    r = json.loads(subprocess.run([sys.executable, DETECT, root, "--json"], capture_output=True, text=True).stdout)
    got = {(Path(h["file"]).name, h["line"], h["rule"]) for h in r["results"] if h["rule"] in ("COM-17", "COM-19")}
    want = {("V1__init.sql", 4, "COM-17"),      # articles.user_id : clé étrangère (nom)
            ("V1__init.sql", 6, "COM-17"),      # articles.created_at : tri
            ("V1__init.sql", 13, "COM-17"),     # tags.name : jointure ; uuid n'est pas une clé étrangère
            ("ArticleMapper.xml", 9, "COM-19"),  # feed : LIMIT sans ORDER BY (limit 1 : rien)
            ("models.py", 4, "COM-17"),         # assoc.right_id : 2e colonne de la clé primaire
            ("models.py", 10, "COM-17"),        # owner_id = ref(...) : assistant de clé étrangère sans index
            ("models.py", 12, "COM-17"),        # status : filter_by ; slug unique, rank indexé : rien
            ("models.py", 17, "COM-19")}        # .limit sans order_by ; rows est triée : rien
    # favorites.user_id : couvert par V2 ; favorites.article_id : tête de clé primaire ; title : affecté (SET), pas filtré
    if got != want:
        failed = True
        print(f"FAIL schéma : manquants {sorted(want - got)}, en trop {sorted(got - want)}")

# --- couche 3 étendue : URL construites avec les constantes du projet, hôte = service, PathPrefix, files de messages ---
TIERS = {
    "front/package.json": "{}",
    "front/endpoints.js": 'module.exports = { cartsUrl: util.format("http://carts%s/carts", domain), userUrl: "http://user" };\n',
    "front/cart.js": """function sync(ids) {
  for (const id of ids) {
    var options = {
      uri: endpoints.cartsUrl + "/" + id + "/items",
      method: 'POST',
    };
    request(options, function (e, r, b) {});
    request(endpoints.userUrl + "/customers/" + id + "/cards", function (e, r, b) {});
  }
}
""",
    "carts/pom.xml": "",
    "carts/ItemsController.java": """@RequestMapping(value = "/carts/{customerId}/items")
class ItemsController {
    @RequestMapping(method = RequestMethod.GET)
    public List<Item> getItems(String customerId) { return repo.findAll(); }
    @RequestMapping(method = RequestMethod.POST)
    public Item addToCart(String customerId, Item item) {
        for (Item i : items) { itemRepository.save(i); }
        return item;
    }
}
""",
    "other/pom.xml": "",
    "other/Items.java": """class Items {
    @PostMapping("/carts/{id}/items")
    public Item add(String id) { for (Item i : x) { repo.save(i); } return null; }
}
""",
    "user/go.mod": "module user\n",
    "user/transport.go": """package user
func MakeHandler() {
	r.Methods("GET").PathPrefix("/customers").Handler(httptransport.NewServer(e.GetEndpoint))
}
""",
    "ship/pom.xml": "",
    "ship/Shipping.java": """class Shipping {
    static final String QUEUE = "shipping-task";
    @PostMapping("/shipping")
    public void post(List<Shipment> all) {
        for (Shipment s : all) { rabbitTemplate.convertAndSend(QUEUE, s); }
    }
}
""",
    "worker/pom.xml": "",
    "worker/Consumer.java": """class Consumer {
    @RabbitListener(queues = "shipping-task")
    public void handle(Shipment s) { for (Line l : s.lines) { lineRepository.save(l); } }
}
""",
}
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for name, code in TIERS.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(code)
    x = json.loads(subprocess.run([sys.executable, DETECT, root, "--json", "--projet"], capture_output=True, text=True).stdout)["xflows"]
    got = {(l["kind"], Path(l["client"]["file"]).name, l["client"]["line"], l["route"], l["handler"]["function"]) for l in x["links"]}
    want = {("http", "cart.js", 7, "POST /carts/{customerid}/items", "addToCart"),  # options.uri + method, hôte carts : pas other/
            ("http", "cart.js", 8, "GET /customers/**", "<GET /customers/**>"),    # hôte user, PathPrefix
            ("message", "Shipping.java", 5, "file shipping-task", "handle")}     # constante QUEUE → @RabbitListener
    got = {(k, f, n, r.lower(), h) for k, f, n, r, h in got}
    want = {(k, f, n, r.lower(), h) for k, f, n, r, h in want}
    if got != want:
        failed = True
        print(f"FAIL couche 3 étendue : manquants {sorted(want - got)}, en trop {sorted(got - want)}")
    assert x["stats"]["built_url"] == 2 and x["stats"]["messages_linked"] == 1, x["stats"]

sys.exit(1 if failed else print("ok"))
