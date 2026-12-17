# Shikayat Setu · शिकायत सेतु

**A complaint desk for Indian cities that reads every language.** A citizen writes a complaint in their own language. The desk sends it to the right department, flags it if someone is in danger, and joins it to earlier reports of the same problem, even when those were written in other languages.

Built for the BharatGen Embeddathon 2026. **Param 2 Embedding is the only AI model in the product.** There is no LLM, no chatbot and no generated text.

![A Tamil complaint about a fallen live wire is flagged urgent and matched to earlier Marathi and Bengali reports of the same incident](extra/screenshots/3-citizen-repeat.png)

## The problem

A city helpline gets complaints in many languages. Today a person reads each one, guesses the department, and forwards it. Two things go wrong:

- A complaint in a language the operator cannot read waits, or goes to the wrong desk.
- Forty people report the same broken pipe in five languages, and the department sees forty tickets instead of one problem that affects forty people.

## What it does and for whom

**For citizens:** one text box. Write in any Indian language or English, or type Hindi in English letters. Before you submit, you see which department it will go to, and whether your neighbours have already reported the same thing, so you can add your voice instead of opening another ticket.

**For municipal officers:** one list of issues, not a pile of tickets. Each issue shows how many people reported it and in which scripts. Urgent ones are at the top. The officer confirms or corrects the department, marks an issue resolved, or pulls out a report that was grouped by mistake.

**For the department head:** when a new kind of complaint starts arriving, add one line to that department's problem catalogue. Nothing is retrained.

## How it works

1. **Two model calls per complaint.** The text goes to Param 2 Embedding twice, with two different instructions. One vector captures *what kind of problem* this is. The other captures *which incident* this is.
2. **Department.** Each department has a short list of the problems it handles: 115 plain English lines such as "Sewage is overflowing onto the street" ([data/problem_catalogue.json](data/problem_catalogue.json)). The complaint goes to the department whose line is closest in meaning. If the top two departments are nearly tied, or no line matches well (for example a kind of problem the catalogue does not list yet), the complaint is marked "needs review" for an officer.
3. **Urgency.** The same vector is compared with 13 danger signals such as "A live electric wire is lying where people walk" ([data/urgent_signals.json](data/urgent_signals.json)). A close match flags the complaint urgent.
4. **Repeats.** The incident vector is compared with every open complaint from the same ward. If one is close enough, the new complaint joins that issue and follows its department.

Everything after the two model calls is dot products and thresholds in [src/routing.py](src/routing.py), about 50 lines.

## Every model call

All calls are in one function, `Embedder._call_api` in [src/embedder.py](src/embedder.py). There is no other network call to any model anywhere in the repository.

`POST {BHARATGEN_API_URL}` with `model: "param2-embedding"`, `dimensions: 1024`

| # | What is embedded | `instruction` sent | When | Calls |
|---|---|---|---|---|
| 1 | Each incoming complaint, for routing and urgency | `Retrieve text based on user query.` | When a citizen checks or submits a complaint | 1 per complaint |
| 2 | Each incoming complaint, for spotting repeats | `Retrieve citizen complaints that report the same incident at the same place` | Same moment | 1 per complaint |
| 3 | The 115 problem catalogue lines | none | Once, at first start | 2 batched calls |
| 4 | The 13 urgent signals | none | Once, at first start | 1 batched call |
| 5 | A catalogue line an officer adds | none | When the officer adds it | 1 per line |
| 6 | The 300 history complaints loaded into the demo desk | same as #2 | Once, at first start or on "Reset demo" | 5 batched calls |
| 7 | Evaluation only: the 600 sample complaints with the instructions of #1 and #2, and once with no instruction for a comparison row | as described | `python -m evaluation.run_eval` | about 30 batched calls |

Every vector is cached in `data/embedding_cache.sqlite`, so a text is sent once. The cache for all sample data is committed, which means the demo data and the evaluation run without calling the API. A new complaint typed by a user always needs calls #1 and #2.

What is **not** a model: the script label on each complaint ("Tamil", "Devanagari") comes from Unicode character ranges. The keyword-search baselines in the evaluation are TF-IDF arithmetic and are not part of the product. The interface text in English and Hindi is hand-written. Nothing is translated.

## Results

Measured on 300 unseen sample complaints about 75 incidents, in 14 languages, across 15 departments. Full tables, per-language and per-department numbers, and every output are in [evaluation/RESULTS.md](evaluation/RESULTS.md).

| Task | Shikayat Setu (Param 2 Embedding) | Keyword search |
|---|---|---|
| Right department, first choice | **87.7%** | 12.7% |
| Right department within the top 3 | **98.0%** | 24.7% |
| Right department, when the desk did not ask for review (78% of complaints) | **93.6%** | n/a |
| Repeats attached to the right earlier report (F1) | **97.5%** (precision 96.1%, recall 98.8%) | 0.5% |
| Urgent complaints flagged (F1) | **72.9%** (precision 74.1%, recall 71.7%) | n/a |

