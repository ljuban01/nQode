# Proposal: claim submission form

**Status: proposal for the next iteration. Nothing here is implemented.**

## Problem

Claims and documents are static today. Someone has to edit `claims.csv`, copy the PDF
into `documents/` and run `python main.py` by hand. That does not scale beyond a demo
and invites mistakes such as a wrong file name or amount.

## Idea

A small web form where an employee submits a claim:

1. Fills in name, date, amount in EUR and the business purpose.
2. Uploads the receipt or invoice (PDF or photo).
3. Submits, and sees the decision and explanation a few seconds later.

After submission the claim is processed by the existing pipeline and the data is
added to the repository on a dedicated branch, for example `claims/<date>-<id>`, so
every new claim is reviewable as a change before it reaches `main`.

## Proposed solution

| Part | Proposal |
|---|---|
| Form | A minimal web app (e.g. FastAPI with one HTML page) with client-side checks for required fields and file type |
| Storage | The upload is saved under `documents/`, and a row is appended to `claims.csv` |
| Processing | The app calls the existing `run()` from `expense_pipeline/pipeline.py` for the new claim only; the cache and duplicate check work unchanged |
| Version control | A bot commits the new row, the document and the result to a new branch and opens a pull request for a reviewer |
| Feedback | The form shows the decision; `MANUAL_REVIEW` names what the reviewer will check |

## What would need to be implemented

- [ ] Web form and upload endpoint, with size and type limits on files
- [ ] Validation of input (amount format, date, non-empty purpose)
- [ ] Processing of a single claim through the existing pipeline
- [ ] Duplicate check against all earlier claims, not only the current file
- [ ] Git automation: branch per submission, commit, pull request
- [ ] Authentication, so only employees can submit, and each claim has a known author
- [ ] Tests for the form, the processing of one claim and the git step

## Open questions

- Should results be stored in git at all, or in a database with git only for the
  policy and code?
- Who reviews the pull requests for `MANUAL_REVIEW` claims?
- Photos of receipts need a check that the model reads them as well as PDFs.

## Scope

This is a proof of concept for future development, not part of the primary
implementation. Because of the time available, the focus was on the core
requirements. This pull request stays a draft and is not merged until the feature is
implemented and verified.
