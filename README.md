# Clinical Capture

A hackathon prototype for scanning clinical documents, reviewing extracted diagnoses and medications, and sending them to a simulated hospital workstation backed by HAPI FHIR R4. The interface is English; clinical source text stays in its original language.

## Install and run locally

### Prerequisites

- Git.
- Docker Desktop (Windows/macOS) or Docker Engine with the Docker Compose plugin (Linux). Start Docker before running the commands below. On Windows, use Linux containers.
- Internet access for the initial image/profile downloads and Azure services.
- For real document extraction: an Azure Document Intelligence resource and an Azure OpenAI/Foundry deployment named `gpt-4.1`, or your equivalent deployment name. An offline sample mode is available below.

Docker installs the Python, Node.js and Java dependencies inside the containers; you do not need to install them on your computer to run the app.

### 1. Clone the repository

```sh
git clone https://github.com/hackathon-white-fish-26/challenge-03c-tum-healthcare-GlobalGeeks.git
cd challenge-03c-tum-healthcare-GlobalGeeks
```

### 2. Configure the environment

Copy the template once. In Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

On macOS/Linux:

```sh
cp .env.example .env
```

Open `.env` in your editor and fill in these settings for real extraction:

```dotenv
AZURE_DOCINTEL_ENDPOINT=https://<resource-name>.cognitiveservices.azure.com/
AZURE_DOCINTEL_KEY=<your-ocr-key>
AZURE_OPENAI_ENDPOINT=https://<your-foundry-resource-host>/
AZURE_OPENAI_KEY=<your-llm-key>
AZURE_OPENAI_DEPLOYMENT=gpt-4.1
AZURE_OPENAI_API_VERSION=
DEMO_FALLBACK=false
FHIR_BASE_URL=http://fhir:8080/fhir
```

