#!/usr/bin/env python3
"""Génère index.html et README.md depuis <projet>/meta.json et <projet>/results/*.json (stdlib seule).
Ajouter un projet : un dossier avec meta.json et results/, puis `python3 build.py`."""
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MINUS = "−"


def fr(x, d=1):
    s = f"{x:.{d}f}".replace(".", ",")
    return s[:-2] if d and s.endswith(",0") else s


def pct(a, b):
    if not a:
        return "="
    exact = (b - a) / a * 100
    p = round(exact)
    if p == -100 and b:  # 13 601 → 47 ms n'est pas −100 %
        return f"{MINUS}{fr(abs(exact))} %"
    return "=" if p == 0 else f"{MINUS if p < 0 else '+'}{abs(p)} %"


def load():
    projects = []
    for meta in sorted(ROOT.glob("*/meta.json")):
        m = json.loads(meta.read_text())
        res = meta.parent / "results"
        m["dir"] = meta.parent.name
        # unité de mesure et nature des accès en base ; défauts = les applications monolithes à base SQL
        m.setdefault("unite", "requête"); m.setdefault("unites", "requêtes"); m.setdefault("base", "requêtes SQL")
        m.setdefault("base_court", "SQL"); m.setdefault("latence_route", "Latence p95 côté serveur")
        m["r"] = {k: json.loads((res / v).read_text()) for k, v in m["comparaison"].items() if k != "debit"}
        m["cap"] = {k: json.loads((res / v).read_text()) for k, v in m["capacite"].items() if k != "debit"}
        cpu = lambda r: sum(r[f] for f in m["cpu"])  # noqa: E731
        m["cpu_avant"], m["cpu_apres"] = cpu(m["r"]["avant"]), cpu(m["r"]["apres"])
        m["cpu_cap"] = (cpu(m["cap"]["avant"]), cpu(m["cap"]["apres"]))
        m["rows"] = [(label, m["r"]["avant"]["par_route"].get(route), m["r"]["apres"]["par_route"].get(route))
                     for route, label in m["routes"].items()]
        m["rows"] = [(l, a, b) for l, a, b in m["rows"] if a and b]
        projects.append(m)
    return sorted(projects, key=lambda m: m["ordre"])


# ---------- HTML ----------

def nice_max(v):
    for mag in (1, 10, 100, 1000, 10000):
        for step in (1, 2, 2.5, 5, 10):
            if step * mag >= v:
                return step * mag
    return v


def esc(s):
    return html.escape(str(s))


def dumbbell(rows, unit, big=False):
    """Avant → après, une ligne par élément : rows = [(libellé, avant, après)]. HTML en %, texte à taille réelle."""
    vmax = nice_max(max(max(a, b) for _, a, b in rows) or 1)
    pos = lambda v: f"{100 * v / vmax:.2f}%"  # noqa: E731
    ticks = "".join(f'<span style="left:{25 * i}%">{fr(vmax * i / 4, 0 if vmax >= 40 else 1)}</span>' for i in range(5))
    out = [f'<div class="db{" big" if big else ""}"><div class="db-axis"><span></span><span class="ticks">{ticks}</span><span></span></div>']
    for label, a, b in rows:
        lo, hi = sorted((a, b))
        right = f'<span class="db-delta">{pct(a, b)}</span>'
        sub = f'<span class="db-fig">{fr(a)} → <b>{fr(b)}</b> {unit}</span>' if big else ""
        out.append(f'<div class="db-row" tabindex="0" data-tip="{esc(f"{label} : {fr(a)} → {fr(b)} {unit} ({pct(a, b)})")}">'
                   f'<span class="db-lab">{esc(label)}{sub}</span><span class="db-track">'
                   f'<i class="db-link" style="left:{pos(lo)};width:calc({pos(hi)} - {pos(lo)})"></i>'
                   f'<i class="dot before" style="left:{pos(a)}"></i><i class="dot after" style="left:{pos(b)}"></i></span>'
                   f'<span class="db-right">{right}</span></div>')
    out.append("</div>")
    return "".join(out)


