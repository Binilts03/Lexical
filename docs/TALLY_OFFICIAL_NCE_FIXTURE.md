# Official-Shape Tally XML Fixture

This project now includes a full ordinary Tally XML package fixture for an ICAI NCE financial statement export regression:

- `backend/tests/fixtures/e2e/tally-official-nce-full-ledger-master.xml`
- `backend/tests/fixtures/e2e/tally-official-nce-full-bills-receivable.xml`
- `backend/tests/fixtures/e2e/tally-official-nce-full-bills-payable.xml`
- `backend/tests/fixtures/e2e/tally-official-nce-full-stock-summary.xml`
- `backend/tests/fixtures/e2e/tally-official-nce-full-user-data.json`

The XML files use the official TallyPrime integration envelope shape:

```xml
<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <STATUS>1</STATUS>
  </HEADER>
  <BODY>
    <DATA>
      <COLLECTION>...</COLLECTION>
    </DATA>
  </BODY>
</ENVELOPE>
```

The fixture is intentionally ordinary Tally XML, not enriched Tally NCE XML. It covers ledger source evidence for Notes 3 to 26, bill-wise receivable/payable evidence for Notes 9 and 16, and stock-summary evidence for Notes 15 and 22. The companion JSON supplies management/reviewer data that cannot be reliably inferred from Tally trial balance rows alone, including accounting policies, borrowing terms, deferred tax schedule, PPE roll-forward, MSME disclosure details, auditor remuneration, classification overrides, note approvals, and signatory/UDIN data.

The regression test `test_official_shape_tally_xml_package_produces_icai_xlsx_workbook` imports this package through the production ingestion path, classifies the trial balance, applies auditable reviewer decisions for ambiguous notes, builds canonical engagement state, verifies zero hard blockers and final export readiness, and generates an ICAI-format XLSX workbook. The generated workbook is compared against the official ICAI template sheet structure from `D:/NCE_FS_Engine/75640asb61187a.xlsx`, falling back to `docs/handoff/75640asb61187a.xlsx` when the drive-local file is not available.

Official Tally references used for the fixture shape:

- Tally XML integration: https://help.tallysolutions.com/xml-integration/
- Integrate with TallyPrime: https://help.tallysolutions.com/integrate-with-tallyprime/
- Tally sample XML: https://help.tallysolutions.com/sample-xml/
- Tally objects and collections: https://help.tallysolutions.com/objects-and-collections/
