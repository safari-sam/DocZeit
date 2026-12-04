# Two-stage implementation progress

Branch: feature/two-stage. Existing uncommitted handwriting/second-reader changes preserved.
No AGENTS.md found in workspace or parent directories.

Implemented:
- Permanent OCR/identity/masking/extraction/grounding/second-reader/send timings and metrics endpoint.
- Fast Pydantic-gated intake, standard R4 collection + source PDF + Task + Provenance.
- Three-attempt background delivery; persistent outbox/capture volume; status/retry and idempotent IDs.
- Shared terminology package, official MCP SDK 1.26 streamable HTTP server/client; real MCP integration test passed.
- HAPI-only Incoming documents and coding endpoints/UI, readonly transcription, batched candidate-constrained ICD call.
- Final ISiK transaction, mandatory KIS validation, Task completion with optimistic version check.
- Persistent official HL7 validator 7.0.8 through JPype, one JVM per validator service.

Evidence so far:
- Live real-Azure fictional letter: submit-intake HTTP 202 in 111 ms; Task 1018 delivered; chart unchanged during intake.
- Real MCP candidates/code checks work over HTTP.
- Official warm validation: 0 errors, 86 offline/narrative warnings, 1182.78 ms (first measured valid request); repeat 4.57 ms.
- Live Task 1018 finalisation posted 17 resources and completed Task (older deployed version validated clinical bundle before Task append; latest code now validates whole transaction including Task).
- Capture/review/role regression tests migrated for async intake semantics, not weakened.

Final verification completed:
- Backend: 185 passed, 1 opt-in HAPI test skipped; UI: 50 passed, production build passed. Six targeted coding/reference tests also passed after the final resolver fix.
- Validator fixes baked into the image. Restricted reference resolver reads existing Patient/Practitioner/Bundle/DocumentReference resources from the configured HAPI server without redirects or arbitrary URL access. The complete final transaction, including Task, is validated before posting.
- Fresh live acceptance via scripts/check_two_stage.py with real Azure and fictional letter_clean: intake 202 in 20 ms; Task 1060 delivered; chart unchanged before coding; real MCP suggestions and choices; compatibility 0 errors/86 warnings in 736 ms; full final transaction 0 errors/92 warnings in 1048 ms; Task completed and removed from worklist; final chart counts increased; repeated finalisation idempotent; metrics verified.
- One persistent JVM, warm-up 44.5 seconds. Warnings remain visible (offline terminology/narrative diagnostics); no validation errors were bypassed.
- README documents installation, two-stage operation, MCP clients, secure phone tunnel, roles, validator, delivery and measured timings.
- Physical phone interaction and visual browser QA were not exercised in this CLI acceptance run.
- No commit/push requested or performed for this feature. Changes remain on feature/two-stage.

Final review against the attached feature text found and removed the legacy phone Processing "coding" step. Final send now returns only intake_id + delivery status (not OCR/case content). Persisted HAPI acknowledgment precedes source cleanup. Source confirmation time remains distinct from KIS coding Provenance time.

Follow-up from phone screenshots:
- Explicit weekly/free-text schedules are extracted and recovered from exact, headed source table cells when omitted by the model. No route/formulation guessing. Handwriting uncertainty retains copied field values with individual source-review gates and unchanged highlighting.
- Editor prefills retained legacy unreadable values for explicit Save without retyping; source-review explanation is concise amber guidance.
- Fixed Azure resource-root OCR configuration by resolving the documented provider OCR route. Live configured deployment now returns MISTRAL OCR OK; deployed ReaderJob completed the fictional fixture in 2181 ms. Pages run concurrently (up to three globally), within the existing nonblocking deadline. Failures expose only fixed categories/status, not provider content.
- Regression checks: 188 backend passed, 1 opt-in skipped; 51 frontend passed; production build and diff check passed. Backend/web rebuilt and running. Existing sent records and historical second-reader reports were not rewritten.

