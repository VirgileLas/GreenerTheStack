FROM python:3.7-slim
COPY requirements.txt /tmp/
RUN pip install --no-cache-dir "setuptools<46" && pip install --no-cache-dir --no-build-isolation -r /tmp/requirements.txt
WORKDIR /app
ENV PYTHONPATH=/app:/bench FLASK_APP=autoapp.py
CMD ["gunicorn", "bench_wsgi:app", "-b", "0.0.0.0:8000", "-w", "1"]
