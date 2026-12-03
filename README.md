# AI News Search

[![CI](https://github.com/abhiwalia33/Semantic-news-pipeline/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/abhiwalia33/Semantic-news-pipeline/actions/workflows/ci.yml)

An end-to-end AI engineering pipeline: live web scraping in, an LLM-enriched and embedded database out, semantic search served over a REST API — built to practice the full path from raw scraped data to a production-deployed, cloud-hosted system.

🔗 Live demo: https://semantic-news-pipeline-a2zq3amtbjpt4t8vf7m5ub.streamlit.app/  
🔗 Live API: https://ai-news-api-104487450523.us-central1.run.app/docs

> **Demo note:** the demo runs on free-tier hosting, which sleeps when idle. The first load may take ~30 s; if Streamlit shows a "wake up" button, click it.

![AI News Search demo](docs/screenshot.png)

Built on the AI engineering meetup course taught by Lindsey Peng, then extended by me.

## Before / after

What I added on top of the course version:

| | Course version | Now |
|---|---|---|
| Sources | 1 (Hacker News) | 4 (Hacker News, OpenAI, Google DeepMind, arXiv) |
| Unit tests | 5 | 74 |
| CI | none | GitHub Actions runs the tests on every push to `main` and every pull request |
| Refusal-aware evaluation | none | 9-question set and a similarity-cutoff sweep (see [Evaluation](#evaluation)) |

## What this project shows

| Layer | What it demonstrates |
|---|---|
| Scraping & validation | Live scraping of Hacker News, AI lab blogs (OpenAI, Google DeepMind) and arXiv, article extraction, normalized into a strict Pydantic schema — bad data rejected at the boundary, not discovered downstream |
| Structured LLM output | OpenAI's structured output (not free-text parsing) for article summarization and tagging, validated against a Pydantic model before it ever reaches storage |
| Semantic search (RAG-lite) | Articles chunked, embedded (`text-embedding-3-small`), and indexed in Postgres via `pgvector`; search ranks results by vector similarity, not keyword matching |
| Cloud deployment | Containerized with Docker, deployed as a Cloud Run **Service** (the live API) and a separate Cloud Run **Job** (the batch pipeline), with credentials in Secret Manager and a hosted Postgres database on Supabase |
| Automation | Cloud Scheduler triggers the batch pipeline weekly — no manual runs required |

## Architecture

```mermaid
flowchart LR
    A[Scrapers<br/>Hacker News · AI lab blogs · arXiv] --> B[Pydantic schema<br/>validation]
    B --> C[(Postgres<br/>news_items)]
    C --> D[LLM enrichment<br/>summary + tags]
    D --> E[Chunk + embed<br/>tiktoken, OpenAI]
    E --> F[(pgvector<br/>news_chunks)]
    F --> G[FastAPI<br/>/news /search /ask /health]
```

Each stage only trusts data the previous stage already validated — a scraper change never touches the database layer, and a database change never touches the API layer.

## The semantic search layer

The core technical piece: `/search` doesn't do keyword matching. A query gets embedded into a 1536-dimension vector, and Postgres (via `pgvector`'s HNSW index) returns the chunks whose embeddings are closest by inner product — so a search for `"AI safety"` can surface an article that never uses those exact words, as long as it's talking about the same underlying concept. Results are one per article: after the similarity cutoff, only each article's best-scoring chunk is kept, so a long article can't fill every slot.

Built manually rather than through a framework like LangChain — the tokenization, chunking (`tiktoken`, 500-token windows), embedding, and vector-index logic are all hand-written and understood end to end, not abstracted behind a library call.

## Grounded Q&A

`POST /ask` answers a question from retrieved article chunks only — the prompt explicitly forbids outside knowledge, and if retrieval doesn't clear a similarity threshold, it returns "Not enough information" instead of guessing. Every answer ships with its supporting citations.

## Evaluation

### Answer accuracy: 12-case suite

Correctness is checked with a fixed evaluation corpus (`evaluation/`) rather than eyeballing outputs: 4 articles independent of whatever the live scraper has indexed, 12 questions spanning numeric, boolean, and free-text answers, and a deterministic scorer — not an LLM grading itself — that extracts and compares the actual value (a regex for numbers, a canonical true/false match, a normalized substring check for text) rather than trusting a "looks about right" judgment. Three metrics per run:

- **Retrieval accuracy** — did the expected source article get retrieved at all
- **Answer accuracy** — is the generated answer both marked `supported` and scored correct by the deterministic matcher
- **End-to-end accuracy** — both of the above together

Latest run:

```
Retrieval accuracy: 12/12 (100.0%)
Answer accuracy: 12/12 (100.0%)
End-to-end accuracy: 12/12 (100.0%)
```

Reproduce it locally with the app running (`uv run uvicorn app.main:app --reload --port 8001`):

```bash
uv run python -m evaluation.run_evaluation --base-url http://localhost:8001
```

### Refusal-aware retrieval: 9-question set

The 12-case suite only asks answerable questions, so it can't show whether the system refuses when it should. `evaluation/my_questions.json` adds 9 questions against the live corpus: 6 answerable, 2 unanswerable (the current Bitcoin price, the latest Bundesliga result) and 1 near-miss (LoRA fine-tuning, which only loosely matches some articles). `evaluation/threshold_sweep.py` runs them against the local database for similarity cutoffs from 0.30 to 0.60 and reports retrieval and refusal metrics at each one.

Across every cutoff from 0.30 to 0.60:

| recall@5 | MRR | Correct refusals | False refusals |
|---|---|---|---|
| 1.00 | 1.00 | 3/3 | 0 |

The set is small (9 questions), so treat this as a sanity check, not a benchmark. The cutoffs in use are **0.30 for `/ask`** and **0.35 for `/search`**.

```bash
uv run python -m evaluation.threshold_sweep
```

## Real bugs, found and fixed

- **A trailing newline byte in a Secret Manager secret** silently corrupted the production database connection string (`postgres` became `postgres\n`, a nonexistent database) — traced through Cloud Run logs to the exact byte, not just the surface `500` error, and fixed by controlling the exact bytes written rather than trusting copy-paste.
- **A DNS resolution failure on Supabase's direct connection** from the local dev environment — resolved by switching to Supabase's session pooler connection, the officially recommended alternative for networks where direct IPv6 resolution fails.
- **An IAM propagation delay** caused the first Cloud Scheduler trigger to fail silently before the grant had synced — confirmed via execution logs rather than assumed, and Scheduler's own retry logic recovered once permissions caught up.
- **Row Level Security was disabled by default** on the Postgres tables, flagged by Supabase's security scanner as critical (any client holding the project's public API key could read or write the tables directly, bypassing the API entirely) — closed by enabling RLS with no policies, denying all access through Supabase's public API while leaving the app's own database connection unaffected, since it authenticates as the table owner, a role Postgres exempts from RLS by default.

## Known limitations

- Four sources: `hackernews`, `openai_news`, `deepmind_blog` (RSS) and `arxiv` (cs.AI / cs.CL / cs.LG). Adding an RSS feed means adding it to `DEFAULT_FEEDS` in `app/scrapers/rss.py` and to `SOURCE_OPTIONS` in `streamlit_app.py`; there is no Anthropic or YouTube source.
- No API authentication or rate limiting on `/search` or `/ask`. Each call costs a real OpenAI request (an embedding for `/search`; an embedding plus an LLM generation for `/ask`), so both public endpoints have no abuse protection.
- Free-tier hosting: Supabase pauses the database after inactivity (a scheduled GitHub Action pings the API twice a week to prevent this), and the Streamlit app sleeps when idle.
- arXiv ingests only the latest 20 papers per run, so coverage of any one research topic is thin.
- The Hacker News source has no relevance filter: it takes the current top stories, so some of them aren't about AI.
- The unit tests run on every push to `main` and on pull requests via GitHub Actions, but the 12-case evaluation (`evaluation/run_evaluation.py`) is run manually, because it needs a running API and an OpenAI key.

## Run it locally

```bash
git clone https://github.com/abhiwalia33/Semantic-news-pipeline.git
cd Semantic-news-pipeline
uv sync
cp .env.example .env   # fill in OPENAI_API_KEY and DATABASE_URL
docker compose up -d   # starts local Postgres with pgvector
uv run python -m app.database.create_tables
uv run python -m app.pipeline          # scrape, enrich, index
uv run uvicorn app.main:app --reload --port 8001
```

Then visit `http://localhost:8001/docs`.

To initialize a fresh database (local or hosted), set `DATABASE_URL` to it and run `uv run python -m app.database.create_tables`.

The Streamlit frontend uses the deployed API by default; to point it at the local API, set `NEWS_API_BASE` (bash: `NEWS_API_BASE=http://localhost:8001 uv run --with streamlit streamlit run streamlit_app.py`; PowerShell: `$env:NEWS_API_BASE="http://localhost:8001"` first).

## What I learned

- **Validate at the boundary.** Normalizing every scraper into one strict Pydantic `NewsItem` meant a new source could only break its own scraper, not the database or the API.
- **A perfect score on a small set says little on its own.** The 12-case suite scores 100%, but every question in it is answerable, so it can't show whether the system refuses when it should. Adding unanswerable and near-miss questions is what made the cutoff choice checkable.
- **Search and Q&A want different retrieval.** `/search` reads best as one result per article, but `/ask` needs several chunks from the same article to answer multi-part questions, so the deduplication lives only in `/search`.
- **Most production failures were configuration, not code.** A trailing newline in a secret, a DNS failure on Supabase's direct connection and an IAM propagation delay were each found by reading logs, not by changing code.
- **Free tiers need operating, not just deploying.** Keeping the demo usable took a keep-alive workflow and a clear "waking up" message in the UI.

## Tech stack

Python · FastAPI · SQLAlchemy · PostgreSQL + pgvector · OpenAI API (structured output, embeddings) · Docker · Google Cloud Run · Google Secret Manager · Google Cloud Scheduler · Supabase

## Project structure

```
app/
  scrapers/     # source-specific scrapers -> NewsItem
  schemas/      # shared Pydantic models (NewsItem, ArticleEnrichment, SearchResult, AskRequest/AskResponse)
  agents/       # LLM calls: enrichment, embeddings, grounded answer generation (structured output)
  database/     # SQLAlchemy models, connection, repository (all DB access isolated here)
  services/     # orchestration: ingestion, enrichment, indexing
  api/routes/   # FastAPI endpoints: news, search, ask, health
  pipeline.py   # batch entry point (ingestion -> enrichment -> indexing)
  main.py       # FastAPI app
evaluation/     # fixed corpus, question set, deterministic scorer, evaluation runner
streamlit_app.py  # Nord-themed frontend (Search + Ask tabs), deployed on Streamlit Community Cloud
Dockerfile
```