- **Languages.** Routing accuracy is between 81% (Telugu) and 95% (Urdu) for every one of the 14 languages, with an English-only catalogue. Keyword search over the same catalogue manages 50% for English and stays at chance level (0% to 14%) for every non-Latin script.
- **Repeats.** Every repeat in the test is written in a different language from the report it repeats. In one run the 300 complaints became 69 issues on the desk. The true number of incidents is 75.
- **What did not work.** Our first design routed a complaint by a vote of the most similar past complaints. It reached only 72%, because two complaints from the same locality look alike to the model even when the problems differ. Matching against short problem lines with no place names fixed that. The task instruction also matters: without the incident instruction, repeat precision drops from 96.1% to 92.7%.
- **Weakest spots.** Electricity (70%) and the Sewerage/Garbage boundary (75% each). Urgency misses about 3 in 10 dangerous complaints, so it is a way to sort the list, not a safety guarantee.

All thresholds were chosen on a separate history split and then applied to the test split once.

### About the data

There is no public multilingual set of Indian civic complaints, so the 600 sample complaints were written for this project, before any evaluation was run. They are 150 invented incidents, each reported 4 times in 4 different languages by "different citizens" with different wording. They are not real citizen records, the ward names are generic, and no native speaker has reviewed them. Assamese, Odia and Punjabi are the least certain. Real complaints will be messier, and we expect lower numbers on them.

No AI model other than Param 2 Embedding runs when the product is used.

## Languages tested

14: Assamese, Bengali, English, Gujarati, Hindi, Hinglish (Hindi typed in Latin letters), Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil, Telugu and Urdu.

Not tested: Bodo, Dogri, Kashmiri, Konkani, Maithili, Manipuri, Nepali, Sanskrit, Santali and Sindhi. The product accepts them, but we have no measurements.

## How to run it

Needs Python 3.10 or newer.

```bash
git clone https://github.com/sankettaware16/shikayat-setu.git && cd shikayat-setu
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env        # then put the API URL and key from the BharatGen email into .env

uvicorn src.app:app --port 8000
```

Open http://localhost:8000.

- **File a complaint:** type one, or click a sample. Click "Check my complaint".
- **Officer desk:** click "Bring in 12 sample complaints" to watch unseen complaints get routed and grouped. "Reset demo" restores the starting state.
- **How it works:** shows the problem catalogue, lets you add a line, and counts the model calls made in this session.

Without a key, the samples still work because their vectors are in the committed cache. Typing a new complaint needs the key.

To reproduce the evaluation (runs from the cache, about 15 seconds):

```bash
python -m evaluation.run_eval
```

To rebuild the data splits from the raw files: `python scripts/build_data.py`.

## Repository layout

```
src/
  embedder.py     the only code that calls a model
  routing.py      department, urgency and repeat decisions (arithmetic on vectors)
  desk.py         stores complaints, groups them into issues, officer actions
  app.py          web API
  static/         the web pages
data/
  problem_catalogue.json     what each department handles (115 lines)
  urgent_signals.json        13 danger signals
  departments.json           the 15 departments, names in English and Hindi
  complaints_history.jsonl   300 sample complaints already on the desk
  complaints_test.jsonl      300 unseen sample complaints
  embedding_cache.sqlite     cached Param 2 Embedding vectors for the above
  raw/                       the sample complaints as authored
evaluation/
  run_eval.py     the evaluation
  RESULTS.md      results tables
  routing_outputs.csv, duplicate_outputs.csv, results.json   every query and what came back
scripts/          data preparation
extra/screenshots/
```

## Limits

- The demo city, its wards and its complaints are invented. Results on real complaints are unknown.
- Repeat detection relies on the citizen picking their ward. Without it, precision falls from 96% to 91%.
- About one in five complaints (22%) is sent for an officer's check. That is by design, but it is still work for the officer.
- The catalogue decides routing quality. With 4 lines per department instead of about 8, accuracy drops to 75%.
- Department names are shown in English and Hindi only. A Tamil speaker can write in Tamil but reads the result in English or Hindi.
- Complaints are stored in a local SQLite file. There is no login and no status tracking for citizens yet.

## What comes next

- Pilot with one municipal ward office on real complaints, and re-measure.
- WhatsApp and IVR-transcript intake, since that is how most people complain.
- Department names and the citizen page in all 22 languages (hand-translated, not generated).
- Use GPS or pincode instead of a ward dropdown for the repeat check.
- A weekly "new themes" view: complaints that match no catalogue line well, grouped, so the department head can see what to add.
- Self-hosted Param 2 Embedding (the weights are open) so complaint text never leaves the municipal data centre.

## Credits

- [Param 2 Embedding](https://bharatgen.com/models/text/param-2-embedding/) by BharatGen, through the event API.
- FastAPI, Uvicorn, NumPy, Requests and python-dotenv.
