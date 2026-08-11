---
kind: doc
type: analysis
domain: []
status: draft
links:
  - financial-source-import-and-comparative-autofill-research.md
  - source-analysis-implementation-plan.md
  - ARCHITECTURE.md
---

# OCR and PDF extraction landscape for financial statements

Research date: 11 August 2026

## Decision

**Do not enable scanned-PDF comparative auto-fill in production yet.** OCR is technically feasible and the API cost is not the blocker, but no vendor benchmark proves safe extraction of Indian non-corporate financial statements, exact comparative-period isolation, signs, units, note mappings, and accounting reconciliations together. Keep the current fail-closed PDF behavior while running the benchmark below.

The recommended evaluation order is:

1. **Born-digital PDF baseline:** native PDF extraction through Docling's standard pipeline, retaining geometry and table structure.
2. **Best managed candidate:** Mistral OCR 4 through the stateless `/v1/ocr` endpoint, but only after Scale-plan Zero Data Retention (ZDR) is explicitly approved and verified for the organization.
3. **Best self-hosted candidate:** PaddleOCR-VL 1.6 in a network-disabled, ephemeral GPU worker.
4. **Independent managed control:** Google Document AI Layout Parser or Enterprise Document OCR, using synchronous processing where possible.

If no candidate passes every financial safety threshold, put scanned PDF on the roadmap and continue accepting previous-year Excel plus manual entry. OCR may propose values for human review; it must never establish the reporting period or commit figures by itself.

## What OCR can and cannot prove

OCR/document parsers can recover text, coordinates, reading order, and approximate table structure. Newer document models can also return block types, tables, and confidence scores. They do **not** prove that:

- a column belongs to the immediately preceding reporting period;
- a parenthesized number is a negative amount rather than a note reference;
- a displayed unit such as `Rs. in lakhs` applies to every recovered table;
- two visually adjacent values were associated with the correct row and year;
- a source is final, audited, complete, or for the same entity; or
- the Balance Sheet, Statement of Profit and Loss, notes, and cash-flow figures reconcile.

Those are separate deterministic period, geometry, accounting, and human-review gates. Vendor confidence is useful for triage, not authorization.

## Current options

