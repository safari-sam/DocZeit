# DocZeit | Clinical Capture

**More time for patients. Less time retyping clinical documents.**

DocZeit is a hackathon prototype that turns photographed clinical documents into source-linked, clinician-reviewed FHIR data. It combines continuous phone scanning, background extraction and a separate hospital coding workflow to demonstrate how paper information can enter existing clinical infrastructure with fewer repeated steps.

## For the hackathon jury

### The problem and our approach

Discharge letters and medication lists contain useful clinical information, but copying them into a hospital information system (KIS) takes time and can introduce transcription errors. DocZeit proposes a practical handoff: capture the document once, review the extracted information beside its source, and deliver structured records to a receiving system.

A medical assistant can capture and submit documents for review; a physician can review and confirm the transcription. The phone sends an intake quickly, while terminology coding and validated chart import happen in the receiving workstation. Receiving an intake does not automatically add its clinical items to the final patient chart.

```text
Phone: continuous capture -> background OCR + extraction -> source-linked review
                                      |
                        physician-confirmed transcription
                                      |
                        durable delivery queue -> FHIR intake Task
                                                           |
Hospital workstation: incoming documents -> MCP terminology + coding review
                                                           |
                                   official ISiK validation -> final chart
```

### Innovation that saves review time

- **Scan continuously:** the in-app rear camera remains open between photos. Tap the shutter for each page, then **OK, continue**. Pages begin processing while the user keeps scanning. Automatic capture is an optional experimental setting; manual capture is the default.
- **Process incrementally:** a bounded background queue reads and extracts pages, carries preceding section/table context, and reconciles duplicates and supported split rows before review. Retakes cancel obsolete work so old results cannot reappear.
- **Review with evidence:** diagnoses appear first, followed by medications. Compact cards provide OK, Edit and Source, with source crops and full-page highlights. Section confirmation reduces repeated clicks while individual concerns remain visible.
- **Keep clinical meaning intact:** original quotes, German abbreviations, certainty markers and dosage schemas remain as written. An English/German interface translates controls, not clinical content.
- **Generate a deterministic summary:** code builds the patient summary only from confirmed/edited items, excludes rejected items, separates stopped medication and groups source-grounded dates. Ages use the selected KIS patient's birth date. No AI writes the summary, and missing dates or clinical details are not silently inferred.

### Integration with existing infrastructure

The implemented integration target is a **HAPI FHIR test server**, acting as a simulated KIS. The backend exports **FHIR R4 (4.0.1)** using configured **ISiK profiles** for diagnoses and medication information, together with the original document and provenance. Patient and encounter selection use the receiving server's identifiers.

A durable outbox separates phone acknowledgment from delivery. Retries, conditional resource creation and transfer identifiers support recovery without silently duplicating imports. A FHIR Task represents the incoming coding work. The receiving workstation reads its patient charts and imported records from HAPI through backend FHIR searches, independently of capture-case memory. This provides an observable integration demonstration: the receiving side can show records that were actually delivered.

The browser uses relative `/api` paths through the web server; it never connects directly to FHIR. A single HTTPS tunnel on port 5173 supports the phone demo. Extraction uses Azure Document Intelligence and GPT-4.1. An optional independent Mistral OCR reader can flag disagreements or possible missed items without silently replacing the primary extraction.

### MCP: bounded access to clinical terminology

A local, read-only **Model Context Protocol (MCP)** service exposes ICD-10-GM search, entry lookup and validation, ATC lookup/validation, and catalogue version information. The workstation calls these tools with locally masked diagnosis wording, drug names or codes. Patient records, source images and full source quotes are not part of the terminology tool inputs.

Coding suggestions are restricted to returned catalogue candidates or **No code**, and require a clinician's decision. The model cannot invent an arbitrary code outside the supplied candidate list. Catalogue versions and demo-subset status are exposed so the scope of a suggestion is visible. MCP provides a reusable tool boundary for connecting additional approved terminology services later.

### Safety guardrails and human responsibility

