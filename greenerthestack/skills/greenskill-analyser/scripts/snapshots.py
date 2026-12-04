#!/usr/bin/env python3
"""greenskill · instantanés avant/après : la preuve que le comportement est préservé (SKILL.md, étape 8).

  python3 snapshots.py take <url de base> <dossier> <chemin> [<chemin> …] [-H "Authorization: Token x"] [--post FICHIER.json]
  python3 snapshots.py diff <dossier avant> <dossier après>

take : un GET par chemin (ou un POST du corps JSON donné à tous, pour GraphQL), réponse enregistrée telle quelle
       (statut et corps) dans <dossier>/<chemin aplati>.json. À prendre sur la vraie base, seedée, avant de corriger.
diff : compare champ par champ. Pour chaque liste différente, dit si c'est le même ensemble dans un autre ordre
       (ordre non garanti : COM-19, PY-14) ou un vrai changement. Les champs d'horodatage ou de jeton qui changent à
       chaque appel (createdAt d'un objet créé pendant le test, token) sont à exclure avec --ignorer clé,clé.
Code de sortie : 0 si identiques, 1 sinon. Python stdlib.
"""
import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path


def name(path):
    return re.sub(r"[^\w.-]+", "_", path).strip("_") or "racine"


def take(a):
    out = Path(a.dossier)
    out.mkdir(parents=True, exist_ok=True)
    headers = dict(h.split(":", 1) for h in a.H)
    body = Path(a.post).read_bytes() if a.post else None
    if body:
        headers.setdefault("Content-Type", "application/json")
    for p in a.chemins:
        req = urllib.request.Request(a.url.rstrip("/") + p, data=body, headers={k.strip(): v.strip() for k, v in headers.items()})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                status, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        try:
            data = json.loads(raw)
        except ValueError:
            data = raw.decode(errors="replace")
        (out / f"{name(p)}.json").write_text(json.dumps({"chemin": p, "statut": status, "corps": data},
                                                         indent=1, ensure_ascii=False, sort_keys=True))
        print(f"{status}  {p}")


def canon(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False)


def compare(a, b, where, ignore, out):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k in ignore:
                continue
            if k not in a or k not in b:
                out.append(f"{where}.{k} : {'ajouté' if k not in a else 'retiré'}")
            else:
                compare(a[k], b[k], f"{where}.{k}", ignore, out)
    elif isinstance(a, list) and isinstance(b, list):
        strip = lambda xs: [canon(drop(x, ignore)) for x in xs]
        if strip(a) == strip(b):
            return
        if sorted(strip(a)) == sorted(strip(b)):
            out.append(f"{where} : même ensemble, ordre différent ({len(a)} éléments)")
        elif len(a) == len(b):
            for i, (x, y) in enumerate(zip(a, b)):
                compare(x, y, f"{where}[{i}]", ignore, out)
        else:
            out.append(f"{where} : {len(a)} → {len(b)} éléments")
    elif a != b:
        out.append(f"{where} : {canon(a)[:80]} → {canon(b)[:80]}")


def drop(x, ignore):
    if isinstance(x, dict):
        return {k: drop(v, ignore) for k, v in x.items() if k not in ignore}
    if isinstance(x, list):
        return [drop(v, ignore) for v in x]
    return x


def diff(a):
    before, after, ignore = Path(a.avant), Path(a.apres), set(filter(None, a.ignorer.split(",")))
    same = True
    for f in sorted(before.glob("*.json")):
        g = after / f.name
        if not g.exists():
            print(f"✘ {f.name} : absent après")
            same = False
            continue
        out = []
        compare(json.loads(f.read_text()), json.loads(g.read_text()), "", ignore, out)
        more = f"\n    … {len(out) - 8} autres écarts" if len(out) > 8 else ""
        print(f"{'✔' if not out else '✘'} {f.name}" + "".join(f"\n    {o}" for o in out[:8]) + more)
        same &= not out
    return 0 if same else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="instantanés JSON avant/après")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("take")
    t.add_argument("url")
    t.add_argument("dossier")
    t.add_argument("chemins", nargs="+")
    t.add_argument("-H", action="append", default=[], help="en-tête « Nom: valeur »")
    t.add_argument("--post", help="corps JSON envoyé en POST à chaque chemin (GraphQL)")
    d = sub.add_parser("diff")
    d.add_argument("avant")
    d.add_argument("apres")
    d.add_argument("--ignorer", default="", help="clés à ignorer partout, séparées par des virgules")
    a = ap.parse_args(argv)
    return take(a) if a.cmd == "take" else diff(a)


if __name__ == "__main__":
    sys.exit(main())
