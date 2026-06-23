# Agent Skills

This directory stores repo-local agent skills used to build and verify the NCE Financial Statement Preparation Engine. These files guide development and output-generation workflows; they are not runtime business logic for the SaaS application.

## Downloaded Skills

Downloaded from `https://github.com/anthropics/skills/tree/main/skills` on 2026-05-30.

| Skill | Source | Intended Use | License Notes |
| --- | --- | --- | --- |
| `frontend-design` | `skills/frontend-design` | Design high-quality React/Tailwind UI and avoid generic layouts. | See skill `LICENSE.txt`. |
| `webapp-testing` | `skills/webapp-testing` | Verify local frontend behavior, screenshots, selectors, and console logs. | See skill `LICENSE.txt`. |
| `docx` | `skills/docx` | Guide Word/document co-authoring and professional document output workflows. | See skill `LICENSE.txt`. |
| `pdf` | `skills/pdf` | Guide PDF inspection, validation, and generated PDF output review. | See skill `LICENSE.txt`. |
| `xlsx` | `skills/xlsx` | Guide Excel workbook generation, formulas, recalculation, and workbook validation. | See skill `LICENSE.txt`. |

## Project Skill

`nce-fs-output-generation` adds NCE-specific ICAI financial statement output rules on top of the downloaded document skills.

Use it whenever working on generated Excel workbooks, PDF financial statements, document co-authoring/report workflows, or export validation for this product.
