# Field specification and scoring rules (v1)

**Status:** v1 decisions resolved 2026-12-18 (section 9). As of 2026-12-20,
`scoring.py` implements the rules for parties, effective date and expiration (dates,
normalization, exclusions, one-to-one name matching, corrections). The other v1
fields (agreement date, governing law, clause fields) are not yet in the schema,
prompt, or scorer. Party-name cleaning also drops "dba …" and "and all of its
subsidiaries …", which section 5 does not list yet.

This document fixes what each extracted field means and how a prediction is scored
against CUAD. Prompt rules, the Pydantic schema, and the scorer must all follow it.
If a rule changes, record the change here and rescore earlier runs before comparing
them with new ones.

## 1. Reference data

- **Dataset:** CUAD v1, Hugging Face `theatticusproject/cuad`, revision
  `a3c393f5d103fd0c516374e4fdff676c8176dcb1`.
- **Answer file:** `CUAD_v1/master_clauses.csv` (510 contracts), stored locally at
  `data/raw/cuad-labels/master_clauses.csv`, SHA-256
  `4da237bec677bf5b02212d523857cd57a801adde60e8021de063c8cc06823720`.
- **Definitions:** `CUAD_v1_README.txt` from the same revision, SHA-256
  `57210acaea19734264090aa18ebf7b5c26dcf67796d61cd6eb2b068ebc1e7737`.
- **Score against the `-Answer` columns**, not the clause-text columns. A labeled
  clause with a blank answer means CUAD found relevant text but no derivable value.
- **Corrections:** reviewed departures from CUAD live in
  `data/annotations/cuad-corrections.json`, one entry per contract and field, with the
  original answer, the corrected answer, and the supporting contract text. The scorer
  applies corrections, and reports always state how many were used. The file is
  ignored by Git for now (see section 9).
- **Contracts in scope:** the 30 local PDFs listed in
  `data/raw/cuad-download-manifest.json`. They are not yet assigned to development or
  held-out sets (plan step 3).

## 2. Fields

Counts are the number of the 30 local contracts with a CUAD answer (value fields) or a
"Yes" (clause fields).

| Field | Type | CUAD category | Count |
|---|---|---|---|
| `parties` | list of names | Parties | 30 |
| `agreement_date` | date | Agreement Date | 28 |
| `effective_date` | date | Effective Date | 20 |
| `expiration_date` + `expiration_perpetual` | date or perpetual | Expiration Date | 19 (4 perpetual) |
| `governing_law` | list of jurisdictions | Governing Law | 26 |
| `termination_for_convenience` | clause | Termination for Convenience | 12 |
| `cap_on_liability` | clause | Cap on Liability | 13 |
| `audit_rights` | clause | Audit Rights | 13 |
| `exclusivity` | clause | Exclusivity | 10 |

**CUAD definitions**, quoted from the "Category List" in `CUAD_v1_README.txt`. Repeated
spaces are collapsed; wording and punctuation are otherwise unchanged, including an
unmatched parenthesis in Exclusivity.

- **Parties:** "The two or more parties who signed the contract"
- **Agreement Date:** "The date of the contract"
- **Effective Date:** "The date when the contract is effective"
- **Expiration Date:** "On what date will the contract's initial term expire?"
- **Governing Law:** "Which state/country's law governs the interpretation of the
  contract?"
- **Termination for Convenience:** "Can a party terminate this contract without cause
  (solely by giving a notice and allowing a waiting period to expire)?"
- **Cap on Liability:** "Does the contract include a cap on liability upon the breach of
  a party’s obligation? This includes time limitation for the counterparty to bring
  claims or maximum amount for recovery."
- **Audit Rights:** "Does a party have the right to audit the books, records, or
  physical locations of the counterparty to ensure compliance with the contract?"
- **Exclusivity:** "Is there an exclusive dealing commitment with the counterparty? This
  includes a commitment to procure all “requirements” from one party of certain
  technology, goods, or services or a prohibition on licensing or selling technology,
  goods or services to third parties, or a prohibition on collaborating or working with
  other parties), whether during the contract or after the contract ends (or both)."

Section 3 adds our extraction rules on top of these definitions.

**Why these clause fields:** each has 10–13 positives and 17–20 negatives in the local
set, so both false positives and misses can be observed. Anti-Assignment (23 of 30) is
left out because 7 negatives barely measure false positives. Categories with 0–3
positives locally (for example Most Favored Nation, Source Code Escrow, Third Party
Beneficiary) are left out because recall would rest on one or two contracts.

