"""Banc green audit, Flask + SQLAlchemy : enveloppe l'application sans toucher au dépôt.

Métriques Prometheus aux noms de Micrometer (Spring), pour que mesure_charge.py lise les deux stacks :
  http_server_requests_seconds{uri}  latence par route (règle Flask : /api/articles/<slug>)
  sql_queries_total{uri}             requêtes SQL émises par route
Lancement : APP=autoapp:app gunicorn -b 0.0.0.0:8000 -w 1 flask_metrics:app   (dépendance : prometheus_client)
"""
import importlib
import os
import time

from flask import Response, g, has_request_context, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from sqlalchemy import event
from sqlalchemy.engine import Engine

module, _, attr = os.environ.get("APP", "autoapp:app").partition(":")
app = getattr(importlib.import_module(module), attr or "app")

LAT = Histogram("http_server_requests_seconds", "latence par route", ["uri"],
                buckets=(.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5, 10))
SQL = Counter("sql_queries", "requêtes SQL émises par route", ["uri"])


def _uri():
    return request.url_rule.rule if has_request_context() and request.url_rule else "other"


@event.listens_for(Engine, "before_cursor_execute")
def _count(*_):
    SQL.labels(_uri()).inc()


@app.before_request
def _start():
    g._bench_t = time.perf_counter()


@app.after_request
def _stop(resp):
    if request.url_rule and request.path != "/metrics":
        LAT.labels(_uri()).observe(time.perf_counter() - g._bench_t)
    return resp


@app.route("/metrics")
def metrics():
    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)