Background page processing completed:
- Upload immediately queues physical pages in a globally bounded executor (default 3, configurable). Primary OCR and independent reader run while capture continues; page extraction receives masked context-only headings/headers after the predecessor's OCR/context readiness, not its extraction.
- Page status, average-confidence retake warning and minimal name/date mismatch feedback are polled on capture. PDF uploads split into distinct stable page IDs, and the UI represents every resulting page. Browser case-version guards reject stale polling responses.
- Retake/delete cancel generations and invalidate dependent extraction; reorder refreshes extraction context from cached OCR and marks the final check outdated. Cancelled provider requests cannot publish results. PDF rendering/deletion is serialized locally while network work remains concurrent.
- Process waits for pending jobs, refuses failed pages, then reconciles cached OCR in code. Explicit nonconflicting split rows can join; compatible duplicates retain all physical sources. Admission/discharge sections remain distinct; section assignment uses physical location for OCR tables appended after body text. Every source is rechecked, source highlighting remains available, and source metadata survives intake/final FHIR output. Existing clinical review and authorization gates remain.
- Permanent per-page upload-to-done timings and wait-after-Process are exposed by the metrics endpoint and summary/done/KIS Processing times. Cached OCR duration is retained through reorder; successful transfer discards page-job OCR/text caches.
- Live two-page fictional acceptance: both pages extracted before Process, second reader complete, duplicate sources retained; review opened in 27 ms, measured reconciliation/wait 8.76 ms. Full two-stage live acceptance also passed: intake 43 ms, 0 ISiK errors, Task completed, final-only chart and metrics verified.
- Regression suite: 198 backend passed, 1 opt-in skipped; 55 frontend passed; production build and diff check passed. Final targeted queue/pipeline run: 74 passed. Backend/web rebuilt and running. Physical phone interaction remains to be exercised by the user.
- Changes remain uncommitted on feature/two-stage, including the prior screenshot follow-up.

Frontend follow-ups:
- Mistral/second-reader status notices, comparisons and timing rows are hidden from all frontend screens; backend checks and safety data remain active.
- English/German selector added to shared login, scanner header and KIS header. UI-owned messages use a local typed translation function/catalogue; locale changes do not navigate or reset state. Only the nonclinical language preference is stored in the browser. Source quotes, patient/drug names, free-text schedules, catalogue wording and raw FHIR JSON remain unmodified; protocol enum values remain English.
- Dates follow the selected locale. Source highlighting, clipboard clinical wording and unsaved field values are covered by bilingual tests, including an English clinical value that matches a translatable UI label.
- Latest frontend checks: 55 tests passed; production build passed. Web service rebuilt; language module and German catalogue both served with HTTP 200. No backend change or restart was required for localization. Changes remain uncommitted.

Camera guide and auto-capture implemented:
- In-app rear-camera preview with tracked document outline, green stability/readability indicator and automatic shutter. Conservative local brightness/edge/shape/blur checks, stable-frame timer, page-away cue and normalized ink fingerprint gate repeated captures. No preview network calls or new dependencies.
- Automatic captures use padded perspective correction and the existing image-size limit. PNG intermediate avoids another JPEG recompression. Manual shutter preserves the full frame. Every capture enters the unchanged image quality, upload and background-page pipeline; the scanner stays open for subsequent pages. Retaking a failed page is allowed; normal automatic scanning pauses on upload/job failure. Quality cards still require Retake/Keep anyway.
- Selected patient, early identity mismatch and OCR retake warnings remain visible inside the camera. Mismatches pause auto capture until locally acknowledged; this does not change backend identity approval. Manual/native camera fallbacks remain available. English and German camera controls/messages are included.
- Streams stop on close/native handoff, unmount/navigation, hiding or page exit. Late permission responses are stopped. Frames/fingerprints are memory-only, with no browser storage or image logging.
- Verification: 72 frontend tests passed; production build passed. Final targeted camera/detection/upload suite: 22 passed after the manual full-frame safeguard. Tests cover stable automatic capture and next-page rearming, static duplicate blocking, dark/blank/clipped pages, homography/padding, permission denial, late permission cleanup, hidden-tab cleanup, native handoff, patient/quality warnings, continuous uploads and failed-page retake. Web image rebuilt; camera modules return HTTP 200.
- Physical phone camera/focus/lighting have not been exercised in this environment. Conservative edge detection may require manual capture for low-contrast or unusual documents. README includes phone usage, privacy, tuning and fallback instructions. Changes remain uncommitted.

Camera default restored at user request:
- Native phone camera is again the default for Capture page/Add page/Retake. No live stream or guided scanner is opened unless the user explicitly enables it.
- Added a settings gear to the phone app header (upper-right on mobile), sign-in and workstation header. Auto capture (experimental) is off initially, can be toggled on/off and remembers only this nonclinical preference. Existing upload, background processing and review behavior are unchanged.
- English/German setting labels explain calibration status. Tests verify native default, opt-in continuous capture, and switching back to native. Latest full frontend suite: 73 passed; targeted capture/settings round-trip: 8 passed; production build passed. Web image rebuilt and running. Changes remain uncommitted.

Structured patient summary and source dates (2026-11-28):
- Added exact optional item/document/stay text, code parsing with retained partial precision, source grounding and nonblocking date warnings. Editors record date changes and allow Not stated.
- Phone summary is deterministic and confirmed/edited-only, with rejected counts, KIS demographics/age, explicit document-date origin, newest-first groups, separate stopped medications, crop/full-page source navigation, clipboard fallback and MFA read-only access. English/German controls preserve clinical source wording.
- Partial dates map to Condition onset and MedicationStatement start/end only when explicit; document-date grouping does not populate clinical FHIR dates. No additional model/OCR calls.
- Added fictional letter_dates.pdf (rendered and visually checked), generator, and check_date_summary.py live acceptance.
- Verification: backend 222 passed, 1 skipped; frontend 79 passed; production build passed. Final labelled-document-date regression suite 24 passed.
- Live Azure acceptance: four item dates, letter date and stay grounded; Process-to-review 10.4 seconds. Official ISiK validation: 0 errors. Dated transfer completed through KIS intake/finalisation (fictional case CASE-26-161025F7).
- Rebuilt backend/web only, preserving HAPI. Physical phone verification remains manual. Changes are uncommitted.