**Not in v1:** Renewal Term and Notice Period to Terminate Renewal. CUAD encodes them
compactly (for example `2 5 years`, `10 1 years`), and their scoring rules need separate
design.

## 3. Extraction definitions

These follow CUAD's README and observed labels. Departures are stated explicitly.

### parties
The entities or individuals who signed the contract. Exclude signatories acting only as
representatives, and witnesses. Return each party once, without defined-term aliases
such as `("Company")`. Individuals who sign together under one role are separate
parties.

### agreement_date
The date of the contract, usually in the preamble ("made this 7th day of September,
1999") or by the signatures if no preamble date exists. Null if incomplete.

### effective_date
The date the contract takes effect. Following CUAD's README, if the text ties the start
to execution or to the agreement date ("shall begin upon the date of its execution"),
return the agreement date. Return null if the start depends on an event whose date the
text does not state.

### expiration_date and expiration_perpetual
The end of the initial term. Ignore renewals.

- A stated end date: return it.
- A duration from a stated start date: add it, landing on the same day of the month
  (one year from 1999-11-05 is 2000-11-05).
- "Until the end of the current calendar year" or similar: the period's last day.
- Start date depends on an unstated event: date null, perpetual false.
- Runs until terminated, with no fixed end or duration: date null, perpetual true.

**Validation rule:** `expiration_perpetual = true` requires `expiration_date = null`.
A record violating this counts as a validation failure (section 5).

**Departure from CUAD:** where CUAD calculates from a start date the contract leaves
unstated (MPLX: 15 years from an in-service date; CUAD used the agreement date), we
return null and record a correction.

### governing_law
The jurisdiction or jurisdictions whose law governs interpretation. A list, because
CUAD records several in some contracts (for example `Illinois; New York`). Return the
jurisdiction names only, not court venue.

### Clause fields
Each clause field returns two values:

- `present`: true if the contract contains text matching the CUAD definition in
  section 2, otherwise false.
- `quote`: the contract text supporting `present = true`, copied exactly; null when
  `present` is false.

`quote` is saved but not scored in v1. It is collected now so that evidence checks can
be added later without changing the schema and re-extracting every contract.

**Validation rule:** `present = false` requires `quote = null`.

## 4. Normalizing CUAD answers

- **Dates:** CUAD writes `m/d/yy` (the README says `mm/dd/yyyy`, but 416 of 416
  complete agreement dates use two-digit years). Two-digit years `00`–`50` mean
  20xx and `51`–`99` mean 19xx; observed years are 00–45 and 90–99. Four-digit
  years (one expiration date) are read as written.
- **Partial dates** containing `[]` (for example `[]/[]/2004`) are not scorable. The
  field is excluded for that contract and the exclusion is counted.
- **Perpetual:** `perpetual` in any letter case.
- **Lists:** split on `;` and drop empty items (some answers end with `;`).

## 5. Matching rules

### Dates
Exact match after normalization. A date one day off is wrong.

### Expiration
| CUAD | Prediction | Result |
|---|---|---|
| date D | date D, perpetual false | match |
| perpetual | date null, perpetual true | match |
| blank | date null, perpetual false | correct absence |
| anything else | anything else | see section 6 |

### Parties
Normalize each name, then match one-to-one on equality:

1. Cut CUAD's defined-term aliases: drop parenthesized or quoted text, for example
   `Electric City Corp. ("Company")` becomes `Electric City Corp.`.
2. Lowercase, replace `&` with `and`, remove punctuation, collapse whitespace.
3. Remove trailing legal-form words: inc, incorporated, corp, corporation, co,
   company, ltd, limited, llc, lp, llp, plc, na, sa, ag, gmbh.

Pairs that fail but are close (for example CUAD's `Kriomic, Inc` for the contract
filed as `KIROMICBIOPHARMA`) go to a human-review list. They are not credited
automatically.

### Governing law
Normalize each jurisdiction and match one-to-one on equality:

1. Lowercase and remove the prefixes `state of`, `commonwealth of`, `province of`, and
   `the laws of`.
2. For a subnational jurisdiction, drop the trailing country: `Ontario, Canada` and
   `Province of Ontario, Canada` both become `ontario`.
3. Apply a small alias table kept in the scorer (for example `prc` and
   `people's republic of china`). Add an alias only after reviewing a mismatch, and
   note each addition here.

### Clause fields
`present` equals CUAD's Yes/No.

## 6. Outcomes and metrics

Each field and contract produces counts:

| CUAD | Prediction | Counts |
|---|---|---|
| value | same value | TP |
| value | different value | FP + FN |
| value | null or absent | FN |
| no value | a value | FP |
| no value | null or absent | TN |

For list fields, each name or jurisdiction counts separately. For clause fields the
positive class is "Yes".

Per field: precision = TP / (TP + FP), recall = TP / (TP + FN), F1 from both. TN is
reported but not used in these formulas, so fields that are usually absent cannot look
accurate by predicting nothing.

Summaries per field type (dates, lists, clauses) and overall:

- **micro:** pool the counts, then compute the metrics;
- **macro:** average the per-field metrics.

Always report each field's sample size; with about 10–30 examples per field, small
differences between runs are not meaningful.

**Failures stay in the denominators.** An extraction that errors, returns nothing, or
fails validation counts as null for every field of that contract. Report the number
and kind of failures separately.

## 7. Known corrections and exclusions (local 30)

| Contract | Field | CUAD | Ours | Reason |
|---|---|---|---|---|
| LIMEENERGYCO | Agreement Date | 7/7/99 | 1999-09-07 | CUAD's own clause text says "7th day of September, 1999". |
| CybergyHoldings | Effective Date | blank | 2014-05-08 | Begins "upon the date of its execution"; CUAD's README uses this example and gives 5/8/2014. |
| MPLXLP | Expiration Date | 6/11/30 | null | Term runs 15 years from an in-service date the contract does not state. |
| VgrabCommunications | Expiration Date | `09/05/2019; perpetual` | excluded | Two conflicting answers. |
| ADIANUTRITION | dates | `[]/[]/2004` | excluded | Partial dates. |
| VgrabCommunications | Parties | `Mr. Zheng Qing, Mr. Gu Xianwin and Ms. Chen Weijie ("Developer")` as one entry | three parties | Individuals signing together are separate parties (section 3). |

## 8. Worked example: Lime Energy distributor agreement

Reference answers after corrections:

- **parties:** `Electric City Corp. ("Company"); Electric City of Illinois LLC
  ("Distributor", "Electric City of Illinois L.L.C.")`, normalized to
  `electric city`, `electric city of illinois`.
- **agreement_date:** 1999-09-07 (corrected).
- **effective_date:** none. Section 4.1 makes the agreement effective immediately but
  "subject to the commencement date established in Section 1.3", and Section 1.3
  starts the term when the last Sample is delivered, an undated event.
- **expiration_date:** none; the 10-year term starts on that undated event.
- **governing_law:** `Illinois`.
- **clauses:** exclusivity Yes; termination for convenience, cap on liability, audit
  rights No.

The saved verified answer in `data/annotations/lime-energy-distributor-1999.json`
covers only the original four fields:

| Field | Prediction | Result |
|---|---|---|
| parties | `Electric City Corp.`, `Electric City of Illinois LLC` | 2 TP (both normalize to the reference names) |
| effective_date | 1999-09-07 | FP (reference has no effective date) |
| expiration_date | null (perpetual not recorded) | TN |

So under this specification the verified answer's effective date scores as a false
positive: it treats the agreement date as the effective date, but the contract ties
the start to an undated event. **Resolved:** CUAD's blank is accepted. The saved answer
must change `effective_date` to null when the reference answers are rebuilt for the v1
fields.

The new fields have no prediction yet. As an illustration only, a run returning
governing law `State of Illinois`, exclusivity true, and the three other clauses false
would score 1 TP for governing law (normalized to `illinois`), 1 TP for exclusivity,
and 3 TN.

## 9. Decisions

Resolved 2026-12-18:

1. **CUAD definitions** are quoted exactly in section 2. An earlier draft shortened
   four clause definitions, and Exclusivity lost the "requirements" and third-party
   prohibitions that CUAD includes.
2. **Clause fields return `quote`** as well as `present`. It is saved but not scored in
   v1 (section 3).
3. **Lime Energy has no effective date**, following CUAD. The saved reference answer is
   to be updated (section 8).
4. **The corrections file stays in ignored `data/annotations/` for now.** Before
   publishing results, decide whether to track it in Git for reproducibility; it holds
   short contract quotes, so confirm CUAD's licence terms first.
5. **Individuals listed together in one CUAD Parties entry are separate parties**, with
   a correction recorded (section 7).
