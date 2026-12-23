# nQode: AI pipeline for expense processing

## Project overview

Checking employee expense claims by hand is slow and inconsistent. This command-line
tool reads each claim and its PDF document (invoice or receipt), and gives it a
category, an amount in EUR and a decision, `APPROVED`, `REJECTED` or
`MANUAL_REVIEW`, with a short explanation for the person who reviews it. The rules
come from the company expense policy in `policy.md`.

## Key features

- **Reads any PDF document**, scanned or digital, in any language, with no separate OCR.
- **The AI reads, the code decides.** The model only extracts facts; the policy limits
  are applied in plain, tested Python, so the same facts always give the same decision.
- **Explains every decision** in one or two sentences that always agree with it.
- **Finds duplicates**, also when the same document was exported again.
- **Resistant to prompt injection:** text in a document that tries to steer the
  processing sends the claim to manual review.
- **Robust API use:** rate limiting, retries with backoff, and a cache, so a repeated
  run costs no requests.
- **Regression check** against a hand-labelled golden set of all 40 claims.

## Tech stack

| Area | Tool |
|---|---|
| Language | Python 3.11+ |
| AI model | Google Gemini `gemini-3.5-flash-lite`, through the `google-genai` SDK |
| Structured output | Pydantic models used as the model's JSON schema |
| Configuration | `python-dotenv` (`.env` file) |
| Tests | `pytest` |

## Prerequisites