| Option | Extraction strengths | Privacy/deployment | Current economics | Lexical assessment |
| --- | --- | --- | --- | --- |
| **[Mistral OCR 4](https://mistral.ai/news/ocr-4/)** | Returns Markdown plus bounding boxes, block types, tables, and word/page confidence; supports 170 languages. Mistral reports leading public and internal results, but also says aggregate document benchmarks are only directional and recommends evaluation on customer documents. | API or enterprise self-hosted single-container deployment. [ZDR covers stateless `/v1/ocr` only](https://help.mistral.ai/en/articles/347612-can-i-activate-zero-data-retention-zdr), requires a Scale plan and discretionary approval; Files, batch files, libraries, and other stateful products are excluded. | API: USD 4/1,000 pages; Batch: USD 2/1,000; Document AI: USD 5/1,000. A 50-page statement is about USD 0.20 through the ordinary OCR API. | **Primary managed benchmark candidate.** Use raw extraction with geometry/confidence, not schema-generated financial answers. Do not use without verified ZDR or a self-hosting agreement. |
| **[PaddleOCR-VL 1.6](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.6)** | Apache-2.0 1B-parameter model for page parsing, text, tables, charts, formulas, seals, and spotting. The project reports 96.33% on OmniDocBench v1.6 and provides JSON/Markdown output. | Fully local/self-hosted. [Official production guidance](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/pipeline_usage/PaddleOCR-VL.en.md) recommends a dedicated inference service; GPU-backed vLLM deployment is documented. | No per-page license fee; GPU, operations, patching, model download, and benchmarking costs remain. | **Primary self-hosted benchmark candidate.** Attractive privacy and licensing, but vendor/general benchmarks do not establish accuracy on Indian financial statements. |
| **[Docling](https://github.com/docling-project/docling/blob/main/README.md)** | Hybrid native PDF parsing, OCR, layout, reading order, TableFormer table structure, lossless document JSON, and [multiple OCR/VLM backends](https://docling-project.github.io/docling/reference/pipeline_options/). It can keep reliable born-digital text native and apply OCR selectively. | Local and air-gapped operation; remote services require an explicit opt-in. Code is MIT, while individual model licenses must be checked. | No service fee; CPU works for standard parsing, while heavier OCR/VLM modes may need GPU capacity. | **Best orchestration/native baseline.** It is a pipeline rather than a single superior OCR model. Benchmark its standard pipeline and a Paddle/other OCR backend separately. |
| **[Google Document AI](https://cloud.google.com/products/document-ai/pricing)** | Enterprise OCR, Layout Parser, Form Parser, custom extractors, tables, and geometry. | [Google states](https://docs.cloud.google.com/document-ai/docs/security) customer documents/predictions are not used to train Document AI. Synchronous documents are processed in memory and not persisted to disk; batch input has a failsafe TTL of one day. Supports data residency, VPC Service Controls, CMEK, and Access Transparency. | Enterprise OCR USD 1.50/1,000 pages; Layout USD 10/1,000; Form/custom extraction USD 30/1,000. A 50-page Layout run is about USD 0.50. | **Strong managed control.** The clearest public no-persistence statement applies to synchronous processing. Still requires a DPA, regional review, and a Lexical-specific benchmark. |
| **[Azure Document Intelligence](https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/model-overview?view=doc-intel-4.0.0)** | Read, Layout, tables, prebuilt models, custom neural/template extraction, page ranges, and bounding regions. | [Data is processed in the resource region](https://learn.microsoft.com/en-us/azure/foundry/responsible-ai/document-intelligence/data-privacy-security), but Microsoft stores input and results for 24 hours after analysis unless Delete Analyze Result is called earlier. Early deletion is not the same as zero retention. | [Page-metered and region-dependent](https://azure.microsoft.com/en-us/pricing/details/document-intelligence/); the official pricing page/calculator is authoritative. The [free tier analyzes only the first two pages](https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/service-limits?view=doc-intel-4.0.0) of a request. | **Useful benchmark control, not compatible with literal zero retention by default.** Consider only if the retention requirement is contractually changed or a qualifying container arrangement is accepted. |
| **[AWS Textract](https://docs.aws.amazon.com/textract/latest/dg/how-it-works-analyzing.html)** | Text/handwriting, tables, forms, queries, signatures, and custom-query adapters. Tables include cell relationships, geometry, and confidence. AnalyzeExpense targets receipts/invoices, not general financial statements. | [HTTPS and regional AWS controls](https://docs.aws.amazon.com/textract/latest/dg/data-protection.html) are documented. AWS explicitly documents non-retention for Custom Queries training content, but the reviewed public Textract material did not establish a general zero-retention guarantee for ordinary document-analysis requests. | [Oregon examples](https://aws.amazon.com/textract/pricing/): text OCR USD 0.0015/page; Tables USD 0.015/page for the first 1M pages. A 50-page Tables run is about USD 0.75. | **Optional managed control.** Mature table geometry, but no India-FS-specific evidence and no sufficiently explicit general ZDR statement found. |
| **[Firecrawl Fire-PDF](https://www.firecrawl.dev/blog/fire-pdf-launch) / `/parse`** | Fire-PDF is real: a 2026 Rust-based hybrid parser that classifies pages, uses native extraction for text pages, neural layout analysis and GLM-OCR for scanned regions, and outputs Markdown tables. Firecrawl reports less than 400 ms/page on average versus its prior parser. | Hosted `/parse` supports ZDR only on Enterprise. Firecrawl advertises [immediate deletion/zero-day retention](https://www.firecrawl.dev/enterprise) for Enterprise. The open-source Firecrawl server is [AGPL-3.0](https://github.com/firecrawl/firecrawl/blob/main/LICENSE); the open `pdf-inspector` is only part of Fire-PDF's full neural/OCR pipeline, so self-host parity must not be assumed. | [Self-serve plans](https://www.firecrawl.dev/pricing) are monthly rather than pay-as-you-go; PDF parsing consumes page credits, and Enterprise/ZDR pricing is by quote. | **Convenient challenger, not first choice.** It is optimized for general web/document-to-Markdown ingestion, not auditable financial extraction. [FIRE-1 is unrelated](https://docs.firecrawl.dev/agents/fire-1-extract): it is a beta web-navigation agent, not a PDF OCR model. |
| **[Microsoft MarkItDown 0.1.6](https://github.com/microsoft/markitdown/releases/tag/v0.1.6) + OCR plugin** | A file-to-Markdown utility. Its [OCR plugin](https://github.com/microsoft/markitdown/blob/main/packages/markitdown-ocr/README.md) renders scanned pages and sends images to a user-supplied OpenAI-compatible vision model. It preserves surrounding flow but delegates accuracy to that model. | Local conversion is possible, but OCR sends page images to the configured model provider. The plugin is beta and its [declared dependencies include PyMuPDF](https://github.com/microsoft/markitdown/blob/main/packages/markitdown-ocr/pyproject.toml), so commercial-license due diligence is required despite the plugin's MIT declaration. | Library itself is free; vision-model API and any PyMuPDF commercial licensing are additional. | **Do not use as the extraction engine.** It is a wrapper, not a financial OCR model. Most importantly, the plugin warns and continues when an LLM call fails, which is unsuitable for a fail-closed financial import. It may remain useful as a convenience converter for low-risk text. |
| **[OCRmyPDF](https://github.com/ocrmypdf/OCRmyPDF) + [Tesseract](https://github.com/tesseract-ocr/tesseract)** | Reliable preprocessing/searchable-text baseline: deskew, rotate, multilingual OCR, sidecar text, PDF/A output. Tesseract supports 100+ languages. It does not reconstruct complex financial table semantics by itself. | Fully self-hosted. OCRmyPDF is MPL-2.0; Tesseract is Apache-2.0. [OCRmyPDF explicitly warns](https://ocrmypdf.readthedocs.io/en/latest/pdfsecurity.html) that untrusted PDFs should be isolated in a container or VM. | No API fee; CPU and operational costs only. | **Baseline/fallback only.** Useful for searchability and measuring how much modern document models improve, not sufficient for automatic period-column/table extraction. |

### Primary sources

- [Mistral OCR 4 announcement, features, pricing, benchmark caveats, and self-hosting](https://mistral.ai/news/ocr-4/)
- [Mistral OCR API output and table/block options](https://docs.mistral.ai/studio-api/document-processing/basic_ocr)
- [Mistral ZDR scope and approval process](https://help.mistral.ai/en/articles/347612-can-i-activate-zero-data-retention-zdr)
- [PaddleOCR-VL 1.6 model card, license, usage, and reported evaluations](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.6)
- [PaddleOCR-VL production-deployment guidance](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/pipeline_usage/PaddleOCR-VL.en.md)
- [Docling capabilities, local execution, and license](https://github.com/docling-project/docling/blob/main/README.md)
- [Docling PDF/OCR/table pipeline options](https://docling-project.github.io/docling/reference/pipeline_options/)
- [Google Document AI pricing](https://cloud.google.com/products/document-ai/pricing)
- [Google Document AI security, training, and persistence statements](https://docs.cloud.google.com/document-ai/docs/security)
- [Azure Document Intelligence privacy and 24-hour retention](https://learn.microsoft.com/en-us/azure/foundry/responsible-ai/document-intelligence/data-privacy-security)
- [Azure Document Intelligence pricing](https://azure.microsoft.com/en-us/pricing/details/document-intelligence/)
- [Azure limits and page billing](https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/service-limits?view=doc-intel-4.0.0)
- [Amazon Textract pricing](https://aws.amazon.com/textract/pricing/)
- [Amazon Textract table/document analysis](https://docs.aws.amazon.com/textract/latest/dg/how-it-works-analyzing.html)
- [Amazon Textract data protection](https://docs.aws.amazon.com/textract/latest/dg/data-protection.html)
- [Fire-PDF architecture and performance claims](https://www.firecrawl.dev/blog/fire-pdf-launch)
- [Firecrawl `/parse` and ZDR release](https://www.firecrawl.dev/changelog)
- [Firecrawl plans and Enterprise ZDR](https://www.firecrawl.dev/pricing)
- [FIRE-1's actual web-navigation scope](https://docs.firecrawl.dev/agents/fire-1-extract)
- [MarkItDown 0.1.6 release](https://github.com/microsoft/markitdown/releases/tag/v0.1.6)
- [MarkItDown OCR plugin behavior](https://github.com/microsoft/markitdown/blob/main/packages/markitdown-ocr/README.md)
- [MarkItDown OCR plugin dependencies](https://github.com/microsoft/markitdown/blob/main/packages/markitdown-ocr/pyproject.toml)
- [OCRmyPDF project and capabilities](https://github.com/ocrmypdf/OCRmyPDF)
- [OCRmyPDF untrusted-PDF warning](https://ocrmypdf.readthedocs.io/en/latest/pdfsecurity.html)
- [Tesseract project and language coverage](https://github.com/tesseract-ocr/tesseract)

## Cost and feasibility

At Lexical's likely document sizes, managed OCR itself is inexpensive. A 50-page annual report costs roughly USD 0.20 with Mistral OCR 4, USD 0.50 with Google Layout, or USD 0.75 with AWS Textract Tables at the published example rates. Even hundreds of statements do not make OCR API charges the decisive cost.

The material costs are elsewhere:

- building a hardened asynchronous parser worker instead of running native/ML PDF parsers in the public web process;
- obtaining representative, consented source documents and dual-accountant ground truth;
- preserving geometry and confidence for a usable review UI without retaining raw files;
- implementing exact-period and table-column isolation independently of the OCR prompt;
- maintaining GPU/runtime/model security for self-hosting, or privacy contracts and vendor controls for a managed API;
- handling low-confidence and non-reconciling documents without pressuring accountants to accept bad values; and
- ongoing regression testing as models and dependencies change.

Therefore the feature is **feasible as a review-assisted proposal system**, but not yet feasible as unattended auto-fill. The correct economic comparison is implementation plus accountant review time versus manual comparative entry—not OCR price alone.

## Safest integration shape

Do not add an OCR package directly to the Vercel/FastAPI request path. Use an isolated document-analysis worker with a narrow internal contract.

```text
browser upload stream
  -> signature/page/encryption/size checks
  -> disposable, network-constrained parser sandbox
     -> per-page native/scanned/mixed classification
     -> native extraction OR selected OCR adapter
     -> blocks/tables/bounding boxes/confidence
  -> exact period detector and geometric column selector
  -> canonical financial mapping and reconciliations
  -> preparer review and explicit confirmation
  -> reviewer approval
  -> persist confirmed normalized facts only
  -> purge raw bytes, page images and OCR text on every exit path
```

Required controls:

- Stream into bounded memory or encrypted `tmpfs`; never object storage, database, logs, traces, crash dumps, or analytics.
- Validate PDF signature and structure, reject encryption/passwords in the first release, cap bytes/pages/rendered pixels/runtime, and isolate all PDF/render/OCR subprocesses. OCRmyPDF's own security guidance says untrusted PDFs should be container/VM isolated.
- Deny network egress for local parsing. If a managed OCR adapter is selected, allow only its pinned TLS endpoint and use its verified ZDR mode.
- Use a native-text path for born-digital pages and OCR only scanned/image-heavy regions. This is faster and avoids replacing reliable glyph text with model guesses.
- Preserve page, bounding box, row, column, original token, normalized decimal, sign, unit, and confidence in **session memory** for review. Do not persist source snippets or page images.
- Derive the expected previous period from authoritative engagement dates before extraction. Detect every period header, then geometrically lock one column. Values outside that column are ineligible, even if a model returns them.
- Require traceability: every proposed number must point to one visible source region during the session. A number without a region is an extraction failure, not a low-confidence proposal.
- Re-run arithmetic on normalized `Decimal` values. Balance Sheet, P&L chains, note totals, units, signs, and cash-flow cross-checks are independent of OCR confidence.
- Fail closed on partial calls, timeouts, missing pages, duplicate matching periods, ambiguous headers, schema/model changes, or purge failure. MarkItDown OCR's warning-and-continue behavior is specifically unsuitable here.
- Pin parser/model versions and repeat the golden-corpus benchmark before upgrades. Do not silently follow a provider's `latest` alias in production.

For the least implementation effort, Mistral OCR 4 ZDR supplies blocks, bounding boxes, confidence, and tables through one endpoint. For the strongest raw-file privacy, PaddleOCR-VL on an ephemeral local worker avoids a document-processing subprocess outside Lexical's control. Both still need the same deterministic financial gates and UI review.

## Required benchmark before implementation

### Corpus

Build a private, consented corpus of at least **100 complete prior-year statement documents** (target 2,000+ pages), with a hidden holdout and no document family split across train/tuning and holdout sets. Stratify it across:

- ICAI-format and non-ICAI layouts;
- born-digital, clean scans, photocopies, skewed/warped/low-DPI scans, mixed PDFs, stamps and handwriting;
- English plus the Indian-language content users actually submit;
- rupees, thousands, lakhs and crores; parentheses/minus signs; zero/dash cells; note references;
- one, two and three period columns, especially `2024-25` beside `2023-24`;
- short/irregular periods, first-year statements, restated comparatives, and entity name changes;
- Balance Sheet, P&L, Cash Flow, notes, schedules, auditor report pages, and irrelevant annexures; and
- malformed, oversized, encrypted, hostile, truncated, and blank PDFs for sandbox tests.

Two qualified accountants should independently label exact reporting dates, entity, presentation unit, each material numeric cell, sign, row label, note linkage, page/region, and reconciliation result. Resolve disagreements before scoring.

### Candidates

Run the same pinned corpus through:

1. native PDF baseline (Docling standard/no forced OCR);
2. OCRmyPDF + Tesseract baseline;
3. Docling standard with its strongest suitable local OCR/table configuration;
4. PaddleOCR-VL 1.6;
5. Mistral OCR 4 stateless ZDR;
6. Google Document AI Layout/Enterprise OCR; and
7. optionally AWS Textract Tables, Azure Layout, and Fire-PDF if commercial/privacy terms permit.

Do not tune prompts or thresholds on the hidden holdout. Store benchmark artifacts only in an approved non-production research environment and purge source copies after the evaluation agreement's defined retention period.

### Metrics and release gates

Measure end-to-end financial behavior, not only character error rate:

| Metric | Minimum release gate |
| --- | --- |
| Wrong-period amount leakage | **0 values** from an older/newer period across the entire holdout; any occurrence is a release blocker |
| Ungrounded/hallucinated numeric proposal | **0 values** without an exact page/region source |
| Material-line coverage | 100% of material source lines either proposed correctly or explicitly flagged for review; no silent omissions |
| Numeric cell exact match | At least 99.9% overall and 100% for high-confidence auto-proposed cells after unit/sign normalization |
| Sign and unit accuracy | 100% for high-confidence proposals; uncertain sign/unit must abstain |
| Row-year association | At least 99.9%; any ambiguous duplicated period header must abstain |
| Period/entity hard-gate recall | 100% of seeded wrong-entity and wrong-period documents blocked |
| Accounting validation | 100% of seeded BS/P&L/note/cash-flow inconsistencies detected; zero false `passes` |
| Confidence calibration | Every low-confidence or incorrect material number is routed to review; measure risk-coverage, not raw average confidence |
| Robustness | 100% bounded termination and raw-data cleanup for malformed, timeout, cancellation, and out-of-memory tests |
| Privacy | 0 source bytes, page images, names, amounts, or OCR text in persistent storage/logs/traces after request completion |
| Operational target | p95 under 60 seconds and vendor/inference cost under USD 1 for a representative 50-page statement |

The 99.9% numeric target does not make unattended import acceptable. All comparative figures remain editable proposals requiring preparer confirmation and reviewer approval. A system that abstains on difficult pages is preferable to one that returns plausible but wrong numbers.

### Benchmark decision rule

- **Pass:** one managed or self-hosted candidate clears every safety gate on the hidden holdout and the accountant review time is materially below manual entry. Proceed to a staff-only, feature-flagged pilot.
- **Conditional:** extraction is accurate but review time, privacy, or operations are weak. Restrict to born-digital PDFs or named layout families and keep scans manual.
- **Fail:** any wrong-period leakage, ungrounded material number, silent page omission, or unreliable cleanup. Keep scanned PDF disabled and record the failed results and model version on the roadmap.

## Recommended roadmap

1. **Now:** keep PDF/OCR disabled in production; continue prior-year XLSX and manual entry.
2. **Research spike:** build only the disposable benchmark harness and gold corpus, not product adapters or UI.
3. **Born-digital pilot:** if it passes, enable native PDF extraction for staff tenants with full source-region review and mandatory confirmation.
4. **Scanned pilot:** compare Mistral OCR 4 ZDR with PaddleOCR-VL. Add the winner behind a separate feature flag; never silently fall back from one engine to another.
5. **Production beta:** release only after privacy, purge, security, financial, and usability gates pass, with per-tenant enablement and monitoring that contains no document content.
6. **Roadmap-only outcome:** if the benchmark fails or a ZDR/self-host deployment is operationally unjustified, state plainly that scanned PDF is unsupported and recommend XLSX/manual input. Revisit when document models materially improve or customer volume pays for the isolated worker and review workflow.

## Bottom line

The newest OCR systems make scanned-PDF support plausible and cheap per page. Mistral OCR 4 is the strongest low-effort managed candidate on paper; PaddleOCR-VL 1.6 is the strongest privacy-first self-hosted candidate; Docling is the best hybrid/native pipeline baseline. Fire-PDF is a credible general parser but does not remove Lexical's privacy and accounting-proof burden. MarkItDown is useful glue, not a dependable financial extraction engine. Tesseract/OCRmyPDF remains a valuable baseline, not a solution for complex tables.

The prudent decision is a **go for a bounded benchmark, no-go for production implementation until it passes**. If it does not pass, skipping scanned-PDF OCR is a sound product decision rather than a missing feature.
