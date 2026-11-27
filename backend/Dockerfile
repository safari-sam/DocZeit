FROM python:3.11-slim-bookworm
WORKDIR /workspace
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jre-headless ca-certificates && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt /workspace/backend/requirements.txt
COPY packages/clinical_terminology /workspace/packages/clinical_terminology
RUN pip install --no-cache-dir -r backend/requirements.txt /workspace/packages/clinical_terminology
COPY scripts/fetch_fhir_packages.py /workspace/scripts/fetch_fhir_packages.py
COPY backend/app/fhir/package-manifest.json backend/app/fhir/validator-manifest.json backend/app/fhir/config.yaml /workspace/backend/app/fhir/
RUN python scripts/fetch_fhir_packages.py
COPY backend /workspace/backend
COPY fixtures /workspace/fixtures
COPY scripts /workspace/scripts
COPY services /workspace/services
ENV CLINICAL_DATA_ROOT=/workspace
RUN python scripts/verify_fhir_profiles.py
WORKDIR /workspace/backend
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