- **Identity checks:** page-level OCR checks names and dates of birth against the selected patient, with additional notices for differences between adjacent pages or missing identifiers. Page notices are advisory. A case-level identity concern requires explicit physician acknowledgment; document identity never overwrites the selected KIS patient.
- **Grounding:** extracted values retain immutable source evidence. Dates must appear in the item's quote/referenced lines or in document OCR as appropriate; unsupported dates are dropped with a warning. Certainty and medication status remain tied to source markers.
- **Visible uncertainty:** low-quality scans, unclear handwriting, missing quote matches and other source-check concerns are explained on the card. Individual OK records explicit physician acknowledgment without forcing an edit. Original concerns remain in warnings, edit history and the exported source annotation; acknowledgment does not claim successful machine verification. Bulk review does not silently clear source blocks.
- **Source-controlled changes:** editing records who changed what and when. Rejected items stay out of the clinical summary and chart export. Retake, delete and reorder invalidate dependent processing where needed.
- **Reliable progression:** failed or unfinished uploads are not silently skipped. Review ownership and role checks are enforced by the backend. Final KIS import cannot complete while the official validator reports errors.

DocZeit supports transcription and review. It does not establish diagnoses, prescribe treatment or replace clinical judgment.

### Data protection and security: implemented controls

Images stay in browser memory rather than localStorage, sessionStorage or IndexedDB; object URLs are released when no longer needed. Only nonclinical preferences such as language and camera mode are stored in browser storage. Camera streams stop on close, navigation or page hiding. Credentials remain on the backend.

Original pages are sent to the configured OCR provider(s). GPT extraction receives locally masked OCR text; masking reduces exposure but must not be presented as guaranteed anonymization. The original PDF and imported FHIR records remain in the receiving server. Local temporary source files are removed after delivery acknowledgment, while the durable outbox retains delivery/receipt information and reviewed data needed for recovery.

Server-enforced roles distinguish assistant capture from physician review and coding. Sessions use HTTP-only cookies and a 30-minute inactivity timeout. Review locks, edit history, provenance and audit events record accountable actions. An HTTPS tunnel protects the browser connection during the phone demonstration; it does not make the entire demo deployment production-ready.

The seeded PIN accounts, local storage/server configuration and HAPI deployment are **demo infrastructure**. This prototype makes no claim of production security certification, GDPR certification, gematik certification or connection to TUM systems. Real deployment requires institution-approved authentication/SSO, access policies, provider agreements, retention controls, encryption and operational review.

### Connector roadmap: planned, not yet implemented

The current ISiK adapter, FHIR client, delivery queue and MCP tools provide starting points for hospital connectors. Next steps are a configurable hospital endpoint/authentication setup, a `/metadata` capability check, patient/encounter identifier mapping, and explicit delivery receipts for each target.

A real KIS may expose a different inbox or import workflow from our demonstration Task. Its connector must adapt to that supported workflow. Where direct FHIR import is unavailable, an adapter could use the hospital's existing integration gateway, agreed HL7 v2 messages or a vendor API. Further connectors could provide institutional SSO and approved terminology/medication services. These are roadmap items and require vendor access and testing; standards-valid JSON alone does not guarantee plug-and-play compatibility with every KIS.

### Inspectable evidence for the jury

The [demo-proof folder](demo-proof/START-HERE.txt) contains fictional-data artifacts from an end-to-end test:

| Artifact | What it demonstrates |
| --- | --- |
| [FHIR transaction JSON](demo-proof/export.fhir.json) | Production-adapter output regenerated from the confirmed fictional intake stored in HAPI: diagnoses, medication information, original PDF and provenance. |
| [Official validation report](demo-proof/validation-report.json) | Complete result: **0 errors, 61 warnings**. Warnings are included rather than hidden. |
| [Received FHIR resources](demo-proof/received-from-kis.fhir.json) | Twelve resources read back from HAPI using a completed intake Task's outputs. |
| [Evidence metadata](demo-proof/evidence.json) | Task status, timestamp, resource counts, catalogue scope and artifact origin. |

These files demonstrate standardized export and test-server receipt. The transaction is regenerated, not a historical HTTP request recording. For a live demonstration, scan the fictional [dated letter](fixtures/letters/letter_dates.pdf), review it, send it to intake, complete coding at the workstation and inspect the received resources.

## Install and run locally

Requirements: Git, Docker Desktop/Engine with Compose, and internet access for initial images/profile downloads. Use Linux containers on Windows. Real extraction needs Azure Document Intelligence and a GPT-4.1 deployment; offline sample mode is available.

```sh
git clone https://github.com/hackathon-white-fish-26/challenge-03c-tum-healthcare-GlobalGeeks.git
cd challenge-03c-tum-healthcare-GlobalGeeks
git switch feature/two-stage
```

