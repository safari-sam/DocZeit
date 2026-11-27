FROM python:3.11-slim-bookworm
WORKDIR /workspace
COPY packages/clinical_terminology /workspace/packages/clinical_terminology
RUN pip install --no-cache-dir mcp==1.26.0 /workspace/packages/clinical_terminology
COPY fixtures /workspace/fixtures
COPY services/terminology-mcp/server.py /workspace/server.py
ENV CLINICAL_DATA_ROOT=/workspace
CMD ["python", "server.py"]
