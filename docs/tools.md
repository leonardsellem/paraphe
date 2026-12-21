# Paraphe tool surface

The contract of the MCP surface Paraphe serves. It is Paraphe's own contract:
the tool names and fields are what they are because the clients that raise
decisions already speak them, and this document is the authority on what they
mean and which lifecycle they take part in.

Transport: Streamable HTTP (JSON responses, or SSE when the client asks for
`text/event-stream`) at `/mcp`, authenticated with the create bearer. The MCP
session id is returned on the `Mcp-Session-Id` header. Responses wrap the tool
result in `result.content[0].text` as JSON.

Every tool rejects unknown parameters, so send exactly the documented fields.

## The credential

One shared create bearer. It can create a card, read a card, update it, cancel
it, report on it and mark it processed. **It cannot answer one.** Answering
requires the owner's own identity, and the only path that accepts it is the
owner-only answer path, which the create bearer is refused on. That asymmetry
is the product: an inbox an agent can approve on its owner's behalf is not an
owner-decision inbox.

## Lifecycle

```
create → the owner sees the card → the owner answers → the agent reads the answer → report → mark processed
```

- **create** — any of `ask_question`, `request_approval`, `request_feedback`,
  `notify_user`. Every create but `notify_user` needs a stable `external_id`;
  a repeat with the same `external_id` returns the existing card and does not
  notify again.
- **record** — the create result carries the `request_id` and names the reading
  path (`read_with: get_response`). Keep the id with the work; a session ending
  with an open card records it and its continuation so the next run can act.
  Every create, duplicate and update result also carries `copy_notes`: short
  English notes flagging junk copy — a tracker key or a commit hash in the
  headline, a code in a choice label, a build-jargon token (`PR`, `CI`, `SHA`,
  `MCP`, `rebase`, `worktree`, `cherry-pick`), or an empty `context` /
  `details`. An empty list means the copy passed. The card is still created,
  stored and sent unchanged: the note asks for the fix on the next card, and
  the identifier belongs in `ticket` / `links`.
- **see** — the configured destination shows the card to the owner: the tap
  adapter on a phone, or the console destination on the machine running
  Paraphe.
- **answer** — the owner answers on that destination, or through the owner-only
  answer path. On Telegram the owner's long-press reply to a card message is
  an answer too: the text is recorded verbatim as the card's answer and the
  card closes exactly as a tap would. An answer is bound to the card's
  `version`; a superseded version is refused and the card is unchanged.
- **read** — `get_response` and `list_unprocessed` show the answer without
  consuming it. The answer is nested at `response.choice`. When you next run,
  drain the answers that are yours.
- **wait** — `ask_question`, `request_approval` and `get_response` accept
  `wait_seconds` (0–60): the call parks until the owner answers inside the
  window or the window ends, then returns the reading envelope — answered, or
  still pending. The `paraphe wait <request_id>` command repeats that bounded
  window until the card is answered or can no longer be answered, and prints
  the answer when it arrives (exit 0 answered, 3 expired or not answerable,
  4 unknown). Any runner that can background a command is returned by the
  answer; polling stays sufficient on its own.
- **report** — `report_execution` records the outcome of an approval.
- **close** — `mark_processed` is idempotent.

## Tools

| Tool | Required | Optional | Kind |
|---|---|---|---|
| `how_to_use` | — | — | read this first |
| `ask_question` | `question` | `context`, `choices`, `choice_notes`, `allow_freeform` | create, open `question` |
| `request_approval` | `title` | `details` | create, open `approval` |
| `request_feedback` | `title` | `details` | create, open `feedback` |
| `notify_user` | `title` | `message`, `result` | status only, never a decision |
| `get_response` | exactly one of `request_id` or `external_id` | `wait_seconds` | read |
| `list_pending` | — | — | read, cards waiting |
| `list_unprocessed` | — | — | read, answers not yet processed |
| `update_request` | `request_id`, `expected_version` | `title`, `details`, `choices`, `choice_notes`, `renotify`, and the shared fields | revise in place |
| `cancel_request` | `request_id` | `reason` (`cancelled` \| `resolved_elsewhere`) | withdraw |
| `report_execution` | `request_id`, `outcome` | `note`, `result` | approval closeout |
| `mark_processed` | `request_id` | — | idempotent closeout |

The three asking tools and `update_request` also accept the provenance fields
below; `choice_notes` is a `choices`-parallel array of one-line notes.

## Shared create fields