def chart(title, note, rows, unit):
    table = "".join(f"<tr><td>{esc(l)}</td><td>{fr(a)}</td><td>{fr(b)}</td><td>{pct(a, b)}</td></tr>" for l, a, b in rows)
    return (f'<figure class="chart"><figcaption><h3>{esc(title)}</h3><p class="note">{esc(note)}</p></figcaption>'
            f'{dumbbell(rows, unit)}<details><summary>Tableau</summary><div class="scroll"><table><thead><tr><th>Route</th>'
            f'<th>Avant</th><th>Après</th><th>Écart</th></tr></thead><tbody>{table}</tbody></table></div></details></figure>')


def stages(m):
    """Projets mesurés en deux temps : CPU par requête avant, après le code, après le code et les index."""
    if "etape" not in m["r"]:
        return ""
    vals = [(n, sum(m["r"][k][f] for f in m["cpu"])) for n, k in
            (("Avant", "avant"), ("Code corrigé", "etape"), ("Code et index", "apres"))]
    vmax = nice_max(vals[0][1])
    rows = "".join(f'<div class="st-row" tabindex="0" data-tip="{esc(f"{n} : {fr(v)} ms de CPU par requête ({pct(vals[0][1], v)})")}">'
                   f'<span class="db-lab">{n}</span><span class="st-track"><i class="st-bar{" first" if i == 0 else ""}" '
                   f'style="width:{100 * v / vmax:.2f}%"></i></span><span class="st-val">{fr(v)} ms</span></div>'
                   for i, (n, v) in enumerate(vals))
    return (f'<figure class="chart"><figcaption><h3>Le code fait l\'essentiel, les index finissent le travail</h3>'
            f'<p class="note">CPU par requête à {m["comparaison"]["debit"]}, code et index mesurés séparément.</p></figcaption>'
            f'<div class="st">{rows}</div></figure>')


def capacity_note(m):
    """Au débit de capacité, le CPU par requête n'est comparable que si l'avant n'était pas saturé (file d'attente)."""
    ca, cb = m["cap"]["avant"], m["cap"]["apres"]
    lost = f"{m['unites']} perdues {ca['k6_iterations_ratees']} → {cb['k6_iterations_ratees']}"
    if ca["k6_iterations_ratees"]:
        return lost + ", l'original était saturé"
    return lost + f", CPU par {m['unite']} {pct(*m['cpu_cap'])}"


def figure(label, a, b, unit, note=""):
    return (f'<div class="fig"><p class="fig-l">{esc(label)}</p><p class="fig-v"><span class="was">{fr(a)}</span> → '
            f'<b>{fr(b)}</b><small>{unit}</small></p><p class="fig-d"><b>{pct(a, b)}</b>{("  " + esc(note)) if note else ""}</p></div>')


def project_html(m):
    a, b, ca, cb = m["r"]["avant"], m["r"]["apres"], m["cap"]["avant"], m["cap"]["apres"]
    d, c = m["comparaison"]["debit"], m["capacite"]["debit"]
    figs = [figure(f"CPU par {m['unite']}", m["cpu_avant"], m["cpu_apres"], " ms", f"à {d}"),
            figure("Latence p95 client", a["k6_p95_ms"], b["k6_p95_ms"], " ms", f"à {d}"),
            figure(f"Latence p95 à {c}", ca["k6_p95_ms"], cb["k6_p95_ms"], " ms", capacity_note(m))]
    figs += [figure(t["titre"], t["avant"], t["apres"], t["unite"], t["note"]) for t in m["extra_tuiles"]]
    sql = [(l, x["sql_par_req"], y["sql_par_req"]) for l, x, y in m["rows"]]
    p95 = [(l, x["p95_ms"], y["p95_ms"]) for l, x, y in m["rows"]]
    links = "".join(f'<a href="{m["dir"]}/{f}">{n}</a>' for f, n in
                    (("rapport-audit.md", "Rapport d'audit"), ("changements.diff", "Diff du code"), ("bench/", "Banc"),
                     ("results/", "Mesures brutes"), ("snapshots/", "Instantanés")))
    return f"""
<section class="glass proj" id="{m['dir']}">
 <header class="proj-head">
  <h2>{esc(m['nom'])} <span class="size">{esc(m['taille'].lower())}</span></h2>
  <dl class="meta"><dt>Dépôt</dt><dd><a href="{m['depot']}">{esc(m['depot'].split('github.com/')[-1])}</a></dd>
  <dt>État</dt><dd>{esc(m['etat'])}</dd><dt>Stack</dt><dd>{esc(m['stack'])}</dd></dl>
 </header>
 <div class="figs">{''.join(figs)}</div>
 <div class="charts">
  {chart(m['base'][0].upper() + m['base'][1:] + ' par appel', m.get('base_note', f'Par route, à {d}, moyenne sur le run.'), sql, m['base'].split()[0])}
  {chart(m['latence_route'], f'Par route, à {d}, en ms. Sous 15 ms, quelques ms d’écart restent du bruit (un seul run).', p95, 'ms')}
  {stages(m)}
 </div>
 <div class="cols">
  <div><h3>Ce qui a été corrigé</h3><ul>{''.join(f'<li>{esc(x)}</li>' for x in m['corrections'])}</ul></div>
  <div><h3>Comment on sait que rien n'a cassé</h3><ul><li>{esc(m['tests'])}</li><li>{esc(m['verification'])}</li>
  <li>{esc(m['banc'])}</li></ul><nav class="links">{links}</nav></div>
 </div>{notes(m)}
</section>"""