This feature branch must first be pushed to the remote to be available on another computer. If working in the existing local checkout, switch to it there instead of cloning again.

Copy `.env.example` to `.env` once:

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

```sh
# macOS/Linux
cp .env.example .env
```

Fill in `.env`:

```dotenv
AZURE_DOCINTEL_ENDPOINT=https://<resource>.cognitiveservices.azure.com/
AZURE_DOCINTEL_KEY=<ocr-key>
AZURE_OPENAI_ENDPOINT=https://<your-foundry-resource-host>/
AZURE_OPENAI_KEY=<llm-key>
AZURE_OPENAI_DEPLOYMENT=gpt-4.1
AZURE_OPENAI_API_VERSION=
DEMO_FALLBACK=false
FHIR_BASE_URL=http://fhir:8080/fhir
SECOND_READER_ENABLED=false
```

Keep `.env` private; Git ignores it. Foundry v1 uses the standard OpenAI Python client, appends `openai/v1/` to the resource root, and sends no api-version. Only a nonempty `AZURE_OPENAI_API_VERSION` selects the legacy AzureOpenAI client. Document Intelligence may share the Foundry resource/key if configured to support it. Credentials never enter the frontend bundle.

For an offline UI demo set `DEMO_FALLBACK=true` and leave Azure credentials blank. This loads fictional sample items instead of extracting your uploaded document, is labelled in the UI, and bypasses both OCR providers. Upload an original fixture PDF anyway so the intake has real source evidence. KIS coding still uses MCP; without Azure, choose catalogue candidates manually or No code.

```sh
docker compose up --build -d
docker compose ps
```

The first build downloads checksum-pinned FHIR packages and the HL7 validator. HAPI startup, patient seeding and validator warm-up can take several minutes. Subsequent validation reuses the same JVM and loaded profiles.

| Service | Address |
| --- | --- |
| Scanner/login | http://localhost:5173/login |
| KIS incoming documents | http://localhost:5173/workstation/intake |
| Patient charts | http://localhost:5173/workstation |
| Backend API docs | http://localhost:8000/docs |
| HAPI FHIR R4 | http://localhost:8080/fhir |
| Read-only terminology MCP | http://localhost:8100/mcp (bound to localhost) |
| Persistent validator | Docker-internal `http://validator:8101` |

The web app calls only relative `/api` paths. Vite listens on all interfaces and accepts tunnel hosts; `/api` proxies to `http://backend:8000` with the prefix removed. The backend accesses HAPI, MCP and the validator; the validator also resolves existing references against the configured HAPI server. Keep Compose's internal `FHIR_BASE_URL`; `fhir` is a Docker service name.

## Demo accounts

| Username | PIN | Role |
| --- | --- | --- |
| `dr.demo` | `2222` | Physician: capture, review, send, code and finalise |
| `dr.second` | `3333` | Second physician for multi-user review |
| `mfa.demo` | `1111` | Medical assistant: capture and submit for physician review |

Sessions use HTTP-only cookies and expire after 30 minutes of inactivity; passive polling does not extend them. Backend restart requires signing in again. `KIS_CODING_ROLES=physician` is the default; it is configurable to permit an additional `coder` role later. No coder demo account is seeded. Capture review remains physician-only even if coding roles are extended.

## Stage 1: capture and confirm the transcription

1. Sign in and choose **Scan new document**. Search by name, birth date, patient number or case number; confirm the selected patient. The default directory seeds six fictional patients in HAPI; `DEMO_PATIENT_IDS` can restrict seeding to a chosen subset. This setting does not delete existing server records. **New patient** registers a Patient and active Encounter when needed.
2. Open **Capture page**, take successive photos in the same camera session, then choose **OK, continue** to process. Alternatively upload images/PDFs and use **Process**. Every selected page must upload before continuing. Failed uploads stay visible with Retry. Delete, reorder, retake and document labels are supported while capturing.
3. Review diagnoses first, then medications. Use OK, Edit, Source or each section's Confirm all. Medical assistants have a read-only preview and submit to a physician's queue. Review locks prevent simultaneous capture-review edits.
4. Check **I have reviewed all items**, then **Send to KIS**. The phone immediately opens **Sent to KIS intake - captured and reviewed in m:ss**, with clinical summary, stopped-medication badges, scan/document dates and Processing times.

