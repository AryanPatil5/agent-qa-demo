# n8n sample — Lead Intake → Validate → Dedupe → AI Qualify → Route

A working n8n workflow that shows the kind of automation build I deliver: a lead
webhook that validates input, de-duplicates within 24h, tags intent with an LLM
(with a keyword fallback if the LLM/key is missing), notifies sales for
high-intent leads, and always returns a clean JSON response to the caller.

Verified end-to-end on **n8n 2.30.4** (import, publish, live webhook calls).

## Flow

```
Webhook POST /webhook/lead-intake
  └─> Normalize & Validate (Code)        -> trims, phone to digits, validates name/phone/message
       └─> Dedupe Check (Code)            -> 24h seen-leads map in workflow static data
            └─> Valid & New? (IF)
                 ├─ false -> Format Invalid -> Respond 400 {ok:false,error}
                 └─ true  -> Build AI Request (Code) -> Qualify with AI (HTTP, OpenAI-compatible)
                                └─> Parse AI Result (Code; LLM JSON or keyword fallback)
                                     └─> High Intent? (IF)
                                          ├─ true  -> Notify Sales (Slack HTTP) -> OK Response (Notified) -> Respond 200
                                          └─ false -> OK Response (Low Intent) -> Respond 200
```

`Qualify with AI` and `Notify Sales` use `onError: continueRegularOutput`, so a
missing key, Slack outage, or bad webhook never breaks the lead flow.

## Configure (2 values)

Open the workflow in n8n and replace the placeholders in the two HTTP nodes:

| Node | Replace | With |
|---|---|---|
| Qualify with AI | `Authorization: Bearer REPLACE_WITH_OPENAI_KEY` | your OpenAI (or compatible) API key |
| Notify Sales (Slack) | URL `https://hooks.slack.com/services/REPLACE_WITH/YOUR/SLACK_WEBHOOK` | your Slack incoming webhook URL |

Leave them as-is to demo: the workflow still returns `200`, with
`aiUsed: false` (keyword fallback) and `notified: false`.
Sales is counted as notified only when Slack returns the literal body `ok`.

## Import & run

In the n8n UI: **Workflows → ⋮ → Import from File** and select
`lead-intake-qualify.json`, then activate it.

Or via CLI:

```bash
n8n import:workflow --input=n8n/lead-intake-qualify.json
n8n publish:workflow --id=leadIntakeDemo01
N8N_PORT=5688 n8n start
```

Then in another terminal, from the repo root:

```bash
curl -s -X POST http://localhost:5688/webhook/lead-intake \
  -H 'Content-Type: application/json' \
  -d @n8n/sample-payload.json
```

### Expected responses (verified)

| Request | HTTP | Body (key fields) |
|---|---|---|
| Valid + buying-intent message | 200 | `ok:true, intent:"high", notified:false, aiUsed:false, reason:"matched buying-intent keyword (fallback)"` |
| Same phone+message again within 24h | 400 | `ok:false, valid:false, error:"duplicate lead within 24h"` |
| Missing phone | 400 | `ok:false, valid:false, error:"phone must have at least 10 digits"` |
| General message, no intent keywords | 200 | `ok:true, intent:"low", notified:false` |
| JSON body without `Content-Type: application/json` | 400 | `error` lists all missing/invalid fields |

Re-running the exact same payload within 24h returns the duplicate `400` by
design; change the phone/message (or clear the workflow's static data) to get a
fresh `200`.

With a real OpenAI key: `aiUsed:true` and intent comes from the model
(gpt-4o-mini, JSON mode) instead of keywords. With a real Slack webhook:
`notified:true`.

## Files

- `lead-intake-qualify.json` — the workflow (15 nodes), ready to import.
- `sample-payload.json` — a valid high-intent lead for the curl call.
- `verify.mjs` — static sanity check (unique names/ids, all connections resolve,
  no unreachable nodes, code/respond/HTTP node hygiene). Run: `node n8n/verify.mjs`
