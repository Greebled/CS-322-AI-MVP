# FAQ Builder

**Github:** `https://github.com/Greebled/CS-322-AI-MVP.git`

**Video demo:** https://uoregon.hosted.panopto.com/Panopto/Pages/Viewer.aspx?id=b04dcc7b-dedb-4c1c-8c76-b512003c1184

**Author:** Jasper Riggs

Paste a product document, ask questions in plain English, and get answers grounded in that document. The source passages are highlighted, and every answer is saved as an editable FAQ entry in MongoDB.

---

## Tech stack

| Layer | Technology |
|---|---|
| Containers | Docker + Docker Compose (services: `web`, `db`, `ollama`, plus a one-shot `ollama-pull`) |
| Backend | Python 3.12, Flask 3.0.3 |
| Database | MongoDB 7.0 (PyMongo 4.8.0) |
| Frontend | HTML, CSS, vanilla JavaScript (`fetch` for AJAX), no JS libraries |
| AI | **Llama 3.2 3B** (open-source) served locally by **Ollama** in its own container: free, no API key. Optional: Anthropic Claude via the Messages API. Built-in no-AI keyword fallback. HTTP calls via `requests` 2.32.3 |
| Tests | pytest 8.3.2 |

## How to run locally

```bash
git clone <bitbucket-url>
cd faq-builder
docker compose up --build
```

Open **http://localhost:5001**. No API key or account is needed: the app uses a free open-source model running in the `ollama` container.

- **First run:** the `ollama-pull` service downloads the model (~2 GB) once and then exits. Later runs reuse it from the `ollama_data` volume. Questions asked before the download finishes are answered by keyword matching, and the app says so.
- **Speed:** a local model runs on your CPU, so answers take a few seconds up to about a minute. The first question is slowest because the model loads into memory.
- **Memory:** give Docker at least 4 GB of RAM (Docker Desktop → Settings → Resources). On a low-memory machine, use the smaller model: put `OLLAMA_MODEL=qwen2.5:1.5b` in a `.env` file (see `.env.example`) and run `docker compose up` again.
- **Ports:** Flask listens on 5000 inside its container and is mapped to **5001** on your machine. MongoDB and Ollama are reachable only inside the Docker network.

**Other AI options:** copy `.env.example` to `.env` and set `AI_PROVIDER`:
- `claude` uses Claude, which needs a paid Anthropic API key.
- `extractive` uses no AI model at all.

To stop the app, run `docker compose down`. Your data and the downloaded model are kept. To also wipe the database and the model, run `docker compose down -v`.

## How to run tests

```bash
docker compose run --rm web pytest -q
```

The suite has 45 tests and needs no database, no model, and no API key. The API tests swap in an in-memory `FakeRepo` and a `FakeProvider` (see `web/tests/fakes.py`).

- `test_faq_logic.py`: unit tests for chunking, retrieval, tokenizing, and prompt building (pure functions)
- `test_validation.py`: input validation rules
- `test_ai_providers.py`: Ollama and Claude providers with a fake HTTP client (success, "not in document", errors), plus provider selection
- `test_api.py`: REST endpoints through Flask's test client. Covers status codes, caching of repeated questions, fallback when the AI fails, and cascade delete.

---

## REST API

| Method | URI | Purpose | Success |
|---|---|---|---|
| GET | `/api/docs` | List documents (with FAQ counts) | 200 |
| POST | `/api/docs` | Create a document `{title, content}` | 201 + `Location` |
| GET | `/api/docs/<id>` | Read one document | 200 |
| PUT | `/api/docs/<id>` | Replace title/content (re-chunks it) | 200 |
| DELETE | `/api/docs/<id>` | Delete document **and** its FAQ entries | 204 |
| GET | `/api/docs/<id>/faqs` | List saved Q/A pairs (pinned first) | 200 |
| POST | `/api/docs/<id>/faqs` | Ask a question → creates a FAQ entry. Include `answer` to add one manually. | 201 (new) / 200 (already saved) |
| GET | `/api/faqs/<id>` | Read one FAQ entry | 200 |
| PUT | `/api/faqs/<id>` | Update `question`, `answer`, and/or `pinned` | 200 |
| DELETE | `/api/faqs/<id>` | Delete a FAQ entry | 204 |
| POST | `/api/faqs/<id>/regenerate` | Ask the AI again for an existing question | 200 |
| GET | `/api/health` | Database status + which AI provider is active | 200 |

Errors use standard codes with a JSON body: `{"error": "...", "details": {"field": "message"}}`. The codes are 400 (validation), 404, 405, and 503 (database down).