- Python 3.11 or newer (tested on 3.14)
- A Google Gemini API key, free at
  [aistudio.google.com/api-keys](https://aistudio.google.com/api-keys)

## Installation & setup

```bash
git clone https://github.com/ljuban01/nQode.git
cd nQode
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then put your key in GEMINI_API_KEY in .env
```

Put the key in `.env`, not in `.env.example`: `.env` is git-ignored, while
`.env.example` is committed and would publish the key.

## How to run

```bash
python main.py                   # processes all claims, writes results.csv
python evaluate.py               # compares results.csv with the golden set
python -m pytest                 # unit tests, no API key or network needed
```

A full run of 40 claims takes three to four minutes on the free tier (186 to 246 s in
our runs). A repeated run is answered from the cache in `.cache/` and takes seconds.
The program ends with a summary such as
`40 claims in 188 s -> results.csv: REJECTED 8, MANUAL_REVIEW 10, APPROVED 22`.

| Option | Environment variable | Default | Meaning |
|---|---|---|---|
| `--claims` | | `claims.csv` | Input claims |
| `--documents` | | `documents/` | Folder with the PDF documents |
| `--policy` | | `policy.md` | Expense policy, given to the model as context |
| `--output` | | `results.csv` | Output file |
| `--cache` | | `.cache/` | Cache of model answers |
| `--limit N` | | all | Process only the first N claims, e.g. for a quick check |
| `--model` | `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model |
| `--rpm` | `GEMINI_RPM` | `14` | Maximum requests per minute |
| | `GEMINI_API_KEY` | | Required API key |

Environment variables can be set in `.env`; a command-line option overrides them.
`python evaluate.py other.csv` checks another results file and exits with status 1 on
any difference.

## Project structure

```
main.py                      command-line entry point
evaluate.py                  regression check against tests/golden.csv
policy.md                    the expense policy in plain language
claims.csv, documents/       input claims and their PDFs
results.csv                  output of the latest full run
expense_pipeline/
  extraction.py              Gemini prompt, retries, cache (the AI part)
  policy.py                  the policy as code (all decisions)
  pipeline.py                loading claims, duplicate check, writing results
  models.py                  data types and the extraction schema
  rate_limit.py              sliding-window request limiter
tests/                       unit tests and golden.csv
```

## Data / input sources

The data is static and loaded from files in the repository:

- **`claims.csv`**: one row per claim with
  `id, employee, submitted_date, amount_eur, description, document`, where `document`
  is a file name in `documents/`.
- **`documents/`**: the 40 PDF invoices and receipts.
- **`policy.md`**: the ten policy rules. The code in `policy.py` implements them, and
  the text is also given to the model as context.

The output, **`results.csv`**, has one row per claim:

| Column | Content |
|---|---|
| `id` | Claim id |
| `category` | `meal`, `transport`, `accommodation`, `equipment`, `software`, `services` or `other` |
| `amount_eur` | Amount from the document, in EUR |
| `decision` | `APPROVED`, `REJECTED` or `MANUAL_REVIEW` |
| `reasoning` | Short explanation for the person who reviews the claim |

## How it works

1. **Extraction (AI).** Each PDF and its claim description go to Gemini. It returns
   facts: line items with categories, total, nights, type of transport, client name,
   alcohol, personal items, and whether the business purpose is convincing. The model
   does not see the claimed amount, so it cannot copy it instead of reading the total.
2. **Duplicates (code).** Documents match by file hash, or by number, date and total.
3. **Policy (code).** `expense_pipeline/policy.py` applies the rules and writes the
   explanation, so the explanation always agrees with the decision.

Rules are checked in this order, and the first group that applies decides:

| Order | Group | Decision |
|---|---|---|
| 1 | Unreadable, duplicate, credit note, items that do not add up, no EUR amount, text that tries to steer the processing | `MANUAL_REVIEW` |
| 2 | Amount mismatch, alcohol, personal expense, no business purpose, over a meal or night limit | `REJECTED` |
| 3 | Stated purpose does not fit the document, purchase over 200 EUR, unknown number of nights | `MANUAL_REVIEW` |
| 4 | Everything else | `APPROVED` |

**Where the policy leaves room:**

- **Missing and doubtful purposes differ.** With no purpose at all ("misc"), rule 7 is
  not met and the claim is rejected. If a purpose is given but looks implausible, a
  person decides, because the code should not accuse an employee.
- **Every copy of a duplicate goes to review**, not only the later one.
- **A hotel bill with dinner or parking:** only the room counts towards the nightly limit.
- **One forbidden item rejects the whole claim**, since the claimed amount includes it.
- **`amount_eur` is the document's amount**, also when the claim states another one.

**Model choice.** Gemini reads PDFs directly, supports output constrained to a JSON
schema, and its free tier covers 40 documents many times over. The code uses the model
name `gemini-3.5-flash-lite`, which the API reports as version
`3.5-flash-lite-07-2026`, rather than an alias such as `gemini-flash-lite-latest`
that can move to a newer model without notice. The alias
returned 404 for our key during development, so every claim failed. A change of model
should go through `evaluate.py` like any prompt change.

**Speed, limits and errors.**

- Requests run in parallel behind a sliding-window limiter of 14 per minute, just under
  the free limit of about 15. The quota sets the run time: three bursts a minute apart.
  A higher quota needs only a higher `--rpm`.
- HTTP 429, 5xx, network errors and invalid answers are retried with exponential
  backoff. After a 429 all threads pause for the time the server asks for. When the
  daily quota is used up, the pipeline stops sending requests.
- A document that still fails becomes `MANUAL_REVIEW`; the others continue.
- A change to the PDF, description, prompt, schema or model invalidates its cache entry.

**Security.** Documents are untrusted. The prompt tells the model to ignore
instructions in them, the model has no field for a decision, and such text sends the
claim to manual review.

## Testing and regressions

`tests/golden.csv` holds the expected category, amount and decision for all 40 claims.
I labelled them by reading the documents; they are not official answers. `evaluate.py`
prints every difference and exits with status 1.

For a change to the prompt or model:

1. Unit tests cover the policy, limits and error handling without the AI.
2. Run the pipeline and `evaluate.py`, and block the change on any difference that is
   not explained. A wrong `APPROVED` is the most costly error, so it weighs most.
3. Repeat the run a few times without the cache to see unstable answers.
4. Add each error found in production to the golden set.

Current state: 41 unit tests pass, and three runs without the cache each matched the
golden set 40/40 with identical decisions. The prompt was developed against the same
40 documents, so this shows that nothing broke, not how accurate the pipeline is on new
documents.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `GEMINI_API_KEY is not set` | `.env` is missing or the key is not in it. Run `cp .env.example .env` and fill it in. |
| `AI service error 404` for every claim | The model is not available for this key. List the available models (below) and set `--model` or `GEMINI_MODEL`. |
| `AI service error 400` or `403` | The key is invalid or lacks access to the model. |
| `HTTP 503, retrying` warnings | The service is briefly overloaded. Retries handle it; no action needed. |
| Results did not change after a code change | Only changes to the prompt, schema, model or input invalidate the cache. Changes to `policy.py` need no new requests. Delete `.cache/` to force fresh answers. |

To list the models your key can use:

```bash
python -c "from dotenv import load_dotenv; load_dotenv(); from google import genai; client = genai.Client(); [print(m.name) for m in client.models.list()]"
```

## Limitations & future improvements

**Known limitations**

- The data is static: claims and documents are read from `claims.csv` and
  `documents/` in the repository.
- Foreign currencies are not converted. Such a document goes to manual review unless
  it prints a EUR total.
- Duplicates are found only within one input file, not against earlier claims.
- The golden set is small and was also used to develop the prompt, so there is no
  unseen test set yet.
- The limits are constants in `expense_pipeline/policy.py`. Editing `policy.md` does
  not change decisions; a unit test fails until both agree.
- On a hotel bill only the room counts towards the nightly limit. Other items on the
  bill, such as a dinner, are not checked against their own category limits.
- A claim whose document fails to process gets category `other` and the claimed amount
  as placeholders; its reasoning says so.

**Next iteration: a claim submission form (proposal, not implemented)**

Today the input is a static file. A next step would be a simple application or form
where an employee enters the claim details and uploads the receipt. After submission
the claim would be processed automatically and the new data added to the repository
on a dedicated branch.

This is not part of the current implementation. Because of the time available, the
focus was on the core requirements, and this part is left as room for improvement and
as a proof of concept for future development. The idea is described in a separate
draft pull request, which stays unmerged until it is implemented and verified.

**Other improvements**

- A separate, unseen test set, including scans, other languages and other currencies.
- Conversion of foreign currencies with the rate on the document date.
- Duplicate checks against earlier claims.
- A second reading by another model for claims close to a limit.
- A simple screen for reviewers, whose corrections would feed the golden set.