def notes(m):
    """Bloc facultatif : ce que le run a appris (version du skill, limites d'une correction, lacunes du skill)."""
    if not m.get("notes"):
        return ""
    return "".join(f'\n <div class="cols notes"><div><h3>{esc(t)}</h3><ul>{"".join(f"<li>{esc(x)}</li>" for x in xs)}</ul></div></div>'
                   for t, xs in m["notes"].items())


CSS = """
/* VOICE travail : un bilan montré à des collègues, sobre et dense
   IDEA un rapport d'audit sous verre, posé sur un fond vert, la couleur de la sobriété
   PICTURE grands haltères avant → après du CPU par requête, un par projet, les chiffres en bout de ligne
   COLOUR fond vert prairie et menthe, verre blanc dépoli, encre vert-noir, accent vert profond ; nuit forêt
   TYPE Inter Tight 700 pour les titres, Inter pour le texte
   LAYOUT laptop : constat et chiffres clés en tête sur deux colonnes, haltères pleine largeur dessous ; téléphone : une colonne */
:root{color-scheme:light dark;
--bg:light-dark(#e3eee0,#0a140f);
--f1:light-dark(#8fd16b,#1a5532);--f2:light-dark(#5fc4aa,#0f4a45);--f3:light-dark(#c2e486,#294d14);
--glass:light-dark(rgba(255,255,255,.58),rgba(18,31,25,.60));
--glass-solid:light-dark(#f4f8f3,#17241d);
--edge:light-dark(rgba(255,255,255,.80),rgba(255,255,255,.10));
--sheen:light-dark(rgba(255,255,255,.90),rgba(255,255,255,.06));
--hair:light-dark(rgba(16,40,28,.12),rgba(255,255,255,.10));
--grid:light-dark(rgba(16,40,28,.10),rgba(255,255,255,.08));
--ink:light-dark(#10241a,#e6efe8);--ink2:light-dark(#46594e,#a3b6aa);
--accent:light-dark(#0f6e36,#5fd08a);
--before:light-dark(#66b37e,#2a7a4a);--after:light-dark(#0f6e36,#5fd08a)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
html{background:var(--bg)}
body{margin:0;color:var(--ink);font:16px/1.55 Inter,system-ui,-apple-system,"Segoe UI",sans-serif;overflow-x:clip;
background:radial-gradient(60vw 50vw at 0% 0%,var(--f1),transparent 70%),radial-gradient(55vw 45vw at 100% 20%,var(--f2),transparent 70%),
radial-gradient(70vw 50vw at 40% 100%,var(--f3),transparent 70%),var(--bg);background-attachment:fixed;min-height:100vh}
main{max-width:1240px;margin:0 auto;padding:clamp(20px,4vw,48px) max(16px,4vw) 64px;display:grid;gap:20px}
a{color:inherit;text-underline-offset:3px}
h1,h2,h3{font-family:"Inter Tight",Inter,system-ui,sans-serif;letter-spacing:-.02em;line-height:1.08;margin:0}
h1{font-size:clamp(32px,4.6vw,52px);font-weight:700}h2{font-size:28px;font-weight:700}h3{font-size:17px;font-weight:650;line-height:1.3}
p{margin:0}
.glass{background:var(--glass);-webkit-backdrop-filter:blur(22px) saturate(150%);backdrop-filter:blur(22px) saturate(150%);
border:1px solid var(--edge);border-radius:22px;box-shadow:inset 0 1px 0 var(--sheen);padding:clamp(18px,2.6vw,32px)}
@supports not ((backdrop-filter:blur(1px)) or (-webkit-backdrop-filter:blur(1px))){.glass{background:var(--glass-solid)}}
.top{display:grid;gap:28px}
@media(min-width:900px){.top{grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);align-items:end}}
.lede{font-size:17px;color:var(--ink2);margin-top:14px;max-width:62ch}
.keys{display:grid;gap:0;border-top:1px solid var(--hair)}
.key{display:grid;grid-template-columns:auto minmax(0,1fr);gap:4px 16px;align-items:baseline;padding:12px 0;border-bottom:1px solid var(--hair)}
.key b{font-family:"Inter Tight",Inter,sans-serif;font-size:30px;letter-spacing:-.02em;white-space:nowrap;color:var(--accent)}
.key span{color:var(--ink2);font-size:14px}
.picture h2{font-size:22px}.picture .note{margin-top:6px}
.note{color:var(--ink2);font-size:14px}
.legend{display:flex;gap:16px;font-size:14px;color:var(--ink2);margin:14px 0 4px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:0}
.legend .b{background:var(--before)}.legend .a{background:var(--after)}
.db{display:grid;margin-top:8px}
.db-axis,.db-row,.st-row{display:grid;grid-template-columns:minmax(6.5em,10em) minmax(0,1fr) 4.5em;gap:14px;align-items:center}
.db.big .db-axis,.db.big .db-row{grid-template-columns:minmax(8em,13em) minmax(0,1fr) 5.5em}
.ticks{position:relative;height:18px;font-size:13px;color:var(--ink2);font-variant-numeric:tabular-nums}
.ticks span{position:absolute;transform:translateX(-50%)}.ticks span:first-child{transform:none}.ticks span:last-child{transform:translateX(-100%)}
.db-row,.st-row{min-height:40px;border-radius:10px;outline:none}
.db.big .db-row{min-height:64px}
.db-row:hover,.db-row:focus-visible,.st-row:hover,.st-row:focus-visible{background:var(--grid)}
.db-lab{font-size:15px;text-align:right;line-height:1.25}
.db.big .db-lab{font-size:17px;font-weight:600}
.db-track,.st-track{position:relative;height:100%;min-height:40px;
background-image:linear-gradient(to right,var(--grid) 1px,transparent 1px);background-size:25% 100%;border-right:1px solid var(--grid)}
.db-link{position:absolute;top:50%;height:3px;margin-top:-1.5px;background:var(--hair);border-radius:2px}
.db.big .db-link{height:6px;margin-top:-3px;background:linear-gradient(to right,var(--after),var(--before));opacity:.45}
.dot{position:absolute;top:50%;width:14px;height:14px;margin:-7px 0 0 -7px;border-radius:50%;box-shadow:0 0 0 2px var(--glass-solid)}
.db.big .dot{width:22px;height:22px;margin:-11px 0 0 -11px}
.dot.before{background:var(--before)}.dot.after{background:var(--after)}
.db-right{display:flex;flex-wrap:wrap;justify-content:flex-end;gap:2px 12px;align-items:baseline}
.db-delta{font-weight:650;font-variant-numeric:tabular-nums;white-space:nowrap}
.db.big .db-delta{font-family:"Inter Tight",Inter,sans-serif;font-size:30px;color:var(--accent);letter-spacing:-.02em}
.db-fig{display:block;font-size:14px;font-weight:400;color:var(--ink2);white-space:nowrap;margin-top:2px}.db-fig b{color:var(--ink)}
@media(max-width:1000px){.ticks span:nth-child(2n){display:none}}
.proj{display:grid;gap:24px}
.proj-head{display:grid;gap:12px}
@media(min-width:900px){.proj-head{grid-template-columns:minmax(0,1fr) minmax(0,1.4fr);align-items:start}}
.size{font-family:Inter,sans-serif;font-size:14px;font-weight:500;color:var(--ink2);letter-spacing:0;margin-left:6px}
.meta{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:4px 14px;margin:0;font-size:14px}
.meta dt{color:var(--ink2)}.meta dd{margin:0;overflow-wrap:anywhere}
.figs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,13em),1fr));gap:0 28px}
.fig{padding:12px 0 4px;border-top:2px solid var(--hair)}
.fig-l{font-size:14px;color:var(--ink2)}
.fig-v{font-family:"Inter Tight",Inter,sans-serif;font-size:26px;letter-spacing:-.02em;white-space:nowrap;margin-top:2px}
.fig-v .was{color:var(--ink2);font-weight:400}.fig-v b{font-weight:700}.fig-v small{font-size:15px;margin-left:2px;color:var(--ink2)}
.fig-d{font-size:14px;margin-top:2px;color:var(--ink2)}.fig-d b{color:var(--accent);font-weight:650;margin-right:6px}
.charts{display:grid;gap:24px 32px;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr))}
.chart{margin:0}.chart figcaption{margin-bottom:6px}.chart .note{margin-top:4px}
.st{display:grid;margin-top:10px}
.st-track{background-image:none;border:0;display:flex;align-items:center}
.st-bar{display:block;height:18px;border-radius:0 4px 4px 0;background:var(--after)}.st-bar.first{background:var(--before)}
.st-val{font-variant-numeric:tabular-nums;white-space:nowrap;font-weight:600}
details{margin-top:10px;font-size:14px}summary{cursor:pointer;color:var(--ink2)}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;margin-top:6px;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--hair)}th{font-weight:600;color:var(--ink2)}
td:not(:first-child),th:not(:first-child){text-align:right}
.cols{display:grid;gap:24px 32px;grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr))}
ul{margin:10px 0 0;padding-left:18px}li{margin:6px 0;font-size:15px}
.links{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.links a{font-size:14px;text-decoration:none;padding:6px 12px;border-radius:999px;border:1px solid var(--hair);background:var(--sheen)}
.links a:hover{border-color:var(--accent)}
.method{display:grid;gap:10px;font-size:15px}.method h2{font-size:22px;margin-bottom:4px}
.method code{font-size:14px}
#tip{position:fixed;pointer-events:none;background:var(--glass-solid);color:var(--ink);border:1px solid var(--hair);
border-radius:10px;padding:6px 10px;font-size:14px;display:none;max-width:320px;z-index:2}
@media(max-width:600px){.db-axis,.db-row,.st-row{grid-template-columns:minmax(0,7em) minmax(0,1fr) 4em;gap:10px}
.db.big .db-axis,.db.big .db-row{grid-template-columns:minmax(0,7em) minmax(0,1fr) 4.5em}
.db.big .db-delta{font-size:22px}.db.big .db-lab{font-size:15px}.db-lab{font-size:14px}
table{font-size:13px}th,td{padding:6px 4px}}
"""