The pre-send path uses Pydantic and local safety checks only: identity must be resolved, every item confirmed/edited/rejected, and source concerns individually acknowledged with OK, resolved in Edit, or excluded by rejection. There is no ICD suggestion, ATC lookup, ISiK build or validator call in capture. Explicit document codes remain visible as **code from document**, with no catalogue lookup. The doctor's decision confirms the transcription, not downstream coding.

A mismatch shows document details alongside the stored patient record. A physician can select the correct patient in a new capture, or explicitly acknowledge the mismatch and continue with the stored record. Document demographics never overwrite that record. The finding, reviewer and acknowledgment remain audited.

### Camera guide and automatic capture

**Continuous manual capture is the default.** The in-app camera stays open after each photo. The settings gear in the app header (also available at sign-in and in the KIS header) contains **Auto capture (experimental)**, which is off initially. Enable it to test automatic detection; switch it off to use the manual shutter. Only this nonclinical preference is remembered on the device. Native capture remains a fallback.

With that setting enabled, on the phone's HTTPS tunnel URL choose **Capture page** and allow camera access. The in-app camera requests the rear camera with no microphone. Place a flat page on a contrasting background, keep all four edges visible, and hold still. A tracked outline turns green before automatic capture. The detected page is cropped with a safety margin, straightened and fitted to the existing maximum image size; the normal quality check and upload pipeline still run. No preview frames leave the device.

After a shot, briefly lift/remove the page, then position the next one. A page-change/ink-fingerprint guard prevents repeated automatic shots of a static page. The camera stays open as pages upload and start background processing. Choose **OK, continue** to process all uploaded pages directly, or **Close camera** to return to the page list. A blur/darkness warning opens the existing Retake/Keep anyway card; upload failures require review and cannot be skipped. The selected patient and early mismatch warning remain visible in the camera; automatic capture pauses on a mismatch until locally acknowledged. That acknowledgment does not resolve the physician's backend identity gate.

The manual shutter and **Auto capture** toggle remain available. Manual capture preserves the full frame, so an uncertain or stale edge estimate cannot trim the source. **Use phone camera instead** opens the original native camera flow if permission, live preview or detection is unavailable. Low-contrast backgrounds, glossy/folded pages, very similar pages or unclear edges may require manual capture. Detection uses conservative browser-side heuristics, not a guarantee of legibility. Camera resolution/focus depend on the device and browser; test on the intended phone. Guide thresholds, stability delay, page-change guard and analysis rate are grouped in `web/src/cameraDetection.ts`.

The camera stops on close, navigation, tab hiding or page exit, including a permission request that resolves after closing. Frames and fingerprints are held in memory only; nothing is written to browser storage. The English/German selector also localizes camera controls and messages. Clinical source review and source highlighting remain unchanged.

### Background page processing

Each completed upload immediately queues its pages for OCR, optional independent Mistral OCR and page extraction. PDF uploads are split into physical pages before queueing. The global queue defaults to three simultaneous page jobs (`PAGE_PIPELINE_CONCURRENCY=3`, bounded to 1–12). Capture stays available while jobs run. Status chips show Queued, Reading, Extracting, Extracted N items or Needs retake, with a processing Retry action for failed jobs. No failed page is silently skipped.

The previous page's last section heading and table headers are supplied as masked **context only: do not extract from context**. This dependency waits for OCR/context readiness, never the previous page's model extraction. Source quotes remain page-local and exact. Sections such as admission and discharge medication remain distinct in review. Page-average OCR confidence below `PAGE_OCR_CONFIDENCE_THRESHOLD=0.8` prompts an early retake; page identity mismatches immediately show a red warning with only the compared name/date.

Retake/delete cancels the old job generation and refreshes dependent extraction. Reorder invalidates the final check and refreshes context-dependent extraction using cached OCR. Already-sent provider calls may finish, but cancelled generations cannot publish results. Stale browser poll responses are rejected by case version. Scan images stay in case temporary storage and browser memory; no browser persistence is added.

**Process** waits for unfinished jobs, then reconciles cached OCR in code without rereading completed pages. Explicit, nonconflicting continued table rows can be joined; ambiguous layouts remain separate for manual review. Duplicates are merged only within the same section and compatible clinical values/status, retaining every source quote and highlight. Every physical source is rechecked. Physician review, identity acknowledgment, handwriting and source blocks still apply. A failed final attempt keeps the pages; an explicit retry reruns failed work, reusing successful OCR where available.

