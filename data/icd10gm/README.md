Place the BfArM ICD-10-GM 2026 systematic semicolon-separated TXT files and readme here.
Keep the distribution's code/title/terminal columns and original German titles.
The backend mounts this directory read-only and loads it once per process.
With no TXT files installed, it uses the visibly marked attributed demo subset.
Do not place patient documents in this directory.

## Official local installation

This workstation has the BfArM ICD-10-GM 2026 systematic metadata release installed
(classification date 12 September 2025): 16,905 entries, 14,370 terminal codes.
The official loader uses field 2 for terminal status, field 7 for the dotted code
and field 9 for the complete German class title. Statistical mortality/morbidity
lists are excluded. Original files, download conditions and attribution remain
unchanged; `installation.json` records the source and archive checksum.

Source: [BfArM 2026 metadata download](https://www.bfarm.de/SharedDocs/Downloads/DE/Kodiersysteme/klassifikationen/icd-10-gm/version2026/icd10gm2026syst-meta_zip.html).
Download the ZIP through BfArM's download-conditions page and extract its contents
here, retaining the readme and directory structure. Catalogue data is ignored by
Git: another checkout needs its own installation.

The 28 January 2026 corrigenda was reviewed and retained locally. It concerns age
metadata and previous-version mappings; this loader does not use those fields.
Keep the source files unchanged and consult the official instructions when adding
age-dependent coding rules or version mappings.

After installing data, reload the cached catalogue in both services:

```sh
docker compose restart backend terminology-mcp
```

If the shared loader code changes, build it first instead:

```sh
docker compose up --build --no-deps -d backend terminology-mcp
```

MCP `catalogue_info` must report ICD version `2026`, `demo_subset: false`.
Reload the KIS intake after the services are ready. Full catalogue coverage does
not guarantee a suggestion: no suitable match or insufficient specificity can
still yield No suggestion, and the clinician retains the final coding decision.