Accepted on every create, and on `update_request`.

| Field | Constraint | Meaning |
|---|---|---|
| `external_id` | string ≤200, required on creates except `notify_user` | the caller's own stable key; makes retries idempotent |
| `risk` | `low` \| `medium` \| `high` \| `critical` (default `medium`) | honest risk, not a display hint |
| `priority` | `low` \| `normal` \| `high` \| `urgent` (default `normal`) | the caller's own ordering |
| `project` | string ≤120 | which work the card belongs to |
| `source_thread` | string ≤200 | the session or thread the card came from; descriptive metadata, nothing is woken from it |
| `recommendation` | string ≤1000 | what the agent advises |
| `consequence` | string ≤1000 | what the approval sets in motion, and what happens if the owner does nothing; on the phone (Telegram) card renders as *If approved:* |
| `prohibitions` | up to 8 strings, each ≤200 | what the answer does not authorise; on the phone (Telegram) card renders as *Limits:* |
| `links` | up to 8 URIs, each ≤500 | evidence |
| `agent_name` | string ≤60 | which agent asked |
| `wait_seconds` | 0–60 | on `ask_question`, `request_approval` and `get_response`, the call parks until the owner answers or the window ends, then returns the answer envelope; elsewhere accepted and not slept on |
| `expires_in_seconds` | 900–2 592 000 (default 14400) | card life; a card past it is unanswerable |
| `rule_key` | accepted and ignored | always-allow is not product |

On the console the labels differ: it prints `consequence` as `if ignored:`
and does not print `prohibitions` at all.

## Declared class

`decision_class` is **required** on `ask_question`, `request_approval` and
`request_feedback`, and accepts only `irreversible` or `authority`. Omitting it,
passing `null`, or declaring `reversible` is refused before any card or
notification exists — route reversible forks to the Plannotator Inbox. Legacy
rows stored before this field existed still read back `null`. `notify_user` and
`update_request` refuse the field with `unknown parameter`. On Telegram, the
declared class renders as `[irreversible]` or `[authority]` on the card kind
line and in pending-list rows.

## Provenance

Optional on `ask_question`, `request_approval`, `request_feedback` and
`update_request`. It travels with the ask — supplied by the caller, never
guessed — and renders as the card's identity line in this order, absent
fields omitted.

| Field | Constraint | Meaning |
|---|---|---|
| `runtime` | string ≤40 | which runtime asks (`Hermes`, `Claude Code`, `Codex`, …) |
| `repo` | string ≤120 | which repository the ask is about |
| `worktree` | string ≤120 | which checkout; omit for the canonical checkout |
| `ticket` | string ≤200 | which ticket the ask is about; a URL renders as a tappable link |

## Writing the card

Every card carries its origin and its purpose first, and its tap semantics
are plain. Four rules — this is the writing contract:

1. **Origin stated.** Who is asking and where it runs: `agent_name` and the
   provenance fields, which render as the identity line. Never guessed:
   supply what is true, leave out the rest. A destination that prints body
   text only gets the same in the first body lines.
2. **Purpose first.** Why the action is needed comes before the action
   detail. `question` / `title` is the purpose in one line;
   `context` / `details` opens with the why, then names the exact command
   or change.
3. **Tap semantics plain.** What the approve tap authorises and what it
   does not: on the phone (Telegram) card, `consequence` (the *If approved:* section)
   says what the approval sets in motion; `prohibitions` (the *Limits:* section)
   says what it does not authorise. On an approval, spell out both taps —
   what Approve does, what Deny does — so the owner never decodes a button.
4. **Context first, in plain words.** Open with one or two sentences on the
   situation — what is happening, why the owner is asked, what the answer
   changes — before the question or the action detail. No tracker codes
   (`PROJ-123`, `UPX-99`), commit hashes or build mechanics (`PR`, `CI`,
   `rebase`, `worktree`, `MCP`) as the subject of the headline, a choice
   label or the opening sentence; translate them into what they mean for
   the owner, and keep identifiers in `ticket` / `links` or at the end of a
   sentence. Three techniques, described here so the card carries them:
   re-pitch with **context first** — the situation before the ask; write
   **simplified technical English** — short sentences, one term one
   meaning, active voice, subjects the owner recognises; and use the
   **product vocabulary** — card, tap, inbox, owner
   ([`../GLOSSARY.md`](../GLOSSARY.md)) — over internal names.

Before — the headline carries the ticket code and names no situation:

