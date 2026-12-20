FROM python:3.12-slim

WORKDIR /app
# Les dépendances d'abord : cette couche reste en cache tant que requirements.txt ne change pas
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml .
COPY src/ src/
COPY sql/ sql/
RUN pip install --no-cache-dir --no-deps -e .

# Pas de droits administrateur dans le conteneur
RUN useradd --create-home immo && mkdir -p /app/data && chown immo /app/data
USER immo

EXPOSE 8000
CMD ["uvicorn", "immo.api:app", "--host", "0.0.0.0", "--port", "8000"]