The main design decision: **asking a question is modeled as creating a resource.** `POST /api/docs/<id>/faqs` creates a FAQ entry, so the AI call is part of resource creation, not a custom "ask" verb. Only `/regenerate` is a pragmatic action-style endpoint.

Example:

```bash
curl -X POST localhost:5001/api/docs/<id>/faqs \
     -H "Content-Type: application/json" \
     -d '{"question": "How do I reset it?"}'
```

## How it works

```
Browser (app.js) --fetch/JSON--> Flask routes (app.py)                 ollama container
                                   |-- validation.py   check input
                                   |-- faq_logic.py    chunk doc, rank passages (pure functions)
                                   |-- ai_providers.py Ollama / Claude / keyword (shim) --HTTP--> Llama 3.2
                                   '-- db.py           MongoDB access layer
```

1. When a document is saved, it is split into ~700-character sections (`chunk_document`).
2. When a question comes in, its normalized form is checked against saved FAQ entries. If it was already asked ("How do I reset it?" vs "how do i RESET it"), the saved answer comes back without another AI call.
3. Otherwise, sections are ranked by a small TF-IDF keyword score (`retrieve`). The top 4 go to the AI model (local Llama via Ollama by default, or Claude) with instructions to answer only from those passages, or to reply `NOT_IN_DOC`.
4. If the model fails (still downloading, out of memory, network error, bad key), the app falls back to quoting the best-matching sentences and tells the user it did.
5. The answer, its source passages, and which provider produced it are saved in MongoDB. The UI highlights the question's keywords inside each source passage.

### Project layout

```
docker-compose.yml        db, ollama, ollama-pull, web; named volumes; health checks
.env.example              template for secrets (real .env is git-ignored)
web/
  Dockerfile
  requirements.txt
  app.py                  Flask app + REST routes
  config.py               reads environment variables
  db.py                   MongoRepository (all PyMongo code)
  faq_logic.py            pure domain logic
  ai_providers.py         OllamaProvider / ClaudeProvider / ExtractiveProvider + provider table
  validation.py           request validation
  templates/index.html
  static/css/style.css
  static/js/app.js        AJAX + UI
  static/samples/         sample thermostat manual for the demo
  tests/                  pytest suite + fakes
```

---

## What is cool about this project?

- **Answers show their evidence.** Each answer expands to the exact document passages it came from, with the question's keywords highlighted. You can check the AI instead of trusting it.
- **It saves money and stays consistent.** Repeated questions (even with different capitalization or punctuation) return the saved answer instantly instead of calling the AI again.
- **It's free and private.** The AI model runs on your own machine inside Docker, so documents never leave your computer and there's no API bill.
- **It degrades gracefully.** If the model is still downloading or fails, the app still works using keyword matching, and it tells you which mode answered.
- **The FAQ is curated, not just generated.** You can pin, edit, re-ask, or delete answers, and edited answers are labeled as human-edited.

## What AI tool(s) did I use, and for what?


**1. Llama 3.2 3B (Meta, open-source), served by Ollama, as part of the running app (model inference).**
- Runs locally in the `ollama` Docker container. It's free, and no data leaves the machine.
- Endpoint: `POST http://ollama:11434/api/chat` with `"stream": false` and `"temperature": 0.2`
- Model: set by `OLLAMA_MODEL` (default `llama3.2:3b`)
- System prompt (from `web/faq_logic.py`):
  > You answer customer questions about a product using only the documentation passages provided. Reply in 1 to 4 plain sentences with no markdown, no headings, and no preamble. Do not invent details that are not in the passages. If the passages do not contain the answer, reply with exactly: NOT_IN_DOC
- User message format:
  ```
  Document: <title>

  Passages:
  [1] <passage>
  [2] <passage>

  Question: <user's question>
  ```