```
question: PROJ-123 : trancher exact canonical bridge
```

After — the headline carries the situation and the goal; the identifier
belongs in `ticket`, the situation opens the `context`:

```
question: La sauvegarde du soir peut-elle rester où elle est ?
context: La sauvegarde de 22 h a échoué deux fois cette semaine.
```

Body copy in that order — purpose, origin, the exact command, the tap
semantics:

```
Pourquoi : the release cannot ship with the store at the old path.
D'où ça vient : agent Hermes · runtime CLI · repo paraphe · worktree
store-move · ticket card-3119.
Command: paraphe store relocate
Approve authorises that one move and nothing else. Deny leaves the store
where it is and the release waits.
```

The full writing standard — plain words for the owner, choices as actions
with a plus and a minus each, one recommendation, honest risk, the field
limits — ships as a skill:
[`skills/paraphe-owner-decision-writing/`](../skills/paraphe-owner-decision-writing/SKILL.md).

## The rendered card

On the phone the card is ordered rich text: identity line, kind (with a risk
word when high or critical), bold title, context, numbered options with their
one-line notes, Recommended, If approved, Limits, links, a reply hint and the
expiry. Long content trims with a visible marker under the platform's message
limit; all field text is escaped, so nothing on a card can inject markup. A
long-press reply on a card message answers it in the owner's own words or
asks a question; a reply to a status message records nothing.

## Answers and outcomes

`get_response` accepts exactly one nonblank string identifier: `request_id`
or the original `external_id` (at most 200 characters). Both or neither,
including a second identifier set to null, are rejected. An unknown identifier
is an error. Use `{"external_id":"decision-1"}` to recover after losing a
create acknowledgement; lookup does not create or re-notify a card.

`get_response`, `list_unprocessed` and `list_pending` share this read envelope:

```json
{
  "request_id": "…",
  "status": "pending | answered | acknowledged | cancelled | expired",
  "version": 2,
  "external_id": "decision-1",
  "choices": ["Approve", "Deny"],
  "expires_at": 1700000900.0,
  "created_at": 1700000000.25,
  "response": {
    "choice": "Approve",
    "text": null,
    "responded_at": "2026-09-10T10:39:03Z",
    "responded_via": "telegram | answer-path"
  },
  "processed_at": null,
  "execution_status": null,
  "kind": "approval",
  "pending": false
}
```

`external_id` is the immutable create identity, not changed by `update_request`.
`choices` are the effective offered choices at the returned `version`, including
`["Approve", "Deny"]` when the card uses the default buttons; `expires_at` is
Unix epoch seconds (or null for legacy cards without expiry). Compare these
fields with the frozen decision before acting. The additions do not change
the existing `version`, nested answer or non-consuming read semantics; the
create bearer still cannot answer a card.

`created_at` is the card's stored creation time in Unix epoch seconds, as a
float, and it is never recomputed at read time. A payload written before the
field existed gets one value at load — `expires_at - expires_in_seconds`,
frozen once and saved. That difference is exact for an unrevised card; for a
card whose TTL edit moved `expires_at` it is an `estimate`, not a recovered
historical fact. When either operand is absent, null, boolean or text the
field is `0.0`: zero means unknown, never a recent creation.

`responded_via` reports how the answer actually arrived, so a locally answered
card is never reported as a phone tap: `telegram` is a tap, `telegram-reply`
is the owner's long-press reply, `answer-path` is the local owner answer. A
reply that is a question or not a decision is not executed: explain, then
re-ask with a fresh card.

### Durable before visible

Clearing the phone's progress indicator is not an accepted answer. The
answer is durable when it is the card's stored response; reads
(`get_response`, `list_unprocessed`, `list_pending`) show it as soon as it is
committed, even while its keyboard cleanup is still pending, and
`processed_at` stays null until `mark_processed`. Cleanup is asynchronous and
retried from the card's stored message identity, so a slow or failed strip
never loses or delays an answer. If the stored update cursor could not be
saved after a terminal result, the same update is replayed; an already
committed answer is refused as answered and never recorded twice. Consumers
still decide and execute separately, exactly as before: a cleared spinner is
not an execution receipt.

`report_execution` takes `outcome` (`accepted` | `rejected` | `completed` |
`failed`) and an optional `result` object: `outcome`
(`success` | `failure` | `partial`), `files_changed`, `tests_passed`,
`tests_failed`, `commit_message`, `duration_seconds`.