Processing times includes each page's upload-to-done duration and **Wait after Process**; page-work totals are labeled separately because they overlap in wall time. `GET /api/cases/{id}/metrics` returns both step and page timings. Run `python scripts/check_background_pages.py` against the running stack for a fictional two-page live acceptance test; it prints timings/status only.

### Reliable intake delivery

`POST /cases/{id}/submit-intake` returns HTTP 202 and an `intake_id`. A stable identifier makes repeat requests idempotent. Before acknowledging, the reviewed case is atomically saved to a Docker-volume outbox. PDF assembly and FHIR posting run in the background, with three attempts and exponential backoff (0.5 s, 1 s by default). Delivery state is `sending`, `delivered` or `failed`, with a clear reason and Retry in the summary/transfers flow. The outbox resumes sending work after a backend restart; no accepted intake is silently discarded.

The single standard FHIR R4 transaction contains Binary + DocumentReference, a collection Bundle, a requested `code-and-import` Task whose focus is that Bundle and input is the document, and Provenance. Collection members carry Condition/MedicationStatement transcription, Patient/Encounter references by identifier, exact schema and standard structured timing. No ATC is added. Only source-stated ICD codes are copied. Certainty uses verificationStatus (G confirmed, V provisional, A refuted, Z confirmed with resolved clinicalStatus), retaining the original source marker in the note. A standard Parameters member preserves the reviewed contract and audit metadata for KIS reconstruction. Nested clinical resources are not independently posted into the chart.

Provenance identifies the capturer as enterer, transcription confirmer as verifier, review-policy version and second-reader summary. Every posted resource uses conditional creation: business identifiers, or searchable tags for Binary/Provenance because those R4 types have no identifier element. Images/PDFs remain in per-case storage until delivery acknowledgment, then local source files/OCR are deleted. The received source PDF lives in HAPI. Persisted delivery receipts retain the reviewed summary/audit data in the local Docker volume.

## Stage 2: code and finalise in the KIS

Open **Incoming documents**. Its data comes only from HAPI `Task?status=requested`, newest first, with patient, received time, capturer, transcription confirmer and counts. The chart banner links to the documents awaiting coding. Intake content stays out of chart searches; the chart shows final imports (and pre-existing legacy final records).

Open a Task: the original PDF is on the left, immutable transcription and certainty/status on the right. Each diagnosis has candidate ICD-10-GM suggestions; each medication has an ATC suggestion where the installed exact mapping knows it. **Accept**, **Change** (MCP search) and **No code** record coding decisions without modifying any clinical text. Choices are persisted on the FHIR Task. UI version checks and an atomic If-Match Task update protect against concurrent finalisation.

All catalogue search/get/validate/ATC operations go through the official MCP client over streamable HTTP. Only locally masked diagnosis wording or drug names, and codes, are sent to MCP; never whole pages, source quotes or patient records. ICD choices for a document are proposed in one GPT-4.1 request, with a separate candidate enum/null constraint per diagnosis. Out-of-list codes are rejected. The human must accept every decision. Provider failure leaves manual candidate/No code choices available; MCP failure keeps the intake open with a clear message.

The compatibility panel shows per-item validity, catalogue versions/demo flags, and **ISiK validation: 0 errors, N warnings**. Run it on demand; it also runs automatically before **Finalise to patient record**. Finalisation uses the existing `isik_r4` adapter with the intake and MCP-validated confirmed codes, validates the complete transaction, posts final resources, and atomically completes the Task with output references. Coding Provenance records the coding user and catalogue versions in addition to the original enterer/verifier. Errors leave the Task open. Only configured coding roles can finalise.

## Terminology MCP server

`services/terminology-mcp` uses the official MCP Python SDK 1.26.0 / FastMCP, streamable HTTP on port 8100. The implementation lives in the shared installable `packages/clinical_terminology` package, used by the backend and MCP service. Backend compatibility imports preserve existing callers; the KIS coding service uses the MCP CLIENT, not those direct imports.

Read-only tools:

- `search_icd10gm(text, limit)`
- `get_icd10gm(code)`
- `validate_icd10gm(code)`
- `lookup_atc(substance_or_brand)`
- `validate_atc(code)`
- `catalogue_info()`

