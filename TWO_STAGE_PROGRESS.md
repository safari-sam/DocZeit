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
