# ERP-neutral ingestion opportunities

**Research date:** 13 August 2026  
**Decision horizon:** next two to four product increments  
**Scope:** source ingestion for Indian chartered accountants preparing actual financial statements; not bookkeeping, posting, or ERP replacement

## Executive decision

Lexical should become **snapshot-first and provider-neutral**, not accumulate unrelated ERP clients. The recommended sequence is:

1. Define one exact-period source-snapshot and lineage contract shared by files and APIs.
2. Add provider-aware structured workbook/export-pack intake, beginning with BUSY and reusable profiles for Marg and Vyapar.
3. Correct and harden Zoho Books before turning its one-shot OAuth import into a durable connection.
4. Add an optional local Tally bridge only to remove export/upload friction; keep the existing file route.
5. Do not prioritize QuickBooks Online for the India-focused product.

This ordering improves practical coverage without making Lexical an ERP. It also addresses a correctness problem in the current Zoho path: the implementation calls `GET /chartofaccounts` without the documented `showbalance=true` parameter, and even that parameter returns **current** balances, not balances at an arbitrary engagement year end. Zoho's UI can produce a Trial Balance for a custom date range with opening and closing balances, but the reviewed Books API documentation does not expose an equivalent Trial Balance report endpoint. A closed-year engagement must therefore use a date-bounded authoritative export or a fully reconciled transaction reconstruction; it must not silently use today's chart balances. [Zoho chart-of-accounts API](https://www.zoho.com/books/api/v3/chart-of-accounts/) · [Zoho custom-date Trial Balance](https://www.zoho.com/in/books/kb/reports/can-i-view-the-trial-balance-report-with-opening-and-closing-balances.html)

## Method and scoring caveat

Findings use only current first-party product and developer documentation. No market-share estimates are used. In the ranking, **reach** means how broadly Lexical can accept the provider's data through a documented, customer-accessible export or API; it is not a claim about the provider's number of users. Maintenance risk includes undocumented formats, desktop coupling, authentication, rate limits, and historical-balance reconstruction.

Scores are relative, from 1 (weak) to 5 (strong). A high maintenance-risk score means more risk.

## What Lexical has today

The repository already has the right architectural seam:

- provider parsers produce `ImportResult`, which contains normalized ledgers and optional receivables, payables, stock rows, issues, and Zoho asset references;
- the persistence layer replaces current source-derived state, retains accountant-owned mappings when matching ledgers still exist, invalidates dependent approvals, and records `SOURCE_REFRESHED`;
- source-analysis file bytes are ephemeral and confirmed normalized data is authoritative;
- Tally ordinary XML, Tally NCE XML, structured `.xlsx`, and a one-shot Zoho Books OAuth callback flow exist.

Relevant implementation: [`imports/models.py`](../../backend/app/domain/imports/models.py), [`imports/tally_xml.py`](../../backend/app/domain/imports/tally_xml.py), [`imports/zoho.py`](../../backend/app/domain/imports/zoho.py), [`connected_imports.py`](../../backend/app/application/connected_imports.py), and [`import_persistence.py`](../../backend/app/application/import_persistence.py).

The important gaps are:

1. **No common snapshot manifest.** The Zoho row records a normalized digest, parser version, actor and time, but not an explicit provider organisation, requested/as-of period, endpoint/filter manifest, page counts, provider record identifiers, or per-dataset completeness.
2. **Trial balance and enrichments are coupled.** A refresh replaces ledgers, bills, stock and asset references together even though a provider may be authoritative for only some of them.
3. **Zoho is current-state oriented.** It does not request `showbalance=true`; chart balance is current, while invoices and bills also expose their current outstanding `balance`. Filtering documents by issue date cannot reconstruct the amount outstanding at an earlier year end after later payments or credits. The connector also requests `ZohoBooks.fixedassets.READ`, while the current official v3 fixed-asset endpoints document the singular scope `ZohoBooks.fixedasset.READ`.
4. **No durable source connection.** The callback uses an in-memory token store. There is no encrypted refresh-token record, connection health, last successful refresh, scope status, disconnect/revoke workflow, or resumable synchronization job.
5. **Normalized rows lack provider lineage.** Ledger, bill and stock rows do not carry stable provider object IDs or a source-row fingerprint, which makes diffs and renames less reliable than they need to be.

## Provider capability assessment

### TallyPrime

TallyPrime exposes data in two useful ways. Users can export masters, transactions and reports to XML, JSON and Excel, and a running desktop instance can accept XML-over-HTTP requests, normally on local port 9000. The HTTP route requires TallyPrime to be running with a company loaded. The public integration guide documents HTTP/XML transport, not a SaaS-style OAuth API or published rate limits. [Tally data export](https://help.tallysolutions.com/export-data-in-tally/) · [Tally XML integration](https://help.tallysolutions.com/xml-integration/) · [integration prerequisites](https://help.tallysolutions.com/pre-requisites-for-integrations/)

For TallyPrime Release 6.0 and later, the official NCE export can include current/prior Trial Balance, item-wise stock, and bill-wise trade receivables and payables in its XML. The documented sign convention matches Lexical's normalized convention: positive credit, negative debit. [Tally NCE financial-data export](https://help.tallysolutions.com/financial-statements-for-nce/)

| Capability | Documented route | Assessment for Lexical |
| --- | --- | --- |
| Trial balance / chart | Report or collection export; local XML request | High completeness; existing parser already handles ordinary and NCE shapes |
| Bills / contacts | Bill-wise receivable/payable exports; ledger masters | Good enrichment when the company uses bill-wise accounting |
| Inventory | Item-wise Stock Summary in NCE/export reports | Good year-end stock reference, subject to the client's inventory configuration |
| Fixed assets | Ledger/report data, no reviewed standard fixed-asset-register contract | Treat as ledger evidence; keep the Note 11 schedule controlled in Lexical |
| Authentication | Local Tally configuration; Tally.NET report access is a separate user service | Do not expose port 9000 to the internet; use a user-initiated local companion if built |
| Incremental refresh | Technically queryable through local collections, but no portable change-feed contract reviewed | Prefer a complete, exact-period snapshot and diff |
| Failure recovery | Desktop must be open and company loaded | Detect reachability/company/period first; retry locally; never partially commit |

**Recommendation:** keep file upload as the reliable baseline. A future signed local companion can request the same tested XML package from `localhost`, stream it to the existing analysis endpoint, and then discard it. This is a convenience feature, not a new source model.

### Zoho Books

Zoho Books has the strongest documented cloud API in scope. It uses OAuth 2.0 with read scopes, one-hour access tokens and refresh tokens that remain valid until revoked. It supports an India data centre and requires the organisation ID on requests. The user can revoke access. [Zoho OAuth](https://www.zoho.com/books/api/v3/oauth/) · [organisation and data-centre model](https://www.zoho.com/books/api/v3/introduction/)

The API documents chart of accounts, contacts, invoices, bills, items, opening balances and fixed assets. Chart accounts can include current balances with `showbalance=true` and can be filtered by `last_modified_time`; invoice/bill list rows include dates, due dates, current balances and last-modified timestamps; fixed assets have list, detail, history and forecast endpoints. [chart of accounts](https://www.zoho.com/books/api/v3/chart-of-accounts/) · [bills](https://www.zoho.com/books/api/v3/bills/) · [items](https://www.zoho.com/books/api/v3/items/) · [fixed assets](https://www.zoho.com/books/api/v3/fixed-assets/)

Limits are material for full refresh: 100 requests per minute per organisation, daily limits from 1,000 to 10,000 depending on plan, and concurrent limits of five on Free or a soft limit of ten on paid plans. List APIs are paginated at 200 items per page by default. HTTP 429 is the documented rate-limit response. [Zoho API limits](https://www.zoho.com/books/api/v3/introduction/) · [pagination](https://www.zoho.com/books/api/v3/pagination/)

| Capability | Documented route | Assessment for Lexical |
| --- | --- | --- |
| Trial balance / chart | Chart API returns current balances; UI report supports custom dates | Current/open-period snapshot is feasible; a closed-year authoritative TB still needs export or reconstructed/reconciled postings |
| Bills / contacts | Invoice, bill and contact APIs | Rich current outstanding evidence; historical year-end outstanding needs as-of reconstruction, not today's balance |
| Inventory | Items APIs include inventory fields | Valuable enrichment; current Lexical connector does not fetch items |
| Fixed assets | Fixed-asset list/detail/history/forecast | Potentially richer than today's limited net-block reference, but map only evidence that reconciles to the TB and Lexical's Note 11 schedule |
| Authentication | OAuth 2.0, scoped access, refresh and revoke | Suitable for a durable server-side connection with encrypted tokens |
| Incremental refresh | Several list endpoints document `last_modified_time` | Useful optimization, but use periodic/full reconciliation because a modification cursor alone is not proof that deletions and all dependent changes were captured |
| Connection health | Token refresh plus organisation lookup | Store scope/DC/org status, last probe, last successful snapshot, and actionable failure reason |
| Failure recovery | 401 refresh; 429 and plan/concurrency limits | Resumable endpoint/page jobs, bounded exponential backoff with jitter, and atomic snapshot activation |

**Recommendation:** first correct `showbalance`, provider filters and exact-date behavior. For a closed financial year, offer “Import Zoho Trial Balance export” as the authoritative balance route while the connected API supplies contacts, open-item evidence, inventory and asset references. Only after that should Lexical store encrypted refresh tokens and offer “Refresh from Zoho”. Do not label the connection “live” or “synced continuously”; financial-statement preparation needs a reviewed immutable snapshot.

### BUSY

BUSY documents user-operated XML export for account/item/cost-centre masters, opening or closing balances, and selected voucher transactions for a specified period. Standard and Enterprise editions expose this route; the Basic model does not. It also exports receivable/payable reports to Excel, Google Sheets, PDF, HTML or CSV. [BUSY XML export](https://busy.in/faqs/i-want-to-export-my-data-from-busy-what-is-the-process-to-do-this-answerid-41856/) · [outstanding report export](https://busy.in/faqs/accounting-reports/outstanding-analysis/8/)

BUSY's own support documentation says there is no default direct API/Zapier integration for general use and directs customers to paid channel-partner customization. Its BDEP/cloud incremental upload is documented for BUSY's mobile/cloud workflow, not as a public third-party accounting API. [BUSY integration FAQ](https://busy.in/faqs/third-party-services/integration/10/) · [BUSY cloud incremental upload](https://busy.in/faqs/mobile-app/increamental-data-upload/1/)

| Capability | Documented route | Assessment for Lexical |
| --- | --- | --- |
| Trial balance / chart | XML master export with balances; report export | High potential with a versioned BUSY export-pack adapter |
| Bills / contacts | Voucher XML and outstanding report export | Good, but requires a multi-file pack and reconciliation to control totals |
| Inventory | Item masters and balances in XML | Useful; verify quantities, values, unit and period in fixtures before promising Note 15 population |
| Fixed assets | No standard fixed-asset schedule contract established in reviewed docs | Keep manual/structured schedule entry unless a stable export is proven |
| Authentication / limits | Local user export; no public general API contract | No tokens or rate limits; maintenance moves to format/version handling |
| Incremental refresh | BDEP incremental sync exists inside BUSY's own ecosystem | Do not depend on it; re-export a complete exact-period pack |
| Failure recovery | File-based | Header/period detection, per-file role matching, preview, reconciliation, and atomic activation |

**Recommendation:** BUSY is the next dedicated provider adapter, but as a documented export pack rather than an invented connector. Accept account/item XML plus optional voucher/outstanding files, detect their roles, show missing enrichments, and use the Trial Balance control totals as authority.

### Marg ERP / Marg Books

Marg's first-party help shows that Trial Balance can be exported to Excel. Marg Books can display expanded ledger-wise balances with opening, monthly debit/credit activity and closing details, and exports reports to Excel, PDF, Word or CSV. Marg also documents Excel-based item/ledger and transaction export/import through its ERP Bridger. [Marg ERP Trial Balance export](https://care.margcompusoft.com/margerp/trail-balance/152969/1/How-to-view-Trial-balance) · [Marg Books Trial Balance](https://care.margcompusoft.com/marg-books/accounts-report/170920/9/crc32) · [Marg data export/import](https://care.margcompusoft.com/margerp/data-import-export/169862/1/common)

The reviewed first-party documentation did not establish a public, stable accounting API with OAuth, limits and resource schemas suitable for a production connector. Therefore the near-term route should be a named workbook profile, not direct database access or reverse-engineered integration.

**Recommendation:** add Marg Trial Balance recognition to the generic workbook mapper after collecting representative exports from supported versions. Bills, inventory and fixed assets remain optional separate schedules until their schemas and reconciliation controls are fixture-proven.

### Vyapar

Vyapar's first-party material documents export of business reports to Excel/PDF and, in its CA-oriented documentation, Excel/PDF/CSV. It documents item/party import/export, inventory, receivable/payable reporting and backup/sync workflows, but the reviewed documentation did not establish a public accounting API contract. [Vyapar report export and offline model](https://vyaparapp.in/free/small-business-accounting-software/excel) · [Vyapar CA export features](https://vyaparapp.in/free/small-business-accounting-software/ca) · [Vyapar feature/backup overview](https://vyaparapp.in/blog/vyapar-app-features/)

**Recommendation:** support Vyapar through generic structured Trial Balance/report import with a saved mapping profile. Do not ingest opaque application backups, depend on Google Drive backups, or claim continuous sync without a vendor-supported API and data-processing contract.

### QuickBooks Online

The global QuickBooks Online API is technically rich: it has Accounts, Customers, Vendors, Bills, Invoices, Items and reports including Trial Balance and Inventory Valuation. [QuickBooks API resource model](https://developer.intuit.com/app/developer/qbo/docs/learn/explore-the-quickbooks-online-api) · [QuickBooks Reports API](https://developer.intuit.com/app/developer/qbo/docs/workflows/run-reports)

However, Intuit's India site states that India sign-ups ended in July 2022, subscriber access ended on 30 April 2023, and QuickBooks products became inaccessible in India from 1 July 2023. [Intuit's India discontinuation notice](https://quickbooks.intuit.com/in/)

**Recommendation:** do not build a QuickBooks connector for the India-first roadmap. The generic workbook intake can cover lawful exports held by former customers. Reconsider only when a paying customer cohort uses a supported non-India QuickBooks organisation and the data-residency/support implications are accepted.

## Capability matrix

Legend: **H** = strong documented route, **M** = available with material caveat, **L** = not established or only weak evidence.

| Source | Exact-date TB | COA/group evidence | Bills/contacts | Inventory | Fixed assets | Durable auth | Safe refresh strategy |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Tally export/NCE XML | H | H | H when bill-wise enabled | H when inventory enabled | L | n/a | Complete user-generated snapshot |
| Zoho Books API | M: current balance; exact-date gap | H | H current-state | H API, not yet used | H API, limited current mapping | H | Full reconciled snapshot first; cursor only as optimization |
| BUSY export pack | H after schema proof | H | M/H with separate reports | M/H with item export | L | n/a | Complete user-generated snapshot |
| Marg workbook | H for TB | M | L/M separate exports | L/M | L | n/a | Complete workbook snapshot |
| Vyapar workbook | M pending fixtures | M | L/M separate reports | M separate reports | L | No public contract established | Complete workbook snapshot |
| QuickBooks Online | H globally | H | H | H | M | H | Deprioritized because India product is discontinued |

## Ranked opportunities

| Rank | Opportunity | Reach | Practitioner value | Feasibility | Maintenance risk | Data completeness | Decision |
| ---: | --- | :---: | :---: | :---: | :---: | :---: | --- |
| 1 | Provider-aware structured workbook/export-pack intake | 5 | 5 | 5 | 2 | 3–4 | Build first; makes BUSY, Marg, Vyapar and long-tail ERPs usable without bespoke APIs |
| 2 | Exact-date snapshot and lineage foundation | 5 | 5 | 4 | 2 | 5 | Build before any connector; it is the shared correctness layer |
| 3 | Zoho correctness fixes plus durable reviewed refresh | 3 | 5 | 3 | 4 | 4–5 | Fix historical/as-of semantics first, then persist encrypted refresh tokens and health |
| 4 | Dedicated BUSY export-pack adapter | 3 | 4 | 4 | 3 | 4 | Build against sanctioned XML/report exports and a growing fixture corpus |
| 5 | Marg and Vyapar named workbook profiles | 3 | 3 | 4 | 2–3 | 3 | Add after real exports prove headers, signs and periods; no reverse engineering |
| 6 | Optional local Tally bridge | 3 | 3 | 3 | 4 | 5 | Convenience after neutral core; never expose local Tally HTTP to the public internet |
| 7 | QuickBooks Online connector | 1 | 2 | 4 | 4 | 5 | Defer for India; generic historical export is sufficient |

## The cross-source normalization work that unlocks all integrations

### 1. Separate source authority from source enrichment

Each accepted snapshot should state capabilities explicitly:

- `TRIAL_BALANCE_AUTHORITY`
- `ACCOUNT_HIERARCHY`
- `RECEIVABLES_AS_OF`
- `PAYABLES_AS_OF`
- `INVENTORY_AS_OF`
- `FIXED_ASSET_EVIDENCE`
- `CONTACT_EVIDENCE`

A bill or inventory refresh must not replace the authoritative Trial Balance. Conversely, a TB-only workbook must not erase a still-current reviewed supporting schedule without an explicit replacement decision.

### 2. Persist a provider-neutral snapshot manifest

Persist normalized evidence, not raw source payloads:

```text
source_snapshot
  tenant_id, engagement_id
  provider, adapter_version
  internal_connection_id (nullable)
  provider_organisation_ref (internal only)
  requested_period_start/end
  accounting_as_of
  captured_at, captured_by
  capability_set
  endpoint_or_file_role_manifest
  provider_query/filter manifest
  page/record counts by dataset
  normalized_sha256
  debit_total, credit_total, reconciliation differences
  completeness flags and issues
  status: STAGING | REVIEWED | ACTIVE | FAILED | SUPERSEDED
```

Provider organisation and connection identifiers remain backend state; they must not become accountant workflow inputs.

Each normalized ledger/bill/stock/asset row should optionally carry provider object type, stable provider object ID, source last-modified time and normalized row fingerprint. That permits reliable additions, deletions, renames and diffs without retaining full raw JSON or files.

### 3. Make exact-period semantics non-negotiable

Every adapter must declare whether an amount is:

- at the engagement year end;
- current at capture time;
- opening at a documented migration date; or
- reconstructed from postings through the year end.

Current-at-capture amounts cannot silently populate a closed-year engagement. The review screen should show one compact sentence such as “Books captured 13 Aug 2026; Trial Balance authoritative as at 31 Mar 2026” and block when that claim cannot be proven.

### 4. Stage, diff, review, then activate atomically

All sources should use the same flow:

1. inspect and normalize into staging;
2. reconcile debits/credits and enrichment totals;
3. compare with the active snapshot by stable ID/fingerprint/name;
4. show material additions, removals, balance changes and lost schedules;
5. obtain preparer confirmation;
6. activate all accepted datasets in one transaction;
7. invalidate only approvals whose underlying capability changed.

An identical normalized digest is an idempotent no-op. A failed page, file or endpoint never changes active financial data.

### 5. Treat incremental import as transport optimization

Zoho `last_modified_time` can reduce calls, but a cursor is not the accounting control. Run a periodic or user-triggered full reconciliation of provider IDs, counts and control totals. For desktop/file systems, complete snapshots are simpler and safer than pretending to have change feeds.

### 6. Add connection health without adding noise

For durable Zoho connections, store encrypted refresh tokens server-side and show only:

- Connected / Action required / Disconnected;
- organisation name;
- last successful reviewed snapshot;
- one actionable error, such as revoked access, missing scope or rate-limit retry time.

Disconnect must revoke the Zoho token where possible, delete local credentials, and leave already reviewed immutable snapshots and their audit history intact.

### 7. Make failure recovery a job concern

Connected imports should run in the existing ingestion-job boundary with:

- per-endpoint and page checkpoints;
- bounded retries for 429/5xx with jitter and `Retry-After` when supplied;
- token refresh once for 401;
- fail-closed handling for missing scope, changed organisation or currency/period mismatch;
- a fresh full snapshot after a cursor becomes suspect;
- no partial activation.

## Minimal practitioner UX

The source page should ask only **“Where are the final books?”** and then reveal one provider-specific action:

- **Connected source:** Connect or Refresh.
- **Desktop source:** Upload the exported pack, with a one-screen provider recipe.
- **Spreadsheet:** Upload and confirm detected columns/sign convention.

Backend detection should assign file roles, periods, signs and known headers. The user should see only missing or ambiguous facts. A source summary should answer four questions: provider, exact as-of date, what was included, and what needs attention. Technical endpoint, page and identifier details belong in an expandable audit view.

## Delivery plan and acceptance gates

### Increment 0 — correct today's Zoho claim

- request documented chart balances explicitly with `showbalance=true`;
- prove the response contains non-null balances or hard-block;
- replace the connector's plural `ZohoBooks.fixedassets.READ` request with the documented singular `ZohoBooks.fixedasset.READ` scope and verify authorization against a real sandbox/organisation;
- stop using current chart/outstanding balances as a closed-year authority;
- verify invoice/bill filters against official constants and include all items outstanding at the as-of date, including documents issued before the engagement start;
- add contract tests from current official response shapes, not only hand-written happy-path fixtures;
- retain “one-shot import” wording until durable storage exists.

**Gate:** a closed-year Zoho import cannot be accepted unless the exact year-end TB and open-item balances are proven and reconciled.

### Increment 1 — neutral snapshot foundation and export mapper

- add capability declarations, snapshot manifest, provider row lineage and preview diff;
- decouple Trial Balance activation from supporting schedules;
- build a reusable `.xlsx`/CSV mapping profile with header/sign/period detection;
- let firms save a profile per source system/version without saving source data.

**Gate:** the same normalized fixture imported from two different workbook layouts produces the same digest and statements; re-import shows an explainable diff and cannot partially activate.

### Increment 2 — BUSY, Marg and Vyapar

- build BUSY XML/export-pack fixtures for at least two supported versions and both account/item plus outstanding variants;
- add Marg and Vyapar named workbook profiles only after representative real exports pass exact-period and sign tests;
- keep fixed assets/manual disclosures explicit where provider evidence is incomplete.

**Gate:** every rupee in the accepted TB reconciles; optional pack files either reconcile to control accounts or remain review-only.

### Increment 3 — durable Zoho

- encrypted refresh-token connection with organisation/DC/scope binding;
- connect, probe, refresh, retry, disconnect and revoke workflows;
- fetch items and richer asset evidence;
- stage full snapshots; use last-modified cursors only after full-snapshot parity tests;
- meter API calls by organisation and plan-aware budget.

**Gate:** expired access, revoked refresh, 429, deleted/renamed account, pagination interruption and resumed job all leave the previous snapshot untouched and produce one actionable user message.

### Increment 4 — optional Tally local bridge

- signed desktop companion restricted to loopback Tally access;
- company and period confirmation before transfer;
- produce the same tested XML package accepted by file ingestion;
- no inbound internet port, no Tally credential collection, and no raw retention.

**Gate:** bridge output and manual export of the same books normalize identically.

## Explicit non-goals

- no transaction posting back to any ERP;
- no bank feeds, invoicing, stock operations or bookkeeping screens;
- no direct reads from vendor databases;
- no reverse-engineered mobile backups or undocumented APIs;
- no continuously changing financial-statement state;
- no provider-specific technical IDs exposed as accountant inputs;
- no AI inference of missing accounting amounts.

The product advantage is not the number of logos on the import screen. It is the ability to turn any supported source into an exact-date, reconciled, reviewable and immutable accounting snapshot with minimal user effort.