Put BfArM ICD-10-GM **2026 systematic semicolon-separated TXT files plus readme** in `data/icd10gm/`, then restart backend/MCP. Code/title/terminal columns are detected; nonterminal codes cannot be selected. Without installed files, the attributed fictional/demo subset is used and labelled. `fixtures/atc_demo.json` is a small exact-substance demo mapping, not a comprehensive medication/brand catalogue. Unknown drugs get no suggestion; a production system needs an appropriate maintained catalogue.

### Connect another MCP client

Start the stack, then add a **Streamable HTTP** MCP connection with URL `http://localhost:8100/mcp` in a client that supports that transport. No stdio wrapper or Azure key is needed for these read-only local tools. With Node.js installed you can also run:

```sh
npx @modelcontextprotocol/inspector
```

In the inspector select Streamable HTTP, enter that URL, connect, list tools and call `catalogue_info`. Send only diagnosis wording, drug names or codes. Keep port 8100 local; never forward it through the phone tunnel.

## Persistent ISiK validation and timings

The `validator` service embeds the official checksum-pinned **HL7 validator 7.0.8** in a persistent Java 17 JVM via JPype. It loads core R4 **4.0.1**, `de.gematik.isik#6.0.0` (ISiK stage 6), `de.basisprofil.r4#1.6.0` and pinned dependencies once, then warms profile validation with fictional fixture content. No JVM is started per request. Cached reports are bounded and contain only sanitized outcomes. Java diagnostic output is suppressed; service logs contain durations/counts, not clinical content.

The target is less than five seconds per check after warm-up, not a guarantee for arbitrary documents/hardware. Each response includes `duration_ms`; `/health` inside the validator network reports readiness and one JVM start. A fresh live acceptance run measured intake acceptance at 20 ms, compatibility validation at 736 ms and the complete final transaction (including Task) at 1048 ms with zero errors. Existing Task references are resolved only against the configured HAPI server, without redirects. Identical repeated checks can be faster through the report cache. Terminology validation runs offline (`tx n/a`); catalogue code validity is separately checked through MCP. Offline terminology/narrative warnings are visible. This is not ISiK certification or a claim of full remote terminology validation. Errors or unavailable validation always block finalisation, never transcription intake.

Profile/package versions and SHA-256 manifests are in `backend/app/fhir/`. Runtime rejects unverified configured canonicals. To change them, update the config/manifests, run `scripts/fetch_fhir_packages.py --refresh` and `scripts/verify_fhir_profiles.py`, then rebuild. The Docker `fhir_packages` volume retains support packages between runs.

Every case permanently records OCR, identity, masking, extraction, grounding, second-reader and send durations (milliseconds, null if not measured). Extraction excludes measured masking time; second-reader time excludes later primary-pipeline waiting. The small **Processing times** section is in the summary/done screens. `GET /api/cases/{id}/metrics` returns `{case_id, units: "milliseconds", steps: {...}}` without document content.

## Handwriting and source evidence

Scanner and physician review show handwritten-item counts. Legible, grounded handwriting gets an amber **Handwritten - check source** badge; uncertain/unreadable handwriting gets a red **Unclear handwriting** badge. Ordinary Confirm all skips handwritten items. A separate explicit source-check acknowledgment confirms eligible handwritten items together, or a single item's acknowledgment enables OK. Unclear items require Edit/Save or Exclude. Missing details remain Not stated; illegible present values are Unreadable. These detection/confidence heuristics can miss handwriting and do not guarantee legibility.

Source opens the unchanged quote and original page with normalized location highlighting, pinch zoom and pan. PDF pages are rasterized for OCR/source previews; the full original document is assembled as PDF for delivery. Handwriting acknowledgment, edited values, rejected items and review decisions retain provenance/audit history. Images stay in browser memory only: no localStorage, sessionStorage or IndexedDB; object URLs are revoked on deletion/replacement/unmount. Image uploads honor EXIF orientation, resize to a 2500 px long edge, JPEG quality 0.85; JPEG/PNG/PDF uploads have a 15 MB type/signature/size gate.

## Optional independent Mistral reader on Azure

