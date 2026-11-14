FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 speakez
WORKDIR /app
COPY backend/requirements.lock.txt /app/backend/requirements.lock.txt
RUN pip install --no-cache-dir -r backend/requirements.lock.txt
COPY ml/requirements.txt /app/ml/requirements.txt
ARG INSTALL_ML=false
# Member A's unpinned stack is opt-in. Real releases require their tested lock
# and separately supplied weights; no model download occurs at request time.
RUN if [ "$INSTALL_ML" = "true" ]; then pip install --no-cache-dir -r ml/requirements.txt; fi
COPY backend/ /app/backend/
COPY ml/ /app/ml/
RUN mkdir -p /data /app/ml/models /app/ml/features /app/ml/results \
    && chown -R speakez:speakez /data /app/ml
USER speakez
ENV DATABASE_URL=sqlite:////data/speakez.db DEVICE=cpu COMPUTE_TYPE=int8
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=3)"
CMD ["python", "-m", "uvicorn", "main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers"]
