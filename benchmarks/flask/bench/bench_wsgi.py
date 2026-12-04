"""App de prod enveloppée de métriques Prometheus : latence et requêtes SQL par route. Aucun changement dans le dépôt."""
import time
from flask import g, request, Response
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from sqlalchemy import event
from sqlalchemy.engine import Engine

from autoapp import app

REQS = Histogram('http_request_duration_seconds', 'latence', ['endpoint'],
                 buckets=(.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5, 10))
SQL = Counter('sql_queries_total', 'requêtes SQL émises', ['endpoint'])


@event.listens_for(Engine, 'before_cursor_execute')
def _count(*_):
    SQL.labels(request.url_rule.rule if request and request.url_rule else 'other').inc()


@app.before_request
def _start():
    g._t = time.perf_counter()


@app.after_request
def _stop(resp):
    if request.url_rule and request.path != '/metrics':
        REQS.labels(request.url_rule.rule).observe(time.perf_counter() - g._t)
    return resp


@app.route('/metrics')
def metrics():
    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)
