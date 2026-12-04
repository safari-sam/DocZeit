# DocZeit | Clinical Capture

**More time for patients. Less time retyping clinical documents.**

DocZeit turns photographed or uploaded clinical documents into structured, source-linked information for clinician review and FHIR export. It helps medical assistants and physicians move discharge letters and medication lists from paper into a hospital workflow while keeping the original evidence available during review.

Developed during a hackathon, DocZeit is a working prototype with a simulated hospital integration using HAPI FHIR.

## How it works

1. **Capture:** scan multiple pages on a phone or upload images and PDFs. OCR and extraction run in the background as pages arrive.
2. **Review:** check diagnoses and medications beside their original quotes and page highlights. Confirm, edit or reject items; uncertainty and handwriting concerns stay visible. A deterministic summary uses only confirmed information.
3. **Deliver:** send the reviewed transcription to a hospital intake queue. A durable outbox supports retries and tracks delivery.
4. **Code and import:** review ICD-10-GM and ATC suggestions at the workstation, validate the FHIR resources against configured ISiK profiles, and finalise the chart import.

Receiving a document creates an intake task; clinical items enter the final chart only after coding review and validation.

## Technical overview

```text
Phone / browser
      |
React + TypeScript frontend
      | /api
Python / FastAPI backend
      |-- Azure Document Intelligence OCR + GPT-4.1 extraction
      |-- Optional independent Mistral OCR checks
      |-- Durable outbox -> HAPI FHIR R4 intake
      |-- Read-only terminology MCP -> ICD-10-GM / ATC
      |-- HL7 FHIR validator + ISiK profiles -> final chart import
```

| Component | Role |
| --- | --- |
| `web/` | React, TypeScript, Vite and Tailwind UI for capture, review and the hospital workstation; English and German controls. |
| `backend/` | FastAPI API, role-based review, page processing, source evidence, delivery queue and FHIR integration. |
| `packages/clinical_terminology/` | Shared catalogue loading, search and code validation. |
| `services/terminology-mcp/` | Read-only terminology tools; suggestions are limited to catalogue candidates and require clinician approval. |
| `services/validator/` | Persistent validation service using the HL7 FHIR validator and configured ISiK profiles. |
| `docker-compose.yml` | Runs the frontend, backend, terminology service, validator and HAPI FHIR test server. |

FHIR R4 exports include reviewed clinical information, the original document and provenance. The workstation reads received records from HAPI. A full ICD-10-GM catalogue requires a separate local installation; otherwise the app uses a visibly marked demo subset.

## Run locally

Requires Git and Docker with Compose. Clone the project:

```sh
git clone https://github.com/safari-sam/DocZeit.git
cd DocZeit
```

Copy `.env.example` to `.env` and configure the Azure OCR and GPT deployment settings. Then start the services:

```sh
docker compose up --build -d
```

Open [the app](http://localhost:5173/login) or [the hospital intake workstation](http://localhost:5173/workstation/intake). Initial startup can take several minutes while HAPI and validation services initialise.

For an offline UI demonstration, set `DEMO_FALLBACK=true` in `.env`; this uses fictional sample items instead of extracting the uploaded document. Setup details, demo accounts, phone access and test commands are in the [detailed guide](docs/DETAILED_GUIDE.md#install-and-run-locally).

## Status and scope

DocZeit supports transcription and clinician review; it does not diagnose or prescribe. Source evidence, explicit review decisions, role checks and validation support the workflow, but the current demo authentication and deployment are not ready for clinical production use. Original documents go to the configured OCR providers; GPT extraction receives locally masked OCR text. Masking is not guaranteed anonymisation.

The implemented hospital target is a HAPI FHIR test server. Other hospital systems require connector work and integration testing. Use fictional documents when evaluating the prototype.

## Further reading

- [Detailed guide](docs/DETAILED_GUIDE.md): full app explanation, installation, workflows, security controls, testing and operational limits.
- [Example export and validation evidence](demo-proof/START-HERE.txt): fictional-data artifacts demonstrating export and test-server receipt.
- [ICD-10-GM installation](data/icd10gm/README.md): catalogue setup and loading details.
- [Presentations](presentation/): project presentation material.