JS = """
{const tip=document.getElementById('tip');
const show=(e,el)=>{tip.textContent=el.dataset.tip;tip.style.display='block';
 const r=el.getBoundingClientRect(),x=e?e.clientX:r.left+r.width/2,y=e?e.clientY:r.top;
 tip.style.left=Math.max(8,Math.min(x+12,innerWidth-tip.offsetWidth-8))+'px';tip.style.top=Math.max(8,y-tip.offsetHeight-10)+'px';};
const hide=()=>{tip.style.display='none'};
document.querySelectorAll('[data-tip]').forEach(el=>{el.addEventListener('mousemove',e=>show(e,el));
 el.addEventListener('focus',()=>show(null,el));el.addEventListener('mouseleave',hide);el.addEventListener('blur',hide);});}
"""


def page(projects):
    reds = sorted(-round((m["cpu_apres"] - m["cpu_avant"]) / m["cpu_avant"] * 100) for m in projects)
    n = {1: "Une application", 2: "Deux applications", 3: "Trois applications", 4: "Quatre applications"}.get(len(projects), f"{len(projects)} applications")
    span = f"{reds[0]} %" if reds[0] == reds[-1] else f"{reds[0]} à {reds[-1]} %"
    keys = []
    for m in projects:
        l, a, b = max(m["rows"], key=lambda r: r[1]["sql_par_req"] - r[2]["sql_par_req"])
        if a["sql_par_req"] >= 5 and b["sql_par_req"] <= a["sql_par_req"] / 2:
            keys.append((f"{fr(a['sql_par_req'], 0)} → {fr(b['sql_par_req'], 0)}", f"{m['base']} par appel, {l.lower()}, {m['nom']}"))
        keys += [(f"{t['avant']} → {t['apres']}", f"{t['titre'][0].lower() + t['titre'][1:]}, {m['nom']}") for t in m["extra_tuiles"]]
        if m["cap"]["avant"]["k6_iterations_ratees"]:
            keys.append((f"{m['cap']['avant']['k6_iterations_ratees']} → {m['cap']['apres']['k6_iterations_ratees']}",
                         f"{m['unites']} perdues à {m['capacite']['debit']}, {m['nom']}"))
    keys_html = "".join(f'<div class="key"><b>{esc(v)}</b><span>{esc(t)}</span></div>' for v, t in keys)
    big = dumbbell([(m["nom"] + ("" if m["unite"] == "requête" else f" (par {m['unite']})"), m["cpu_avant"], m["cpu_apres"])
                    for m in projects], "ms", big=True)
    par = "par requête" if all(m["unite"] == "requête" for m in projects) else "par requête ou page vue"
    body = "".join(project_html(m) for m in projects)
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GreenerTheStack, gains mesurés</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@600;700&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<style>{CSS}</style></head>
<body><main>
<header class="glass top">
 <div><h1>{n}, {span} de CPU en moins {par}</h1>
 <p class="lede">Projets open source peu maintenus, audités avec greenskill, corrigés, puis remesurés sous la même charge.
 Mêmes réponses JSON, mêmes tests verts.</p></div>
 <div class="keys">{keys_html}</div>