Disabled by default. In [Microsoft Foundry](https://ai.azure.com/), deploy **Mistral Document AI / OCR**, not a Mistral chat model (for example `mistral-document-ai-2512` or `mistral-ocr-4-0` if available in your region/subscription). Review deployment terms/pricing. Copy its full OCR request URL, deployment name and key from the Consume/sample-code page:

```dotenv
SECOND_READER_ENABLED=true
AZURE_MISTRAL_OCR_ENDPOINT=https://<resource>.services.ai.azure.com/providers/mistral/azure/ocr
AZURE_MISTRAL_OCR_KEY=<deployment-key>
AZURE_MISTRAL_OCR_DEPLOYMENT=<exact-deployment-name>
SECOND_READER_TIMEOUT_SECONDS=20
```

Use the actual complete deployment URL, including required query parameters; do not append `/openai/v1/`, `/v1/ocr` or an API version. Authentication uses bearer-key headers as in [Microsoft's request sample](https://github.com/microsoft-foundry/foundry-samples/blob/main/samples-mistral/python/mistral-docai-basics.ipynb). Model availability: [Microsoft catalogue](https://learn.microsoft.com/en-us/azure/ai-services/openai/concepts/models). Response format: [Mistral OCR docs](https://docs.mistral.ai/studio/document-processing/basic-ocr).

Apply settings with `docker compose up --build -d backend web`, then run:

```sh
docker compose exec -T backend python /workspace/scripts/check_mistral.py
```

Expected: `MISTRAL OCR OK`. Failure prints only HTTP status/fixed category. For 401/403 check access/key; for 404 check full OCR URL and exact deployment name; for 429/timeouts check quota/deadline. Keys stay in `.env`, never chat or Git. Live connectivity requires your deployment credentials.

An Azure resource root URL is also accepted: the app appends `/providers/mistral/azure/ocr` for Azure `services.ai.azure.com` and `cognitiveservices.azure.com` hosts. Explicit full URLs stay unchanged. Up to three pages are checked concurrently within the shared deadline, without delaying the primary review. Unavailable results show a sanitized cause such as `HTTP 401`, `timeout` or `empty_response`. The smoke test checks the first fictional PDF page, matching the pipeline's one-page requests.

Explicit free-text schedules (including weekly instructions) are copied as written into review fields. A missing model field can be recovered only from an exact source table row with an explicit matching column heading. Handwriting warnings retain extracted values for source review; editor Save can confirm them without retyping. Missing route/formulation fields remain Not stated. Source quotes and highlighting remain unchanged.

Mistral starts alongside Azure OCR, never holds up opening review, and has a 20-second total collection deadline (configurable 1-60 seconds), no automatic retry, and three concurrent job slots. Larger documents may be partly checked. The same-page, uniquely matched-row comparison distinguishes disagreement from inability to verify; a value elsewhere on the page is not corroboration. Decimal comma/dot normalization is comparison-only. Side-by-side findings never overwrite values. Possible missed-medication lines are capped hints, not automatically added records. Late findings before approval reopen affected confirmed items; after approval they are labelled late and do not change a transfer. Findings arriving after completed delivery are discarded. Raw secondary Markdown is temporary memory only; the browser gets compact findings, not whole pages.

## Azure connectivity checks

```sh
docker compose exec -T backend python /workspace/scripts/check_azure.py
```

This sends a nonclinical chat line and analyzes `fixtures/letters/letter_clean.pdf`, printing only `LLM OK` / `OCR OK`, or HTTP status/sanitized error code. It always checks real Azure even in offline mode. The optional Mistral test is separate. OCR sends original documents to the configured provider; GPT extraction gets locally masked OCR. Enabling the second reader sends original pages to its configured Azure deployment too. Choose appropriate region/provider arrangements before identifiable documents; use fictional fixtures for the hackathon demo.

## Demo on a phone

1. Start the stack. In VS Code's **Ports** view, forward **5173** and choose access/visibility that works on your phone (sign in on the phone if required). Alternatively use `ngrok http 5173`.
2. Open that generated **HTTPS URL** on the phone; localhost there refers to the phone, not the laptop. Forward only 5173, never backend 8000, HAPI 8080 or MCP 8100.
3. Sign in as `dr.demo` / `2222` for the shortest flow, or use the MFA/physician queue flow. Select Erika Mustermann and upload `fixtures/letters/letter_clean.pdf`, or capture multiple pages. Review the transcription and Send to KIS.
4. Keep the laptop on `/workstation/intake`. The Task appears on its next five-second refresh. Open it, make coding decisions, check compatibility and Finalise. The patient chart then shows the final rows as NEW for ten minutes, with source and the original PDF.

All UI and API traffic uses the same secure tunnel. Stop the tunnel when finished. Reload the phone after rebuilding the web image.

## Tests and live acceptance

```sh
docker compose exec -T backend python -m pytest /workspace/backend/tests -q
docker compose exec -T web npm test
docker compose exec -T web npm run build
```

Tests cover safety/roles, source immutability, handwriting and secondary-reader review, fast intake under 300 ms with delayed delivery, three retries/source retention, stable identifiers, real MCP server/client exchange, readonly coding, Task completion and finalisation failure. Unit tests isolate delivery storage and do not require live Azure. HAPI integration remains opt-in via `RUN_HAPI_INTEGRATION=1`.

For a host Python 3.11+ environment:

```sh
python -m venv .venv
# Activate .venv for your shell, then:
python -m pip install -r backend/requirements.txt -e packages/clinical_terminology
python -m pytest backend/tests -q
python scripts/check_two_stage.py
```

The last script requires the live stack and real Azure (fallback off), writes fictional imports to HAPI, measures intake latency, proves the chart stays unchanged during intake, then exercises MCP coding, official validation, Task completion, idempotent finalisation and chart import. It prints only statuses, IDs, counts and timings. Phone camera/layout verification is manual. Older direct-transfer scripts describe the earlier one-stage flow; use `check_two_stage.py` for this branch.

## Operations and limits

### Structured phone summary and dates

After review, **Review & transfer** shows a summary built locally by code from confirmed/edited items only. Rejected and pending items are excluded. Diagnoses and medications are grouped newest first; stopped medications have their own list. Tap an entry for its source crop or use **Copy summary**. MFA users can open the same confirmed-only summary as a read-only preview.

Patient details and ages use the selected KIS patient. Age at document date is shown only when a complete document date is known. Dates and stay periods keep their source wording; missing item dates use an explicit **date from document** label, or **No date stated**. This display grouping never assigns a clinical onset or medication date. Date fields can be edited or marked Not stated, with edit history. Unsupported dates are dropped with a warning and never block review.

FHIR exports only explicitly grounded item dates: diagnosis onset, medication start for “since”, or end for “stopped”. Year/month precision is preserved without inventing a day. No extra OCR or AI summary request is made.

For a fictional example, upload `fixtures/letters/letter_dates.pdf` to the seeded Erika Mustermann patient, review the items, then open Review & transfer. Regenerate it with `python scripts/make_date_letter.py` (requires ReportLab). With the live stack and Azure configured, `python scripts/check_date_summary.py` checks date extraction, intake delivery and official ISiK validation, then completes a fictional transfer. It prints only checks, counts, timings and IDs.

- Status/logs: `docker compose ps` and `docker compose logs --tail=100 backend terminology-mcp validator fhir web`. Do not paste `.env` or clinical/provider payloads into logs.
- Update: `docker compose up --build -d`. Restarting backend clears sessions and unfinished pre-send captures; queued/delivered outbox records recover from `capture_storage`.
- Stop: `docker compose down` preserves named volumes, but **HAPI has no persistent database volume configured**. Received intakes/final records must not be assumed to survive HAPI container removal/recreation. Preserve that server for the demo. Removing `capture_storage` loses pending delivery evidence/receipts.
- Empty directory at first startup: wait for HAPI/seeding, then refresh. If a port is occupied, free 5173/8000/8080/8100 before starting.
- Validator warming/unavailable: the Task stays open; wait and retry compatibility/finalisation. The phone can still queue intake.
- Failed delivery: use Retry; source pages remain until acknowledgment. Review extraction errors return to capture with pages intact.
- The HTTP PIN accounts and local services are demo infrastructure, not production authentication or a connection to TUM systems. HAPI-only workstation reads prove receipt; no workstation endpoint reads capture case memory.

### Continuous phone scanning

Capture page opens an in-app rear camera that stays open after each photo. Tap the shutter for the next page, then **OK, continue** to process every uploaded page. Auto capture remains experimental and off by default in Settings. Manual capture keeps the full frame and skips automatic edge analysis. Poor-quality photos still require Retake/Keep anyway inside the camera; failed uploads must be resolved before continuing. Close camera returns to the page list without starting processing. If permission or browser support prevents live capture, use **Use phone camera instead**, or upload from gallery/files. Native camera fallback retains the operating system confirmation flow. Camera access requires the HTTPS tunnel URL on a phone.
