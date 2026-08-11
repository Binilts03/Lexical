# Lexical Context

## Domain Language

- Tenant: the CA firm account. Persisted business rows must be tenant-scoped.
- User: a tenant member authenticated by bearer token in production. `X-User-Id` is only a local/test fallback.
- Client entity: the non-corporate reporting entity for which financial statements are prepared.
- Engagement: one reporting period for one client entity. The status flow is `DRAFT -> IN_REVIEW -> APPROVED -> EXPORTED`.
- Source data: finalized accounting data analysed ephemerally from ordinary Tally XML, Tally NCE XML, or `.xlsx`; previous financial statements are currently analysed from structured `.xlsx` only. PDF/OCR analysis fails closed until isolated document processing is implemented and proven.
- Source analysis: authenticated raw request bytes are parsed in memory, signed for short-lived browser review, then discarded. Only user-confirmed normalized rows/facts, validation results, versions, and audit metadata persist.
- Normalized ledger: persisted ledger balance row after parser-specific cleanup and sign normalization.
- Classification: persisted ledger-to-ICAI-note mapping. Unknown or ambiguous rows stay reviewable; manual overrides carry reviewer audit fields.
- Compliance profile: persisted signatory, CA, UDIN, and MSME disclosure fields required by final export gates.
- Export: generated XLSX or PDF artifact stored in object storage and logged in PostgreSQL.

## Current Architecture Facts

- Source analysis and confirmation are synchronous. No raw-file ingestion queue or worker exists.
- Export generation is currently synchronous inside the API request; it should move to a job boundary before large/batch output generation.
- Runtime PDF generation uses ReportLab.
