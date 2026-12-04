"""Outils partagés du banc : compteurs des bases, CPU des conteneurs, seed des paniers."""
import json, subprocess, time, urllib.request
P = 'bench-sockshop'
SERVICES = ['front-end', 'catalogue', 'carts', 'catalogue-db', 'carts-db']
def sh(*cmd, inp=None):
    return subprocess.run(cmd, capture_output=True, text=True, input=inp).stdout
def mysql_queries():
    """Allers-retours reçus par MySQL : Questions (requêtes et exécutions) + préparations et fermetures de requêtes
    préparées, que Questions ne compte pas (le pilote Go prépare chaque requête qui a des paramètres).
    Le bruit de la lecture elle-même (connexion du client mysql) est retiré par mysql_noise()."""
    out = sh('docker', 'exec', f'{P}-catalogue-db-1', 'mysql', '-uroot', '-N', '-e',
             "SHOW GLOBAL STATUS WHERE Variable_name IN ('Questions','Com_stmt_prepare','Com_stmt_close')")
    return sum(int(l.split()[1]) for l in out.splitlines())
def mysql_rows():  # lignes lues par InnoDB
    return int(sh('docker', 'exec', f'{P}-catalogue-db-1', 'mysql', '-uroot', '-N', '-e',
                  "SHOW GLOBAL STATUS LIKE 'Innodb_rows_read'").split()[1])
def mysql_noise():
    a = mysql_queries(); return mysql_queries() - a
def mongo_ops():  # opérations reçues par Mongo : lectures, écritures, getMore (hors commandes d'administration)
    return int(sh('docker', 'exec', f'{P}-carts-db-1', 'mongo', '--quiet', 'data', '--eval',
                  'var o = db.serverStatus().opcounters; print(["query", "insert", "update", "delete", "getmore"]'
                  '.reduce((s, k) => s + Number(o[k]), 0))').split()[-1])
def cpu_s(svc):  # cgroup v2 du conteneur : cAdvisor ne voit pas les conteneurs sous Docker Desktop
    return int(sh('docker', 'exec', f'{P}-{svc}-1', 'cat', '/sys/fs/cgroup/cpu.stat').split()[1]) / 1e6
def seed_carts(tag):
    """Repart des mêmes 5000 paniers ; sans index pour « before », puis carts redémarré (l'image after crée son index)."""
    print(sh('docker', 'exec', '-i', f'{P}-carts-db-1', 'mongo', '--quiet', 'data', inp=open('seed_carts.js').read()).strip().splitlines()[-1])
    sh('docker', 'exec', f'{P}-carts-db-1', 'mongo', '--quiet', 'data', '--eval', 'db.cart.dropIndexes()')
    subprocess.run(['docker', 'compose', 'up', '-d', '--force-recreate', 'carts', 'catalogue', 'front-end'],
                   env={**__import__('os').environ, 'TAG': tag}, capture_output=True)
    for _ in range(90):
        try:
            urllib.request.urlopen('http://localhost:8082/carts/c1', timeout=2); urllib.request.urlopen('http://localhost:8079/tags', timeout=2); break
        except Exception:
            time.sleep(2)
    idx = sh('docker', 'exec', f'{P}-carts-db-1', 'mongo', '--quiet', 'data', '--eval', 'db.cart.getIndexes().map(i=>i.name).join(",")')
    print('index cart :', idx.strip())
