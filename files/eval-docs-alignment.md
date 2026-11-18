# Eval ↔ docs alignment — gap fix (draft, 2026-11-10)

Prepared while checking `workspace/noteflow-support-agent-plan.md` against its own
20-question golden set. Nothing in the saved plan was changed. These are proposed
additions to confirm when Phase 1 starts — the two open decisions (NoteFlow as the
example product, LLM API vs local-first) are unchanged and still yours.

## The mismatch

The plan's docs outline lists 27 pages. The eval set asks about things no listed
page covers:

| Eval Q | What it asks | In the 27-page outline? |
|---|---|---|
| Q7 | Search inside a single notebook | No — "Search returns no results" is troubleshooting, not how to search within a notebook |
| Q8 | Restore a deleted note | No — no Trash / restore page |
| Q10 | File-size limit for attachments | Only partly — "Attachments won't upload" may mention it, but no explicit limit is stated anywhere |
| Q15 | Deleted account by mistake — can it be recovered, and what happens to shared notes? | No — "Deleting your account" is listed, but no recovery window or shared-notes outcome |
| Q19 (escalate) | Recover notes from an account deleted over a year ago | Correctly unanswerable *if* the recovery page states a limit — see below |

One footnote in the saved plan is also wrong: it says Q8, Q9, Q15 and Q19
"assume docs pages that still need writing". Q9 (change your account email) **is**
covered — "Changing your email or password" is already in Account & settings.
Only Q8, Q15 (and, for the limit, Q19) are actually missing.

## Proposed fix

Add 3 pages and one explicit line to an existing page. That takes the outline
from 27 to 30 pages, and makes every straightforward / tricky question answerable
from the docs, while keeping the 5 escalate questions correctly unanswerable.

1. **Restoring a deleted note** (new, Troubleshooting or Getting started) — covers Q8.
2. **Searching your notes** (new, Getting started) — covers Q7.
3. **Deleting your account and recovery** — expand the existing "Deleting your
   account" page, or add this as its own page — covers Q15 and pins down Q19.
4. **Attachments won't upload** (existing page) — add an explicit file-size limit
   line — covers Q10.

## Draft pages (proposed fictional facts — confirm or change any number)

All facts below are invented defaults for the fictional NoteFlow, marked so you
can change them. If you change a number here, change the matching eval answer
at the same time.

### 1. Restoring a deleted note

Deleted notes go to Trash and stay there for **30 days**, then are permanently
deleted. To restore: open Trash in the sidebar, select the note, choose Restore.
Restored notes return to their original notebook with tags intact. Notes deleted
from Trash, or older than 30 days, cannot be restored — contact support only if
the deletion was within the last 30 days and the note is not in Trash.

### 2. Searching your notes

Use the search bar at the top, or press `/`. To search inside one notebook only:
open that notebook, then search — results are limited to it. Search matches titles,
note text and tags. Use `tag:work` to filter by tag, and quotes `"exact phrase"`
for an exact match. If search returns no results, check you are in the right
notebook, check spelling, and try removing the tag filter (see also: Search
returns no results).

### 3. Deleting your account and recovery

Deleting your account starts a **30-day grace period**: your account is
deactivated immediately and your notes are hidden, but they are not permanently
deleted until day 30. Sign back in within 30 days to cancel the deletion and
restore your account and notes. After 30 days the account and all notes are
permanently deleted and cannot be recovered. Notes you shared: collaborators
lose access when deletion becomes permanent; during the grace period they see
the note as unavailable. This is why Q19 is an escalate case: an account deleted
over a year ago is past the 30-day window, so there is nothing in the docs that
can recover it.

### 4. Attachment limit (one line for "Attachments won't upload")

NoteFlow accepts attachments up to **25 MB per file**. Files larger than 25 MB
will fail to upload — compress or split the file and try again.

## Corrected footnote (to replace the one in the saved plan)

> Questions 8, 15 and 19 depend on the pages above (restoring deleted notes,
> account recovery). Q9 is already covered by "Changing your email or password".
> If a page doesn't exist, its question belongs in the escalate set — that's the
> point of the test.

## What this changes for Phase 1

- Write these 3 pages (plus the one limit line) as real Markdown files alongside
  the other 27, before building `ingest.py` — otherwise retrieval for Q7, Q8,
  Q10 and Q15 will look like a retrieval failure when it is really a docs gap.
- No change to architecture, stack, phases, or the two open decisions.
