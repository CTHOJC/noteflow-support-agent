# LLM API vs local-first — decision note for the NoteFlow support agent

Prepared 2026-11-11 (Asia/Shanghai) to make the one open stack decision easy.
Nothing in `workspace/noteflow-support-agent-plan.md` was changed.
The other open decision — NoteFlow as the example product — is separate,
and the docs-gap patch in `eval-docs-alignment.md` is unchanged.

## Recommendation: start with an LLM API, keep local as a swap

Use an API for Phase 1–2, with the embedding and chat calls behind a thin
wrapper so a local model can replace them later without changing retrieval,
the agent prompt, Chroma, FastAPI, or the eval set. This matches the plan's
own recommendation ("LLM API to start … embeddings from the same provider").

## Why cost is not the blocker

Checked 2026-11-11 via web search (prices change — verify on OpenAI's pricing
page before budgeting):

- `text-embedding-3-small`: $0.02 per 1M input tokens
- `gpt-5-mini` class: ~$0.25 input / $2.00 output per 1M tokens
- `gpt-5-nano` class: ~$0.05 input / $0.40 output per 1M tokens

Rough maths for this project, not a bill:

- 30 docs pages, ~500 words/page ≈ 20,000 tokens to embed once:
  20,000 × $0.02/1M ≈ **$0.0004**. Re-embedding 100 times is still ~$0.04.
- One full 20-question eval run, ~1,000 input + ~200 output tokens per
  question ≈ 20,000 input + 4,000 output tokens:
  ~$0.005 + ~$0.008 ≈ **$0.01–0.02 per run** on a mini-class model,
  less on nano. Dozens of eval runs stay well under $1.

So for a portfolio project of this size, API cost is effectively negligible;
the real trade-off is setup time and answer quality, not money.

## Comparison

|  | LLM API first | Local-first (Ollama) |
|---|---|---|
| Setup | API key + two client calls; minutes | Install Ollama, pull models, check RAM/GPU; an afternoon of setup and tuning |
| Embedding | `text-embedding-3-small`, 1,536 dims, $0.02/1M | `nomic-embed-text`, 137M params, 768 dims, ~274 MB, CPU-friendly, $0 |
| Chat model | Mini/nano-class API model; strongest at following the strict "cite or escalate" prompt | Local 8B-class model (e.g. Llama 3.1 8B / Qwen), needs ~8–16 GB RAM; slower, weaker at strict citation and refusal |
| Retrieval quality | Baseline is the stronger embedder, so early eval failures are more likely chunking/prompt issues — easier to learn from | Weaker embedder + weaker chat model confounds the diagnosis: is a failure retrieval, the model, or the prompt? |
| Speed / offline | Needs internet; fast, no local load | Offline, private, $0 per call; slower on a laptop, especially without a GPU |
| Portfolio signal | Shows the stack most teams actually ship (API + RAG + eval) | Shows self-hosting skill, but risks the demo looking worse for reasons unrelated to the RAG design |
| What stays the same | Chroma, 600-char chunks, top-8 → top-4 retrieval, FastAPI, 20-question eval | Same — only the two model clients change |

Local sources checked 2026-11-11: Ollama + Chroma guides use
`ollama pull nomic-embed-text` and `ollama pull llama3.2` / a Qwen model,
with Chroma as a local persistent store — the stack works, it is just the
harder place to start learning retrieval and guardrails.

## What changes if you switch later

Only the model layer, if it is wrapped from the start:

1. Embedding model name + dimension changes (1,536 → 768 for
   `nomic-embed-text`), so **re-ingest everything** — vectors from two
   embedders are not comparable.
2. Chat client changes from the API client to Ollama (`localhost:11434`).
3. Re-run the same 20-question eval and compare the same four metrics
   (% correct citations, % correctly escalated, % hallucinated, response time).

That switch is a good Phase 4 stretch goal / README section ("swapped to
local, eval moved from X to Y"), not an MVP requirement.

## The other two things still waiting on you

1. **NoteFlow — yes or another fictional product?** Docs writing (Phase 1)
   can start either way, but the names in the docs depend on this.
2. **Docs-gap patch defaults — approve or change?** From
   `eval-docs-alignment.md`: Trash keeps deleted notes **30 days**,
   account-deletion grace period **30 days**, attachment limit **25 MB**
   per file. If you change any number, the matching eval answer changes too.

## One-reply way to close all three

> API first, NoteFlow yes, patch defaults OK
> — or say which part to change, e.g. "API first, NoteFlow yes, but make
> Trash 14 days" / "local-first instead".

No reply needed now — this note is saved here for when you are ready, and
Phase 1 docs can be written before the API/local choice is final.