Page-to-page identity advisory (2026-11-28):
- Added small English/German capture notices for a missing patient name or DOB, and name/DOB differences from the preceding page. View page opens the original. No detected identity values are copied into the notice or logs.
- Reuses OCR in memory, with no extra provider requests. Recomputes when adjacent OCR arrives out of order and excludes cancelled/retaken jobs. Existing patient selection and review rules are unchanged; the new notices never disable capture/Process.
- Verification: 224 backend tests passed, 1 skipped; 80 frontend tests passed. Includes missing-name/DOB, changed identity, normalized name/date formats, late predecessor OCR, cancellation and enabled capture/Process controls.

DocZeit branding (2026-11-28):
- Login uses a responsive, code-native vector rendition of the shared hourglass/wordmark, its German brand tagline and localized English/German product promise. The original image was not available as a filesystem asset.
- Updated shared action colour to deep purple with mint accents, soft login backdrop, keyboard focus outlines and compact DocZeit app header. Clinical warning/severity colours and source text remain unchanged. No external fonts/images or network dependencies added.
- Verification: 80 frontend tests passed and production build passed; web container rebuilt. Physical phone layout verification remains manual.

Explicit OK review and card hierarchy (2026-11-28):
- Individual OK is available for source-check/handwriting concerns and records explicit physician source acknowledgment without forcing editor navigation or another checkbox. Source concerns become retained warnings, with original flags in edit history and an audit event. Grounding is not upgraded and clinical values/source quotes are not rewritten.
- Warning descriptions are visible inline, including the actual failed source check. Acknowledged warnings remain visible and travel in FHIR source annotations. Bulk confirmation rules, identity confirmation, role/lock checks, extraction, coding and validation remain unchanged.
- Clinical titles increased to 16px/750 weight, details 12px, explanatory notes 11px with a bold 12px label; same OK/Edit/Source flow.
- Verification: full backend 226 passed, 1 skipped; frontend 80 passed; production build passed. Backend/web rebuilt. Physical-phone visual check remains manual. Changes are uncommitted.

Continuous manual phone capture (2026-11-28):
- Capture/Add page now open the in-app rear camera in manual mode by default; successful captures upload while the same stream remains open for subsequent pages. Auto capture stays opt-in in Settings. Manual mode skips edge analysis and preserves the full frame.
- OK, continue stops the camera and starts processing all saved pages. It is disabled during capture/upload or unresolved failures. Close camera returns to page management. Native-camera fallback remains available for unsupported browsers/permission problems.
- Quality Retake/Keep anyway decisions now render inside the camera portal, retaining focus containment and preventing an invisible pending decision behind the scanner. Camera stream cleanup remains unchanged.
- Verification: 82 frontend tests passed; TypeScript/production build passed. Tests cover two manual captures on one stream, disabled finish until ready, one-click processing after captures and in-camera quality decisions. Web rebuilt. Physical iPhone testing remains manual.

Official ICD-10-GM catalogue installation (2026-11-28):
- Downloaded the official BfArM 2026 systematic metadata archive through its download-conditions form. Retained original files, readme, conditions and reviewed 2026-01-28 corrigenda locally under ignored data/icd10gm. Installation manifest records source URL, classification date and SHA-256.
- Loaded 16,905 entries / 14,370 terminal codes. Added explicit official metadata parsing (T/N field 2, dotted code field 7, complete title field 9) and excluded mortality/morbidity lists. Original source data remains unchanged. Age metadata and prior-year mappings are not used by this loader.
- Rebuilt backend and terminology-mcp only; live MCP catalogue_info confirms 2026 and demo_subset=false. Search, exact code lookup and terminal validation passed against the full catalogue. HAPI and its clinical records were not recreated.
- Verification: 227 backend tests passed, 1 skipped. Demo-search test isolated to its fixture so a local full installation does not change its expected ranking.
- Removed unused Docker build cache (20.31 GB plus 427 MB older cache) during a slow rebuild; no images/containers/volumes or app data removed. Initial PowerShell free-space output was misread as zero; direct Python disk check confirmed 706 GB free.
- Existing README.md user edits preserved. Changes are uncommitted; catalogue files remain excluded from Git. Full coverage does not guarantee that a clinical observation has a suitable code suggestion.
