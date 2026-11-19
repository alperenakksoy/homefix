# Workshop 1 — n8n basics: your first workflow (~30–45 min)

**Goal:** understand how data flows through n8n nodes. Every later workshop (vision, Qdrant, agent) is built on this.

**Core idea:** n8n passes **items** (JSON objects) from node to node. Each node receives a list of items, does something, outputs a list of items.

## Step 0 — Start the stack
1. Open **Docker Desktop** and wait until it says "running".
2. In the repo root:
   ```bash
   docker compose up -d
   docker compose ps          # qdrant and n8n should be "running"
   ```
3. Open http://localhost:5678, create the local owner account (it stays on your machine).

## Step 1 — Webhook in, response out
1. **New workflow** → add node **Webhook**
   - HTTP Method: `POST`, Path: `hello`, Respond: **Using 'Respond to Webhook' node**
2. Add node **Respond to Webhook** after it (Respond With: *First Incoming Item*).
3. Click **Listen for test event** on the Webhook node, then in a terminal:
   ```bash
   curl -X POST http://localhost:5678/webhook-test/hello \
     -H "Content-Type: application/json" \
     -d '{"text": "my washer shows E18"}'
   ```
4. Look at the Webhook node's **output**. Where is your `text`? (Hint: under `body`.)

> **Predict first:** what will the curl command print? Write it down, then run it.

## Step 2 — Transform data with an Edit Fields (Set) node
Insert **Edit Fields** between the two nodes.
- Add field `question` = expression `{{ $json.body.text }}`
- Add field `received_at` = expression `{{ $now }}`
- Turn on **Include Other Input Fields: off** so only your fields remain.

Re-run the curl. The response should now have just `question` and `received_at`.

**Key skill: expressions.** `{{ ... }}` is JavaScript evaluated per item. `$json` = the current item's data, `$now` = current time. Click a field in the left panel of a node and drag it into an expression to see the path.

## Step 3 — Add a branch (IF node)
Add an **IF** node after Edit Fields: condition `{{ $json.question }}` **contains** `E`.
- true branch → Edit Fields: `route = "error-code"`
- false branch → Edit Fields: `route = "general"`
Both branches connect to Respond to Webhook.

Test with `"my washer shows E18"` and with `"it is noisy"`. This is the seed of our **router**: later the agent decides between manual search and forum search.

## Step 4 — Break it on purpose
1. Send an empty body: `curl -X POST .../hello`. What error appears and in which node?
2. Rename the field in curl to `"msg"` instead of `"text"`. What does the expression return?
3. Open the **Executions** tab. Find your failed run and inspect each node's input/output. *This is how you will debug every workflow.*

## Step 5 — Save it into git
Workflow menu (⋯) → **Download** → save as `n8n/workflows/01-hello.json` and commit it on your own branch.
(n8n workflows are just JSON, so they can be reviewed in merge requests.)

## Check yourself
- What is an item?
- What is the difference between `webhook-test` and `webhook` URLs? (Test = only while "listening"; production = after you activate the workflow.)
- Where do you look when a node fails?

## Next: Workshop 2 — first AI node (read the error code from a photo).