Use the resource root for `AZURE_OPENAI_ENDPOINT`; the app appends `openai/v1/`. Leave `AZURE_OPENAI_API_VERSION` empty for the Foundry v1 endpoint. Document Intelligence and the LLM may share a resource key when your Azure setup supports it. Keep `.env` private; it is ignored by Git. See [Azure configuration](#azure-configuration) for the complete settings.

**Without Azure:** set `DEMO_FALLBACK=true` in `.env` and leave the Azure fields blank. This loads fictional sample items instead of reading your uploaded document, and the UI labels the fallback. It is useful for trying the interface, not testing extraction accuracy. The Azure smoke test still requires real credentials.

### 3. Start the app

From the repository root:

```sh
docker compose up --build -d
docker compose ps
```

Allow several minutes on the first run for image downloads, FHIR profile setup and HAPI startup. Six fictional patients are seeded automatically once HAPI is ready.

| Service | Local address |
| --- | --- |
| Scanner and login | http://localhost:5173/login |
| Mock KIS workstation | http://localhost:5173/workstation |
| Backend API documentation | http://localhost:8000/docs |
| HAPI FHIR R4 server | http://localhost:8080/fhir |

The browser uses relative `/api` requests through the web server. HAPI is accessed by the backend. Keep the default `FHIR_BASE_URL` when using Compose: `fhir` is the container service name, not your host computer's localhost.

### 4. Sign in and try the workflow

| Account | PIN | Role |
| --- | --- | --- |
| `dr.demo` | `2222` | Physician: capture, review, send and mock KIS |
| `dr.second` | `3333` | Second physician for review-lock testing |
| `mfa.demo` | `1111` | Medical assistant: capture and submit for physician review |

For the shortest demo, sign in as `dr.demo`, choose **Scan new document**, select **Erika Mustermann**, and confirm the patient. Upload `fixtures/letters/letter_clean.pdf` or capture pages. Choose **Add page** to continue the same case, then **Process** when all pages have uploaded. Check diagnoses first, then medications using **OK**, **Edit**, **Source** or each section's **Confirm all**. On the summary, check **I have reviewed all items** and choose **Approve and send**.

Sending continues in the background while the next page shows the clinical summary. It displays **Transferred to KIS** only after acknowledgment. Stopped medications are marked **Stopped**. Open the workstation in another tab, sign in as a physician, select the same patient and expect the import on the next five-second refresh. The workstation reads its chart from HAPI, independently of capture memory.

If no patient fits your document, use **New patient**. If the document identity differs from the selected record, review the warning and choose the correct patient or explicitly continue with the stored patient record; document demographics do not overwrite it.

For phone capture through a single HTTPS tunnel, follow [Demo on a phone](#demo-on-a-phone). Use the tunnel URL rather than `localhost` on the phone.

### 5. Check, update and stop

Check Azure connectivity (uses the fictional fixture and prints status only):

```sh
docker compose exec -T backend python /workspace/scripts/check_azure.py
```

View service status or startup logs:

```sh
docker compose ps
docker compose logs --tail=100 backend fhir web
```

After pulling code changes, rebuild with `docker compose up --build -d`, then reload the browser. Stop the stack with:

```sh
docker compose down
```

Capture cases, sessions and background jobs are in memory; restarting/recreating the backend clears them. HAPI has no persistent database volume configured in this demo: do not rely on received records surviving container removal/recreation. `docker compose down` removes service containers. Source files are deleted from capture storage after a successful transfer, while the received source PDF remains part of the HAPI record for the lifetime of that server data.

### Troubleshooting

- **Docker connection error:** start Docker Desktop/Engine, then retry `docker compose ps`.
- **Port already in use:** free ports 5173, 8000 and 8080 before starting the stack. The documented phone flow expects web port 5173.
- **Empty patient list just after startup:** wait for HAPI to finish starting, then refresh. Check the backend and FHIR startup logs if it stays empty.
- **Extraction fails:** check `.env` endpoints, keys and deployment name with the Azure smoke test. Recreate the backend after configuration changes using `docker compose up -d --force-recreate backend`.
- **Old screen on the phone:** reload, or close the tab and reopen the current forwarded HTTPS URL. Forward only port 5173.
- **Signed out after restart:** sign in again; sessions are held in backend memory.
- **Sending fails:** the summary offers **Retry sending** and retains the reviewed case and source pages while that backend remains running.

### Run automated checks (optional)

With the images built, run the backend tests and frontend tests/build inside Docker:

```sh
docker compose exec -T backend python -m pytest /workspace/backend/tests -q
docker compose exec -T web npm test
docker compose exec -T web npm run build
```

For live end-to-end acceptance with real Azure, the stack running and Python 3.11+ installed on your computer:

```sh
python -m pip install -r backend/requirements.txt
python scripts/check_multiuser.py
```

This writes fictional demo imports into HAPI and checks real extraction, roles, review ownership, background sending and the receiving workstation. Physical camera and phone layout checks remain manual.

## Current phone flow

Approve and send queues an in-process background transfer with `POST /cases/{id}/send` (202) and opens the clinical summary immediately. The page polls sending status, offers retry on failure, and shows Transferred to KIS only after acknowledgment. The summary lists diagnoses and medications, scan time and an explicitly labelled document/discharge-summary date (or Not stated). The document date does not imply individual onset or prescription dates. Background work survives page navigation but is not durable across a backend restart. Failed transfers retain source pages.

Automatic ICD suggestion generation and pre-transfer compatibility validation are disabled for this fast demo flow. Existing printed codes and manual coding remain available; `/fhir/validate` remains an optional diagnostic endpoint. HAPI may still reject a transaction, which appears as a retryable sending failure. Earlier validation setup notes below describe that optional diagnostic tooling.

Medication tables support explicit mo/mi/ab/nachts headings as well as full German/English intake headings. Ambiguous or unlabelled values are not inferred; original quotes stay unchanged.


## Multi-user scanner workflow

Open `/login`. The public demo accounts are `mfa.demo` / PIN `1111` (Maria Schmidt, medical assistant), `dr.demo` / PIN `2222` (Dr. Demo Clinician, physician), and `dr.second` / PIN `3333` (Dr. Jonas Weber, physician). The login screen includes the same account helper. All three are seeded as FHIR Practitioners; six fictional patients have active encounters, case numbers and wards.

From Home, choose **Scan new document**, search by name, `dd.mm.yyyy`, patient number or case number, and explicitly confirm the patient. Case creation rechecks that the active encounter belongs to the selected patient. Patient banners and identity checks use the case's patient snapshot, never a globally selected patient.

If the patient is not listed, choose **New patient**. Enter given name(s), family name and birth date exactly as shown on the document. Patient number, case number and ward are optional; blank numbers are generated automatically. **Save patient** writes a Patient and active Encounter to HAPI, then shows **Confirm patient** before creating the capture case. Both authenticated roles can register patients; physician-only review and transfer rules remain unchanged. `POST /patients` supports a per-form `request_id` so retrying a lost save response does not create duplicates. Existing patient/case numbers are refused rather than overwritten. FHIR directory searches explicitly bypass stale search caches, and startup seeding retries for longer while HAPI warms up.

Medical assistants see read-only extraction and **Submit for physician review**. They cannot confirm, edit, reject, approve, transfer, or access the physician queue/workstation; the server returns 403. Physicians claim submitted reviews from the live queue, or review their own captures directly. The queue refreshes every five seconds. Active review views refresh every twenty seconds to renew a two-minute ownership lease; a different physician sees a read-only view while that lease is held. Lease expiry permits explicit takeover, and the previous owner then cannot edit. Passive polling does not extend the shared 30-minute inactivity session.

**My drafts** resumes each case at its current step. **Recent transfers** includes cases the user created or approved. Case changes record the actual acting user in the audit log; FHIR Provenance identifies the capture user as `enterer` and the approving physician as `verifier`. The receiving workstation resolves and displays both from HAPI. Capture cases, review leases and sessions are in memory in this prototype; restarting the backend clears them, while received FHIR records remain in the HAPI service.

With the stack running, `python scripts/check_multiuser.py` runs the complete fictional-data acceptance workflow through `/api`: all six patients and search modes, encounter checks, independent MFA/two-physician sessions, real Azure extraction, the Max/Erika mismatch, role refusals, queue/ownership, background sending, idempotent transfer, source PDF, both provenance agents, audit and transfer lists. It prints only statuses, IDs and counts. It writes demo records to HAPI and does not replace the physical phone-camera/HTTPS walkthrough.

## Terminology and FHIR transfer

Put the BfArM **ICD-10-GM 2026 systematic semicolon-separated TXT files and accompanying readme** in `data/icd10gm/` before starting the backend. The loader detects code/title/terminal columns (including numbered title descriptions in the readme), preserves German catalogue titles, and excludes nonterminal codes from selection. An empty/missing folder uses the attributed demo subset in `fixtures/icd10gm_demo_subset.json`; suggestions and search results visibly say **Demo subset**. Supplied but unreadable TXT data fails explicitly rather than silently substituting the demo catalogue. Restart the backend after changing catalogue files.

Search normalizes German text and uses RapidFuzz to return five terminal candidates. The LLM receives only the masked diagnosis and those candidates. Its strict schema permits a candidate code or null; a deterministic catalogue/candidate check rejects every other choice. The doctor accepts a displayed suggestion when confirming the diagnosis, or uses **Change code** / **No code** in the editor. Changes are audited. The legacy `icd10gm_suggestion` field remains for compatibility; `icd` is authoritative for export.

`fixtures/atc_demo.json` contains a small exact-substance mapping. Unknown names remain text only. Production medication coding needs a maintained, licensed German drug database, for example **ABDA**; this demo mapping is not a replacement.

FHIR output uses the adapter-neutral approved model in `backend/app/fhir/approved.py` and the registered `isik_r4` adapter. Add future adapters in `backend/app/fhir/adapters/`. `backend/app/fhir/config.yaml` configures package versions, canonicals, identifier systems, terminology and server URL. The current target is **ISiK stage 6**, published as the unified `de.gematik.isik#6.0.0` package (Basis and Medikation), with `de.basisprofil.r4#1.6.0` and R4 `4.0.1`. Sources: [ISiK package](https://simplifier.net/packages/de.gematik.isik/6.0.0), [German base profiles](https://simplifier.net/packages/de.basisprofil.r4/1.6.0).

The image installs Java 17 and the official HL7 validator **7.0.8**. The build downloads checksum-pinned packages/JAR, verifies every configured profile and extension against the actual package definitions, and records required elements in `profile-verification.json`. Package manifests pin transitive wildcard dependencies; the superseded R4 core 4.0.0 dependency is consistently resolved to corrected R4 4.0.1. The `fhir_packages` Docker volume retains the validator package cache. The first check may also download the validator's standard support packages; allow network access while warming this cache. To change profiles or package versions, edit the YAML, run `python scripts/fetch_fhir_packages.py --refresh` and `python scripts/verify_fhir_profiles.py`, then rebuild. Runtime refuses unverified profile/package combinations.

Validation runs locally with `-tx n/a`, with a 120-second limit; ICD existence is independently checked against the installed catalogue. Offline terminology, narrative and dosage-text warnings remain visible and do not block; this is not a claim of complete remote terminology validation or ISiK certification. Counts come from the official OperationOutcome, never a simulated result. Provider diagnostics are reduced to English summaries and structural paths so they cannot echo source text. A missing/failed/timed-out validator fails the optional diagnostic validation request; it is not invoked during sending.

Only confirmed/edited items become clinical resources. The complete original document is source evidence, assembled as PDF into Binary/DocumentReference. Patient, Practitioner and Encounter are conditionally seeded and referenced by business identifiers. Other resources use stable item identifiers and conditional creation. **R4 Binary and Provenance have no `identifier` element**: these two use stable searchable `meta.tag` values with conditional `_tag` creation instead. MedicationStatement uses practitioner `informationSource` and document `derivedFrom` (R4 does not allow DocumentReference in `informationSource`). Unknown clinical effective dates use the standard data-absent-reason extension; capture time is not substituted as a clinical date.

Additional API routes (the browser uses the same routes under `/api`):

- `GET /terminology/icd10gm/search?q=...`
- `GET /cases/{id}/fhir`: approved-data transaction download; unresolved review is blocked.
- `POST /cases/{id}/fhir/validate`: official `{errors,warnings,information}` counts/messages plus completion state.
- `POST /cases/{id}/approve`, then `POST /cases/{id}/transfer`: real HAPI transaction and stored idempotent acknowledgment.

Run `python scripts/check_transfer.py` with the stack running for a live Azure → review → official validation → HAPI test. It uses only the fictional clean-letter fixture and prints IDs/counts, not source text. It checks repeat acknowledgment, per-item HAPI counts, patient-identifier Condition search, local source cleanup and remote Binary retrieval. Native phone-camera behavior still requires the HTTPS phone walkthrough below.

The separate HAPI integration test actually posts the identical conditional transaction twice and checks one resource per identifier/tag: `RUN_HAPI_INTEGRATION=1 python -m pytest backend/tests/test_hapi_integration.py -q` (PowerShell: set `$env:RUN_HAPI_INTEGRATION='1'` first). It writes only fictional test resources into the local mock KIS; the default suite skips it when no service is available.

## Receiving clinical workstation

Sign in once at `/login` using a demo account. The scanner and physician-only workstation use the same HTTP-only, SameSite=Lax session cookie; sessions expire after 30 minutes of inactivity, with a warning one minute beforehand. Session state is in memory, so restarting the backend requires signing in again. **Log out** revokes the session. Every receiving API requires a physician session. The permanent yellow header identifies the workstation as simulated and unrelated to TUM systems.

The workstation clinical data layer (`backend/app/workstation.py`) reads **only HAPI FHIR**. It never imports or reads the capture `cases`, uploaded files, or cached export bundles. A backend restart removes capture memory without removing imported chart records from HAPI. The former `/workstation/cases` URL is now authenticated and returns FHIR-derived import summaries rather than memory cases; its old regression assertion was updated for this rule.

After sign-in, select a patient from the workstation list. The desktop chart has a patient banner, newest-first Imports column and **Medications / Diagnoses / Documents** tabs. It polls five seconds after each completed refresh, without overlapping requests. Selecting an import filters rows; selecting a clinical row opens its source quote, capture enterer, approval verifier, confirmation time, transfer ID, source-page PDF link and raw FHIR JSON. Rows received within the last ten minutes are marked **NEW**. All clinical strings come from stored FHIR values without translation. Missing fields say **Not stated**; missing legacy source details say **Not recorded**.

New transfers preserve exact source quotes/page numbers and medication name/strength in a versioned JSON payload inside standard `Annotation.text`; no unregistered FHIR extensions are added. The receiving backend parses that annotation rather than re-running OCR or guessing a name/strength from combined text. A stable transfer UUID is stored in `meta.tag` on all transaction resources and is also the capture acknowledgment ID. R4 Provenance records the case creator as `enterer` and approving physician as `verifier`; both Practitioner names are resolved from FHIR. Earlier imports without this metadata remain visible with an explicitly FHIR-derived legacy import ID and unavailable source details; those details cannot be reconstructed from discarded capture memory.

**Download FHIR bundle (JSON)** retrieves a collection of the latest import's resources directly from HAPI, including its original PDF Binary; it is an export of received server resources rather than a replayable transaction. **Copy summary** places a plain-text list of the patient's medications and diagnoses on the clipboard. Original PDF links use the authenticated backend stream with `#page=X`; the browser viewer must support PDF page fragments. No browser request goes directly to HAPI. Clinical responses use `Cache-Control: no-store`.

Receiving API routes, all under the same `/api` web proxy:

- `GET/POST /workstation/login`, `GET /workstation/session`, `POST /workstation/logout`
- `GET /workstation/patients?q=&birth_date=&patient_number=` and `GET /workstation/patients/{pid}`
- `GET /workstation/patients/{pid}/conditions`, `/medications`, `/documents`, `/imports`
- `GET /workstation/documents/{id}/content` and `/workstation/resources/{type}/{id}`
- `GET /workstation/patients/{pid}/imports/{provenanceId}/bundle`

For live acceptance, keep the laptop chart open, transfer `letter_clean.pdf` from phone capture, and expect its rows on the next refresh with **NEW**, ICD/certainty, stored source quotes and page links. Run `python scripts/check_workstation.py <transfer-id>` to check the receiving APIs without printing clinical text. The opt-in HAPI integration test additionally clears capture memory before reading the received record and source PDF. Frontend tests cover session gates, login, live polling/highlights, clinical wording, PDF page links, raw JSON and clipboard summary. Physical phone/browser layout checks remain separate from these automated checks.

## Start the stack

Install Docker Desktop with Compose and start Docker. Copy `.env.example` to `.env` and fill in your resource settings, then run:

```sh
docker compose up --build
```

Open http://localhost:5173/login. Sign in as `mfa.demo` (PIN `1111`) or a physician demo account (`dr.demo` / `2222`, `dr.second` / `3333`). API docs: http://localhost:8000/docs. HAPI FHIR R4: http://localhost:8080/fhir (startup can take a few minutes). Stop services with `docker compose down`.

The browser only calls relative `/api` paths. Vite listens on all interfaces and accepts tunnel hosts; `/api` proxies to `http://backend:8000` with the prefix removed. The FHIR URL belongs only to the backend. No browser requests go to FHIR.

## Azure configuration

Configuration comes from environment variables; Compose reads `.env` and forwards only the listed settings to the backend. No secrets are included in the web image or frontend bundle.

| Variable | Purpose |
| --- | --- |
| `AZURE_DOCINTEL_ENDPOINT` | Document Intelligence resource root, e.g. `https://<name>.cognitiveservices.azure.com/` |
| `AZURE_DOCINTEL_KEY` | OCR key; may be the same Foundry resource key as the LLM |
| `AZURE_OPENAI_ENDPOINT` | Foundry resource root; `/openai/v1/` is appended for the v1 client |
| `AZURE_OPENAI_KEY` | LLM key |
| `AZURE_OPENAI_DEPLOYMENT` | Deployment name, default `gpt-4.1` |
| `AZURE_OPENAI_API_VERSION` | Leave empty for Foundry v1. Only a nonempty value enables the legacy `AzureOpenAI` client |
| `DEMO_FALLBACK` | Default `false`; only explicit `true` bypasses Azure and loads sample items |
| `FHIR_BASE_URL` | Backend-only KIS URL, default `http://fhir:8080/fhir` |

Foundry v1 uses the standard `OpenAI` Python client with `base_url=<resource>/openai/v1/`, the deployment name as `model`, and no `api-version` parameter. Extraction uses temperature 0 and strict JSON Schema output. See [Microsoft's v1 guidance](https://learn.microsoft.com/en-us/azure/ai-foundry/openai/api-version-lifecycle?tabs=key).

Run the safe connectivity smoke test after starting the stack:

```sh
docker compose exec -T backend python /workspace/scripts/check_azure.py
```

Or locally, with backend requirements installed:

```sh
python scripts/check_azure.py
```

It reads `.env` without overriding existing environment settings, sends one nonclinical chat line, and analyzes `fixtures/letters/letter_clean.pdf` with `prebuilt-layout`. It prints only `LLM OK` / `OCR OK`, or the service label, HTTP status and sanitized error code. Keys, document text, OCR, prompts and responses are never printed. Exit code 0 means both checks passed. The smoke test always checks Azure, even when demo fallback is enabled.

## Demo on a phone

1. Start the stack with `docker compose up --build`.
2. In VS Code, open the **Ports** view, forward port **5173**, and choose visibility that lets your phone access the tunnel (sign in on the phone if needed). Alternatively run `ngrok http 5173` after configuring ngrok.
3. Open the generated **HTTPS URL** on the phone, visit `/login`, and sign in as `mfa.demo` (PIN `1111`). Forward only port 5173; both UI and API use that single tunnel. Do not forward 8000 or 8080.
4. Choose **Scan new document**, search `Mustermann`, select **Erika Mustermann** (verify the birth date and case number), and confirm the patient. Capture or upload `letter_clean.pdf`, then select **Process**. Review the read-only extraction preview and choose **Submit for physician review**. On a laptop, sign in as `dr.demo` (PIN `2222`), open the review queue, review, approve and transfer the case. The workstation shows the capture enterer and approval verifier. Selecting Max Mustermann for Erika's letter shows a mismatch warning requiring physician acknowledgment before continuing with the stored patient record.

Use fictional documents for the demo. Uploaded documents go to Azure Document Intelligence; only locally masked OCR lines go to Azure OpenAI. Stop the tunnel when finished.

## Capture and processing

- `/login`: shared username/PIN login; the demo-account helper lists fictional accounts and PINs.
- `/home`: role-aware dashboard with scan, draft, queue and transfer counts.
- `/scan/patient`: search by name, birth date, patient number or case number; confirm the full patient banner before creating a case.
- `/capture/:caseId/pages`: rear-camera capture, multiple gallery/file uploads, progress/retry, labels, retake, delete and reorder. Processing stays disabled until every selected page has uploaded. Saved file order is rechecked before processing.
- Images honor EXIF orientation, resize to a maximum 2500 px long edge, and export JPEG at quality 0.85. PDFs pass through unchanged. Tune the 600 px Laplacian-variance blur and mean-brightness checks in `web/src/imageProcessing.ts` (`IMAGE_CONFIG`). Warnings offer **Retake** and **Keep anyway**; these are heuristics, not guarantees of readability.
- JPEG, PNG and PDF uploads have a 15 MB limit and MIME/signature checks. Unsupported phone image formats stay visible as failed rows. A PDF initially occupies one upload row; multi-page PDFs expand into individually numbered case pages before OCR.
- `/capture/:caseId/processing`: starts the background pipeline and polls `/api/cases/{id}/processing` for actual reading/extracting/checking/done/error state. There are no simulated progress timers. Errors keep the uploaded pages, return the case to `capturing`, and offer retry.
- `/capture/:caseId/overview`: medical assistants see a read-only extraction preview with source quotes, flags and identity result, then submit for physician review. Physicians claim a case before review; a case claimed by another physician is read-only. Physician review cards retain source order, exact quotes, source crops, field states, flags and review decisions. Each section has an inline Confirm all action, available once identity is resolved. Blocked items require an individual decision. Source quotes remain exactly as supplied by OCR, including German wording.
- `/queue`, `/drafts`, `/transfers`: physician review queue, the signed-in user's unfinished cases and their transferred cases/receipts.

Browser images and preview URLs remain in memory; no localStorage, sessionStorage or IndexedDB is used. Object URLs are revoked on deletion, replacement and unmount. Uploaded pages can be restored from the backend after reload; failed/unsent local files cannot. Use one capture tab per case.

## Pipeline and evidence

`backend/app/pipeline/` contains the official SDK clients and deterministic verification stages:

1. `documents.py` splits multi-page PDFs into separate files while preserving labels and order. `ocr.py` calls Document Intelligence `prebuilt-layout` with locale `de-DE`. OCR lines have stable page/line IDs, polygons, minimum overlapping word confidence and handwriting markers. Table rows are also retained as lines joined with ` | `.
2. `identity.py` checks name and birth date locally against the selected patient before masking. It stores the found text in memory. A mismatch adds `block:identity_mismatch`; absent identity adds `warn:identity_not_found` and requires explicit practitioner confirmation in the review UI.
3. `masking.py` replaces context names, identified patient names, birth dates, insurance numbers, phone numbers, email addresses, street/house numbers and postcode/city with reversible tags in an OCR copy. Other dates and clinical content remain intact. This is rule-based masking for a prototype, not a complete de-identification system.
4. `extract.py` sends only masked, ID-prefixed lines to the LLM. The strict output schema requires exact source quotes and nullable fields. Its prompt forbids translation, correction, completion, inferred codes and family-history extraction. No OCR or LLM request/response content is logged.
5. `postprocess.py` maps printed certainty/status markers deterministically. Standard numerical intake sequences are copied into `units_per_intake` as the original sequence; free-text schedules remain `not_stated` and receive a warning. Handwritten values are marked `unreadable`; low-confidence printed values remain visible with an amber review warning. Missing values remain `not_stated`. Explicit, unambiguous intake table headers and numeric cells can supply structured timing without inventing a literal schema or changing the source quote.
6. The pipeline restores masking tags before `grounding.py` verifies quotes against the referenced unmasked OCR lines using whitespace collapse only. It checks stated values, printed codes and status/certainty markers, computes normalized source bounding boxes (0..1), and applies handwriting/low-confidence flags and confidence penalties. Missing quotes and cross-page references block approval. It does not silently correct extracted clinical values.

OCR results, reverse maps during extraction, case metadata and review state are held in memory. Case mutations increment `version`. Restarting the backend loses cases. Uploaded files remain in per-case temporary folders until transfer or container removal. The pipeline uses 60-second SDK timeouts, with one retry for transient errors; errors never trigger fallback. SDK content logging and HTTP access logging are disabled. Background jobs are in-process and are not durable across restarts.

`DEMO_FALLBACK=true` is a deliberate offline mode: processing immediately returns `fixtures/sample_extraction.json`, sets `demo_fallback_used`, and displays **Demo fallback data - not extracted from your pages**. It does not run OCR or identity checks. Missing Azure configuration with fallback off produces a visible processing error.

## Review UI and source display

The shared PatientBanner stays at the top of all capture routes. A matching identity has a green banner. Missing identity has a required checkbox naming the selected patient and birth date; confirmation is stored on the backend. A mismatch shows a warning with document identity text and the stored patient details. A physician may change the selected patient by starting a fresh capture, or explicitly acknowledge the mismatch and continue with the stored patient record. Acknowledgment records the practitioner and time, retains the original mismatch finding, and converts its blocking flag into an audited warning; document demographics never overwrite the stored patient.

Review shows compact diagnoses first, then medications on the same scroll. Each row has OK, Edit and Source; Source opens the original page and exact quote on demand. A small ?Please check with the source? note and amber warnings replace oversized field panels. Each section ends with its own Confirm all button, which accepts eligible pending items in one action; identity and source blocks still require resolution. Diagnosis certainty preserves the original marker. Rejected items remain visible. The bottom bar contains only progress and Continue to summary, above the mobile navigation. Capture offers Add another page alongside Process N pages; processing remains disabled until every page has uploaded successfully.

`/capture/:caseId/items/:itemId` edits fields, status/certainty and explicitly printed codes. Every input shows its original extracted value, even after earlier edits. Not stated toggles save `{value:null,state:"not_stated"}`. Save both records the changes and reviews the item. Cancel, links, browser navigation and reload warn about unsaved edits; rejecting edited fields also warns before discarding them. Item history shows practitioner/time and old/new values. Approved/transferred cases are read-only.

Tapping a crop opens a full-page modal with the PatientBanner, a normalized bbox highlight, close/Escape controls, pinch zoom, drag pan and explicit zoom buttons. PDF pages are rasterized to PNG at about 150 dpi before OCR; photos retain their original file. OCR polygons keep their source units internally, while item `source.bbox` is always `[left,top,right,bottom]` normalized to 0..1 using OCR page dimensions. Crop/overlay coordinates therefore work for both PDF inches and photo pixels. Missing boxes use the full page preview and are labelled accordingly. Derived raster files are removed with the page or on transfer; image/crop responses use `Cache-Control: no-store`.

`/capture/:caseId/summary` lists diagnoses followed by medications, a required "I have reviewed all items" checkbox and one Approve and send button. Sending continues in the background; failures stay visible without losing the case. `/capture/:caseId/done` shows sending status and the clinical summary with scan and document dates.

## API and review

The original clinical item contract is preserved in `backend/app/models.py` and `web/src/types.ts`. Cases also include flags, identity result/found text, confirmation practitioner/time, OCR pages, section headings, processing state and review completion time. Items include append-only edit history and an optional rejection reason. Page fields include `content_type`, `label` and `uploaded_at`.

- `POST /auth/login` with `{username,pin}`, `POST /auth/logout`, `GET /auth/me`, and `POST /auth/activity` use the shared 30-minute idle session.
- `GET /context` returns only the signed-in user. `GET /patients/search?q=...` searches HAPI by name, `dd.mm.yyyy` birth date, patient number or case number; `POST /cases` requires the selected `patient_id` and `encounter_id`.
- `GET /cases?view=drafts|transfers`, `GET /queue`, and `GET /cases/{id}` provide the signed-in user's cases and physician queue.
- `POST /cases/{id}/submit`, `POST /cases/{id}/review/claim`, and `POST /cases/{id}/review/release` implement submission and review locking.
- `POST /cases/{id}/pages`: multipart `file` plus optional `label`.
- `DELETE /cases/{id}/pages/{page_no}`: remove the file and renumber.
- `PUT /cases/{id}/pages/order`: complete permutation, e.g. `{"order":[2,1]}`.
- `PATCH /cases/{id}/pages/{page_no}`: `{"label":"Medication list"}` or `{"label":null}`.
- `GET /cases/{id}/pages/{page_no}/image`: stored source with `Cache-Control: no-store`.
- `POST /cases/{id}/process`: starts real processing and returns the case snapshot; repeated starts while processing return the current case without starting another job.
- `GET /cases/{id}/processing`: `{step,message}`; returns 409 if processing has not started.
- `POST /cases/{id}/identity/confirm`: confirms `not_found` identity, recording practitioner ID and UTC time. A mismatch can never be confirmed.
- `POST /cases/{id}/confirm-all`: `{item_ids:[...]}`; confirms only pending items without blocks and returns `items`, `skipped_item_ids`, and `version`. Unresolved identity returns 409. Unknown/duplicate IDs return 422.
- `GET /cases/{id}/items/{item_id}/crop`: a JPEG source crop with 2% page padding and width at most 1200 px.
- `PATCH /cases/{id}/items/{item_id}`: `{review_status,fields?,editor_save?,reason?}`. The editor sends `editor_save:true`. A changed field sets status `edited`; unchanged Save sets `confirmed`. Original source evidence is immutable. History entries contain `{field,old_value,new_value,at,by}`; practitioner and time are server supplied.
- `POST /cases/{id}/approve`, `POST /cases/{id}/transfer`, and the physician-only `/workstation/*` routes.

Page mutations are allowed only in `capturing`, otherwise 409. Medical assistants may create, process and submit their own cases, but review, approval and transfer actions return 403. Physician review actions require the case to be in `in_review` under that physician's review lock; mismatched identity requires explicit acknowledgment before bulk review and approval. Confirm all requires identity match or explicit identity confirmation, including acknowledgment of a mismatch. Approval requires resolved identity, no pending items and no unresolved item or case blocks. Rejected items retain provenance flags but are excluded from the unresolved-block gate.

Only explicit editor Save resolves `block:handwritten_needs_manual_review`, `block:quote_not_found`, the offline fixture's `block:unresolved`, and a manually reviewed missing-marker block. Confirm all never clears flags. Other source blocks require rejection/re-capture. Resolution is recorded in the flags history; it does not change the original quote, machine grounding result, or OCR confidence. Rejection can include a short reason and is also recorded in history.

Transfer builds the approved transaction, runs the official validator, seeds the demo context idempotently, and posts to HAPI. Errors or an unavailable validator block sending; HAPI failures leave the case approved and retain its source for retry. Success stores the parsed resource IDs and server time. Repeated transfer returns the stored acknowledgment without another POST. Temporary pages, OCR, identity text and cached Binary bytes are then removed; approved items and review/transfer audit remain. Downloading a transferred bundle retrieves its Binary from KIS through the backend.

## Fictional test letters and checks

The PDFs in `fixtures/letters/` are generated with ReportLab; every page is marked **FIKTIVES TESTDOKUMENT**:

- `letter_clean.pdf`: demo patient, three diagnoses, five medications, status markers and an as-needed schedule, no printed ICD codes.
- `letter_wrong_patient.pdf`: the same layout with a different fictional name and birth date.
- `letter_no_codes_dense.pdf`: two-column layout, footnotes, family-history distractor and a stamp-like box.

Regenerate and check with:

```sh
docker compose exec -T backend python /workspace/scripts/make_test_letters.py
docker compose exec -T backend python -m pytest -q
docker compose exec -T web npm run build
docker compose exec -T web npm test
```

To regenerate the files in your checkout, run `python scripts/make_test_letters.py` locally after installing `backend/requirements.txt`. Local backend tests: `python -m pytest` from the repository root. Local frontend checks: `npm ci`, `npm test`, then `npm run build` in `web`. For a local backend dev server, use `uvicorn app.main:app --host 0.0.0.0 --port 8000 --env-file ../.env --no-access-log` from `backend`; Compose is preferred for the full demo because the Vite proxy uses the Docker hostname.

Automated tests mock both Azure clients and cover masking, exact grounding/whitespace, handwritten/low-confidence sources, marker mappings, dosing schedules, PDF expansion, explicit fallback, safe errors original capture/review APIs, bulk-review exclusions, identity confirmation, audited editor resolution, rejection/approval gates, PDF rasterization, normalized crop geometry and source immutability. Frontend DOM tests cover compact diagnosis-first review, independent bulk confirmation, individual OK actions, multiple-page upload and failed-upload blocking, on-demand source display, missing/mismatched identity, source text display, editor Save, Not stated, unsaved-change navigation/rejection, ICD selection and validation/review gates. Earlier regression assertions were updated only where Step 4 explicitly changes behavior (normalized boxes, rasterized PDFs, explicit editor resolution, identity confirmation and rejected-item approval). Existing fixture-based tests opt into fallback in their test setup only; deployment defaults remain real extraction.

Live acceptance: upload `letter_clean.pdf` through the app. Expect five medications and three diagnoses with grounded quotes, diagnosis certainty G/V/Z, new/stopped statuses, printed ICD codes when present (automatic suggestions are disabled), and an as-needed warning. Upload `letter_wrong_patient.pdf` in another case and expect identity mismatch. Test native camera capture through the phone HTTPS tunnel separately.
