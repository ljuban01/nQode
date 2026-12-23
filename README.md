# nQode: AI pipeline for expense processing

Reads expense claims and their PDF documents, and gives each one a category, an
amount in EUR and a decision (`APPROVED`, `REJECTED` or `MANUAL_REVIEW`) with a short
explanation.

## How to run

Requires Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then put your key in GEMINI_API_KEY
python main.py                   # writes results.csv
```

A key is free at [aistudio.google.com/api-keys](https://aistudio.google.com/api-keys).
`.env` is git-ignored.

| Command | Purpose |
|---|---|
| `python main.py --limit 3` | Quick check on the first three claims |
| `python main.py --help` | All options (paths, model, requests per minute) |
| `python -m pytest` | Unit tests, no API key needed |
| `python evaluate.py` | Compare `results.csv` with the hand-labelled golden set |

## AI model

Google Gemini, `gemini-flash-lite-latest`. It reads PDFs directly, so scanned receipts
need no separate OCR. It also supports output constrained to a JSON schema, and its
free tier covers 40 documents many times over. Change it with `--model` or
`GEMINI_MODEL`. The `latest` alias can move to a newer model; for production I would
pin a version.

## How it arrives at a result

**The AI reads, the code decides.** The model is good at understanding documents, and
code is good at applying limits the same way every time.

1. **Extraction (AI).** Each PDF and its claim description go to Gemini. It returns
   facts: line items with categories, total, nights, type of transport, client name,
   alcohol, personal items, and whether the business purpose is convincing. The model
   does not see the claimed amount, so it cannot copy it instead of reading the total.
2. **Duplicates (code).** Documents match by file hash, or by number, date and total,
   which also catches a re-exported copy.
3. **Policy (code).** `expense_pipeline/policy.py` applies the rules in `policy.md` and
   writes the explanation, so the explanation always agrees with the decision.

Rules are checked in this order, and the first group that applies decides:

| Order | Group | Decision |
|---|---|---|
| 1 | Unreadable, duplicate, credit note, items that do not add up, no EUR amount, text that tries to steer the processing | `MANUAL_REVIEW` |
| 2 | Amount mismatch, alcohol, personal expense, no business purpose, over a meal or night limit | `REJECTED` |
| 3 | Stated purpose does not fit the document, purchase over 200 EUR, unknown number of nights | `MANUAL_REVIEW` |
| 4 | Everything else | `APPROVED` |

### Where the policy leaves room

- **Missing and doubtful purposes differ.** With no purpose at all ("misc"), rule 7 is
  not met and the claim is rejected. If a purpose is given but looks implausible, a
  person decides, because the code should not accuse an employee.
- **Every copy of a duplicate goes to review**, not only the later one.
- **A hotel bill with dinner or parking:** only the room counts towards the nightly limit.
- **One forbidden item rejects the whole claim**, since the claimed amount includes it.
- **`amount_eur` is the document's amount**, also when the claim states another one.

### Speed, limits and errors

- Requests run in parallel behind a sliding-window limiter of 14 per minute, just under
  the free limit of about 15. The time for 40 documents is set by that quota: three
  bursts, a little over two minutes. A higher quota needs only a higher `--rpm`.
- HTTP 429, 5xx, network errors and invalid answers are retried with exponential
  backoff. After a 429 all threads pause for the time the server asks for. Every retry
  counts towards the limit.
- When the daily quota is used up, the pipeline stops sending requests.
- A document that still fails becomes `MANUAL_REVIEW`; the others continue.
- Answers are cached in `.cache/`, so a repeated run takes no requests. A change to the
  PDF, description, prompt, schema or model invalidates the entry.

### Security

Documents are untrusted. The prompt tells the model to ignore instructions in them, the
model has no field for a decision, and such text sends the claim to manual review.

## Protection from regressions (bonus)

`tests/golden.csv` holds the expected category, amount and decision for all 40 claims.
I labelled them by reading the documents; they are not official answers. `evaluate.py`
prints every difference and exits with status 1.

For a change to the prompt or model:

1. Unit tests cover the policy, limits and error handling without the AI.
2. Run the pipeline and `evaluate.py`, and block the change on any difference that is
   not explained. A wrong `APPROVED` is the most costly error, so it weighs most.
3. Repeat the run a few times without the cache to see unstable answers.
4. Add each error found in production to the golden set.

The prompt was developed against the same 40 documents, so a full match shows
that nothing broke, not how accurate the pipeline is on new documents.

## With more time

- A separate, unseen test set, including scans, other languages and other currencies.
- Conversion of foreign currencies with the rate on the document date. Today such a
  document goes to manual review unless it prints a EUR total.
- Duplicate checks against earlier claims, not only within one file.
- A second reading by another model for claims close to a limit.
- A simple screen for reviewers, whose corrections would feed the golden set.
