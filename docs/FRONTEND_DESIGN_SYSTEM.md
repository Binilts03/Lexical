# Lexical Frontend Design System

Status: implementation direction

Date: 2026-08-08

## Design read

Lexical is a regulated, high-frequency financial-statement preparation workbench for chartered
accountants. It is not a generic dashboard and it is not a spreadsheet replacement. The visual
language is a digital working-paper file: ruled schedules, stable period pairs, source evidence,
plain accounting language, explicit gate effects, and a compact review trail.

Design settings:

- Design variance: 4/10
- Motion intensity: 2/10
- Visual density: 8/10
- Theme: light working surface with graphite navigation
- Signature: source to output evidence continuity

The physical scene is a CA team working for several hours in normal office light under deadline
pressure. This requires a light, stable, dense interface. Dark-mode-first styling, cinematic
scrolling, decorative animation, glass effects, gradients, oversized metrics, and repeated card
grids are outside the product direction.

## Direction synthesis

Three independent directions were explored:

1. Ledger Bench: a keyboard-efficient preparation grid with a persistent proof rail.
2. Working Paper Desk: dependency-aware guidance for mixed-experience CA teams.
3. Evidence Dossier: a case index, working paper, and source/review inspector.

The target combines them. The seven engagement stages share one stable shell. Prepare uses the
working-paper index, Validate uses an issue/evidence mode, and Review uses a submitted-proof mode.
They are modes of one engagement, not separate products.

## Product structure

Global navigation:

1. Dashboard: portfolio attention and service state; no decorative metrics.
2. Clients: permanent entity records and engagement entry.
3. Engagements: active financial-statement work.
4. My Tasks: assigned preparation and review actions.
5. Outputs: versioned draft/final deliverables.
6. Settings: firm team, templates, integrations, subscription, and terminology.

Engagement navigation:

| Stage | User activity | Required product outcome |
| --- | --- | --- |
| Setup | Confirm entity, period, basis, assignments, presentation, and applicability facts | Preparation basis is unambiguous |
| Sources | Import current data, establish comparative source, inspect lineage, and roll forward | Source data is complete and traceable |
| Mapping | Review classifications and exceptions | Every ledger is mapped or deliberately escalated |
| Prepare | Complete statements, notes, schedules, policies, and assumptions | Applicable content has enough information |
| Validate | Resolve reconciliations, blockers, warnings, and stale decisions | Canonical checks are complete for the named gate |
| Review | Submit, comment, return, approve notes/sections, and approve the engagement | Reviewer decisions are recorded against a revision |
| Finalise | Complete sign-off, UDIN, MRL, outputs, and version history | Authorised outputs are released |

All stages remain navigable. A hard blocker prevents only the transition or export named by the
backend; it never prevents the user reaching the field needed to correct it.

## Statement basis workflows

`ACTUAL`, `PROVISIONAL`, and `PROJECTED` are preparation bases. `DRAFT` and `FINAL` are independent
review/release modes.

| Basis | Sources | Prepare | Validate and output |
| --- | --- | --- | --- |
| Actual | Finalised reporting-period balances | Actual policies and disclosures | Full finalisation checks; actual title |
| Provisional | Reconciled balances before final year-end closure | Outstanding adjustment register and limitations | Provisional limitation remains in draft and final output |
| Projected | User-supplied projected balances | Assumptions, horizon, method, and limitations | Actual-versus-projection claims are forbidden; projection limitation remains in output |

The frontend presents basis-specific source guidance and saves the applicable actual close evidence,
projected assumptions register, or provisional adjustment register under canonical `basis_details`.
The frontend must not invent those records or store them only in browser state.

## Working-paper model

Every amount should be able to expose this chain:

`source snapshot -> ledger -> classification -> note row -> statement line -> output revision`

The target desktop layout is:

```text
+----------------+----------------------+--------------------------------+-------------------+
| Engagement     | Working-paper index  | Active schedule or statement   | Evidence / checks |
| Setup           | Needs input          | Current period | Comparative   | Source lineage    |
| Sources         | Needs review         | User-controlled fields         | Reconciliation    |
| Mapping         | Ready                | Calculated totals               | Comments/history  |
| Prepare         | Not applicable       | One primary action              | Gate impact       |
+----------------+----------------------+--------------------------------+-------------------+
```

Until the resizable evidence inspector is implemented, the product uses the same model through
compact tables and panels. Do not reintroduce duplicated note editors or giant note-card lists.

## Comparative figures

Use one term in the interface: `Comparative`, followed by the actual prior period. Supporting help
may explain that it is the corresponding amount for the immediately preceding reporting period.