**2. Claude for code generation and design.**
- I gave claude the parameters of the project, and attached several examples of past code I'd written for this class, as well as some examples from the textbook. This was so that it would organize the project similarly to the previous ones, and be more familier to me and therefore easier to debug. I originally had the project use claude as the ai model running in the app as well, since I forgot I'd have to pay extra for that. After I realized that I had it rewrite the project to use llama. I got an error the first time I built because my computer is very slow and low on storage. Claude helped me diagnose the issue. I also asked claude to write an example document I could put in the app to test it.
- Prompts: 
  - `Build an MVP web app for an AI FAQ assistant builder where you input a product doc, query via natural language, and the app stores Q/A pair The stack must include: Docker: App runs via Docker (single docker-compose.yml or multi-container setup). Flask: Backend API server using Flask. Javascript + AJAX: Frontend uses vanilla JS (or minimal framework) to call API endpoints asynchronously. MongoDB: Persist application data (users, items, logs, results, etc.). REST: Design a clear REST API for the app (CRUD operations at minimum). UX: Deliver a simple, usable UI -- think flow, clarity, feedback, loading states, validation. make sure the ai won't answer questions about the doc it doesn't have the answer to with info not in the doc. base your implementation off of the code examples I've attached.`
  - `which free ai models would you recommend using in the app instead of claude?`
  - `update this implementation to use llama instead of claude`
  - `when I build I see this in the console, can you explain what the exact issue is? (I attached a very lengthy console output to this prompt that I decided not to attach here to save on length)`
  - `I'm attempting to run the tests, and the console is getting stuck at this point and not finishing. why is that? (again, attached a long console output to this prompt.)`
  - `create an example document I can upload to the app to test it`
  - `create a readme with the following: Project title and one-sentence summary. Tech stack (explicit: Docker, Flask version, MongoDB version, JS libs). How to run locally (exact commands; e.g., docker-compose up --build, ports used). How to run tests. create these sections for me to fill out later: What is cool about your project? What AI tool(s) did you use, and for what specific tasks? What did you learn? What were the main technical challenges? How did you solve them?`

## What did I learn?

**A shim layer makes it easy to swap parts.** The app talks to the AI through one small interface: `provider.answer(question, passages, doc_title)`. The Ollama, Claude, and keyword-matching providers all implement that same method, and the active one is chosen from a table based on configuration. When I switched from Claude to a free local model, I only had to add one class and one table entry; none of the routes changed. This helped me understand the idea of portability layers that we covered.

**Local and hosted models have real tradeoffs you need to think about.** Running Llama 3.2 locally through Ollama is free, needs no account or API key, and keeps documents on my own machine. However, it runs on the CPU, so answers can take up to a minute. It also needs a lot of disk space and memory, and its answers are less polished than a hosted model like Claude. A hosted API is faster and more accurate but costs money. This isn't really worth investing in for a class project, but I could see how if you were making somethign for a small business that has a tight budget, it would be a tough decision to make. 

**REST design means thinking in resources, not actions.** Instead of a custom `/ask` endpoint, I modeled asking a question as creating a FAQ resource with `POST /api/docs/<id>/faqs`. A new answer returns `201 Created` with a `Location` header pointing to the new entry. If the same question was already answered, the API returns `200 OK` with the saved entry instead of creating a duplicate. Choosing status codes carefully made the API's behavior clear to the frontend without extra flags.

## Main technical challenges and how I solved them

**Deciding what to send to the AI.** Sending a whole document with every question would be slow, especially for a small local model with a limited context window. To fix this, the app splits each document into sections of about 700 characters when it's saved. When a question comes in, it ranks the sections by keyword relevance and sends only the top four to the model. The same ranking is reused to show the user which passages the answer came from.

**A slow local model.** Because the local model can take up to a minute per answer, I raised the request timeout so slow answers wouldn't count as failures. I also added a loading message telling users that a local model can be slow, and disabled the input while a request is running so it can't be submitted twice. To avoid running the model more than needed, the app normalizes each question (ignoring capitalization and punctuation) and returns the saved answer if the same question was already asked.

**Keeping the AI from making things up.** Small models in particular tend to invent plausible sounding answers. The prompt tells the model to answer only from the provided passages and to reply with the exact word `NOT_IN_DOC` when the answer isn't there, and the app shows "The document doesn't cover this question" in that case. Because small models sometimes wrap that word in extra text, the code checks whether the reply contains it rather than requiring an exact match. Every answer also shows its source passages with the question's keywords highlighted, so users can check the answer themselves.

**Docker Desktop crashing during the build.** The first time I built the project with the Ollama service, Docker Desktop crashed with a `SIGBUS` error in containerd. This turned out to be a disk space problem: the Ollama image and the model download add up to several GB, and Docker's virtual disk ran out of room. I freed space with `docker system prune` and checked Docker's disk limit in its settings. I also learned to run `docker compose up --no-deps db web` to test the rest of the app without starting Ollama.

**Tests that started the server instead of running.** When I first tried to run the tests in Docker, the command started the Flask development server and appeared to hang. The container's entrypoint was still launching `app.py`, so the `pytest` command was being passed to the app as arguments instead of running on its own. I fixed it by overriding the entrypoint with `--entrypoint pytest` and by making sure the Dockerfile uses only `CMD ["python", "-u", "app.py"]`, which lets other commands replace it.

**Making sure Flask didn't start before MongoDB was ready.** In Docker Compose, a plain `depends_on` only waits for the database container to start, not for MongoDB to accept connections. To avoid connection errors on startup, I added a `healthcheck` to the database service that pings MongoDB, and set the web service to wait for `condition: service_healthy`.