</header>
<section class="glass picture">
 <h2>CPU {par}, application et base comprises</h2>
 <p class="note">Mesuré dans le cgroup de chaque conteneur, à débit constant sous la saturation de la version d'origine.</p>
 <p class="legend"><span><i class="b"></i>Avant</span><span><i class="a"></i>Après</span></p>
 {big}
</section>
{body}
<section class="glass method"><h2>Méthode et limites</h2>
<p><b>Banc.</b> Chaque application tourne en Docker, 1 CPU par service, avec un jeu de données déterministe décrit dans sa section.
Le dépôt n'est jamais modifié pour mesurer : la latence et les accès en base par route sont relevés par une enveloppe propre au banc,
lue par Prometheus, ou par les compteurs des bases elles-mêmes.</p>
<p><b>Charge.</b> k6 à débit constant, mélange fixe de routes (pour Sock Shop, les appels API d'une page vue du navigateur). La comparaison se fait sous la saturation de
la version d'origine ; la capacité est testée à part, à un débit plus élevé.</p>
<p><b>Comportement.</b> Réponses JSON comparées avant et après, suites de tests du projet relancées.</p>
<p><b>Limites.</b> Un seul poste (Apple Silicon, Docker Desktop) et un seul run par mesure : les ordres de grandeur sont solides, pas les
décimales. Le mélange de routes est tiré au hasard à chaque run.</p>
<p class="note">Page générée par <code>python3 build.py</code> depuis <code>&lt;projet&gt;/meta.json</code> et <code>&lt;projet&gt;/results/</code>.</p>
</section></main><div id="tip" role="tooltip"></div><script>{JS}</script></body></html>"""


# ---------- Markdown ----------

def markdown(projects):
    out = ["# GreenerTheStack — benchmarks", "",
           "[← README principal](../README.md)", "",
           f"{len(projects)} projets open source peu maintenus, audités avec le plugin, corrigés puis remesurés avec le même "
           "scénario de charge (k6 + Prometheus, 1 CPU). Vue graphique : [index.html](index.html) (GitHub n'affiche pas le "
           "HTML : l'ouvrir dans un navigateur après clonage).", "",
           "| Projet | CPU par requête (ou page vue) | Latence p95 client | Capacité | Tests |", "|---|---|---|---|---|"]
    for m in projects:
        a, b, ca, cb = m["r"]["avant"], m["r"]["apres"], m["cap"]["avant"], m["cap"]["apres"]
        out.append(f"| [{m['nom']}](#{m['nom'].lower().replace(' ', '-')}) ({m['taille'].lower()}) | {fr(m['cpu_avant'])} → **{fr(m['cpu_apres'])} ms** "
                   f"({pct(m['cpu_avant'], m['cpu_apres'])}) | {fr(a['k6_p95_ms'], 0)} → **{fr(b['k6_p95_ms'], 0)} ms** | "
                   f"à {m['capacite']['debit']} : p95 {fr(ca['k6_p95_ms'], 0)} → {fr(cb['k6_p95_ms'], 0)} ms, {capacity_note(m)} | "
                   f"{m['tests']} |")
    for m in projects:
        commit = f" · commit audité [`{m['commit'][:7]}`]({m['depot']}/tree/{m['commit']})" if m.get("commit") else ""
        out += ["", f"## {m['nom']}", "", f"[{m['depot'].split('github.com/')[-1]}]({m['depot']}) · {m['etat']} · {m['stack']}{commit}", "",
                f"Mesures à {m['comparaison']['debit']} :", "", f"| Route | {m['base_court']} / appel avant | après | p95 avant | après |",
                "|---|---|---|---|---|"]
        out += [f"| {l} | {fr(a['sql_par_req'])} | **{fr(b['sql_par_req'])}** | {fr(a['p95_ms'])} ms | **{fr(b['p95_ms'])} ms** |"
                for l, a, b in m["rows"]]
        out += [f"| {t['titre']} | {t['avant']} | **{t['apres']}** | | |" for t in m["extra_tuiles"]]
        if "etape" in m["r"]:
            e = sum(m["r"]["etape"][f] for f in m["cpu"])
            out += ["", f"CPU par requête par étape : avant {fr(m['cpu_avant'])} ms → code corrigé {fr(e)} ms → code + index "
                        f"{fr(m['cpu_apres'])} ms."]
        out += ["", "Corrections :", ""] + [f"- {x}" for x in m["corrections"]]
        for t, xs in m.get("notes", {}).items():
            out += ["", f"{t} :", ""] + [f"- {x}" for x in xs]
        out += ["", f"Vérifications : {m['tests']} ; {m['verification']}.", "",
                f"Fichiers : [rapport d'audit]({m['dir']}/rapport-audit.md) · [diff du code]({m['dir']}/changements.diff) · "
                f"[banc]({m['dir']}/bench/) · [mesures brutes]({m['dir']}/results/) · [instantanés]({m['dir']}/snapshots/)"]
    out += ["", "## Rejouer un banc", "",
            "Chaque `bench/` attend le dépôt audité cloné à côté de lui, dans le dossier du projet, au commit audité "
            "(`<projet>/<dépôt>/`, par exemple `flask/flask-realworld-example-app/`). Appliquer `changements.diff` donne la version "
            "« après ».",
            "Puis, dans `<projet>/bench/` : `docker compose up -d --build`, le seed (`seed.py`, voir l'en-tête du fichier) et "
            "`python3 measure.py <label> [débit]`. Docker, k6 (lancé en conteneur) et 1 CPU libre suffisent.",
            "", "Pour un autre projet, le skill fournit les mêmes outils sous une forme générique : "
            "`greenerthestack/skills/greenskill-analyser/references/mesure.md`, `scripts/mesure_charge.py`, `assets/bench/`.",
            "", "Régénérer cette page et la vue HTML : `python3 build.py`.", ""]
    return "\n".join(out)


if __name__ == "__main__":
    ps = load()
    (ROOT / "index.html").write_text(page(ps))
    (ROOT / "README.md").write_text(markdown(ps))
    print(f"{len(ps)} projet(s) → index.html, README.md")
