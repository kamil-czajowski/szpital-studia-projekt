# Kontener ai-guard: sama inferencja modeli INT8. Trening (run_pipeline.py) działa poza nim.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv
COPY guard/requirements.txt .
RUN pip install -r requirements.txt

COPY guard/ ./guard/
COPY models/model_int8.json models/correlation_int8.json models/events_int8.json models/oxygen_int8.json ./models/

RUN useradd --uid 1000 --create-home guard
USER guard

EXPOSE 8001
CMD ["python", "-m", "guard.main"]