Required source choices:

- Approved prior Lexical engagement
- Prior-period data from the active import package
- Separate prior-period import
- Manual comparative figures
- First financial statements with no preceding reporting period

Current and comparative figures stay adjacent. Current appears first. Numeric columns use Indian
grouping and tabular numerals. First-year status is shown as `No comparative: first financial
statements`, not as an unexplained zero. Manual and rolled-forward values must show source and lock
state once the backend exposes that state.

## Applicability and gates

A note has four independent status dimensions:

| Dimension | Values |
| --- | --- |
| Applicability | Applicable, Not applicable, Decision required |
| Completeness | Not started, Incomplete, Complete |
| Review | Not submitted, In review, Changes requested, Approved |
| Gate effect | None, Warning, Blocks review, Blocks approval, Blocks final output |

Lack of data is not proof that a note is not applicable. A not-applicable assertion needs a reason,
supporting facts, actor, and timestamp. A conflict with imported balances remains visible for
review. Internal codes are available only under technical details.

## Backend capabilities to expose

| Capability | Current state | Required placement |
| --- | --- | --- |
| Full Tally package and Excel/CSV intake | Backend-supported, frontend incomplete | Sources / Import method and package contents |
| Source versions, hashes, and lineage | Backend-supported, mostly hidden | Sources / Evidence register and amount inspector |
| Roll-forward impact preview | Backend-supported, summary too shallow | Sources / Roll-forward review |
| All-ledger mapping, confidence, and rationale | Backend-supported, partial UI | Mapping / Ledger grid |
| Cash-flow schedule and reconciliation | Backend-supported, hidden UI | Prepare / Cash-flow working paper |
| Validation override with audit reason | Backend-supported, hidden UI | Validate / Issue detail |
| Section-level note review | Backend-supported, hidden UI | Prepare and Review / Section controls |
| Lifecycle event history and reopen | Backend-supported, hidden UI | Review and Finalise / History |
| Output hashes, stale state, and versions | Backend-supported, partial UI | Outputs and Finalise / Versions |
| Projected assumptions register | Product requirement, schema incomplete | Prepare / Assumptions after backend model exists |
| Provisional adjustment register | Product requirement, schema incomplete | Prepare / Adjustments after backend model exists |
| Firm team directory and reusable templates | Backend/ownership changes required | Settings / Team and Template library |

## Visual tokens

The implemented token source is `frontend/src/styles.css`.

- Canvas: `#EEF0ED`
- Surface: `#FCFCFA`
- Ink: `#17211C`
- Rule: `#C9D1CC`
- Action accent: `#9F3F26`
- Focus: `#1769AA`
- Source evidence: `#2F638E`
- Success: `#236342`
- Required/warning: `#825A08`
- Hard block: `#A0382D`
- UI type: Aptos, IBM Plex Sans, Segoe UI fallback
- Numeric type: Cascadia Mono, IBM Plex Mono, Consolas fallback
- Radius: 4px controls, 5px panels
- Spacing: 4, 8, 12, 16, 24, 32

Red means a canonical blocker, not ordinary missing information. Color is always paired with text.

## Motion decision

GSAP and scroll-driven cinematic patterns were evaluated and intentionally not added as runtime
dependencies. This is a frequently used accounting application, not a marketing or scroll-world
surface. Keyboard navigation, stage changes, and table selection remain instant. Permitted motion:

- Press response: 100ms
- Color/selection state: 140ms
- Drawer or inspector: up to 200ms ease-out
- No page-load choreography
- No scroll hijacking
- Full reduced-motion support

## Responsive rules

- Desktop prioritises dense tables and adjacent current/comparative columns.
- Below 1180px, global navigation collapses and optional evidence moves to an overlay.
- Mobile first viewport shows engagement, period, active stage, blocker count, and next action.
- Mobile uses one working pane at a time; complex schedules reflow into row editors.
- No horizontal page scrolling at 320, 375, 414, or 768px.
- Data tables may use a labelled local scroll container when a semantic reflow would lose meaning.
- Touch controls are at least 44px.

## Component rules

- Cards are not the default structure. Prefer panes, tables, section rules, and grouped rows.
- Every interactive control needs default, hover, focus, active, disabled, loading, error, and
  success behavior where that state is meaningful.
- Disabled lifecycle actions include a visible reason.
- Loading preserves final geometry with skeleton rows.
- Empty states explain the next valid action.
- Server errors preserve entered data and map structured field paths to controls.
- The frontend never claims a save, approval, or state transition before backend confirmation.
