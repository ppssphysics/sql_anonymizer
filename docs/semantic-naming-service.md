# Upcoming feature: "Preserve semantic relationships"

Status: **placeholder, not active.** The option appears in Anonymize → Options as *Coming soon*,
disabled. The API refuses `preserve_semantics=true` with `400 semantic_naming_unavailable`
(the refusal is audited as `anonymize_rejected`). The switch is `IMPLEMENTED = False` in
`backend/app/semantic.py`, and configuration alone cannot turn the feature on.

## Goal

Opaque placeholders (`tbl_0001.col_0003`) hide what a script is about, so the external AI has
to guess how tables relate. That limits data-modelling and optimisation advice. With this
option, placeholders get **neutral but meaningful** names that keep the relationships visible,
for example:

| Original | Today | With semantic naming |
|---|---|---|
| `Customers` | `tbl_0001` | `tbl_party` |
| `CustomerId` | `col_0003` | `col_party_key` |
| `SalesOrderHeader` | `tbl_0002` | `tbl_deal` |

## The trade-off (read this first)

To propose names, the naming service must see the **real identifier names**. That is exactly
what this tool otherwise never lets out. The service must therefore be an **internal, approved
AI service** that runs under the same data rules as this server. It is never the external AI
that users paste the result into.

Safeguards built in:

- **Minimal payload.** Only identifier names (tables, views, columns, schemas, aliases, CTEs,
  procedures, ...) are sent, each with its kind. SQL text, string values, numbers, variables
  and temp tables are never sent (`build_request`, covered by tests).
- **Every suggestion is checked; the check fails closed.** A proposed name is used only if:
  - it is 2–40 characters of `[a-z0-9_]` and starts with a letter;
  - it is not a T-SQL keyword or a known built-in name;
  - it does not look like one of our placeholders (`tbl_12`);
  - it is unique;
  - it contains no original name and no 4+ letter word of one (`customer_info` is rejected
    for `CustomerName`).

  A rejected or missing suggestion falls back to the numbered placeholder
  (`validate_aliases`). Rejection reasons are codes only, never the proposed text.
- **Leak check unchanged.** The existing leak check still runs on the final output.
- **Three locks.** The feature runs only if all three are in place:
  1. the code switch (`IMPLEMENTED`);
  2. `SEMANTIC_NAMING_ENABLED=true`;
  3. a valid `SEMANTIC_NAMING_URL`, which must be **https** outside development (checked at
     start-up).
- **Hardened transport.** Redirects are never followed, the answer is capped at 2 MB, and
  failures map to safe codes (`unreachable`, `timeout`, `service_error`, `bad_response`,
  `unhealthy`). Error messages never echo names.
- **Network.** The `api` container sits on a network without outbound access. Reaching the
  service will need a deliberate change: an egress rule, or attaching the service to the
  internal network.

## Service contract (version 1)

The service implements two endpoints. Authentication is an optional bearer token
(`SEMANTIC_NAMING_TOKEN`).

`GET {SEMANTIC_NAMING_URL}/health` returns `200 {"status": "ok"}` when the service is ready.

`POST {SEMANTIC_NAMING_URL}/v1/names`

```json
{
  "contract_version": 1,
  "dialect": "tsql",
  "task": "Propose a short, neutral, descriptive name for each entity. ...",
  "entities": [
    {"ref": "tbl_0001", "kind": "table",  "name": "Customers"},
    {"ref": "col_0003", "kind": "column", "name": "CustomerId"}
  ],
  "usages": [{"column": "col_0003", "object": "tbl_0001"}]
}
```

Response:

```json
{"names": [{"ref": "tbl_0001", "alias": "party"}, {"ref": "col_0003", "alias": "party_key"}]}
```

`ref` is our placeholder and serves as an opaque key. `alias` is the proposed name, without the
category prefix (the tool adds `tbl_`, `col_`, ...). Entities left out of the answer keep their
numbered placeholder. `usages` (which columns appear with which tables) is defined in the
contract but not filled yet.

Check a configured service from the API container:
`docker compose exec api python -m app.cli semantic-check`.

## What remains to build before switching it on

1. **Mapping v2.** Each entry gets an optional `alias`. The output uses `{prefix}_{alias}`
   while the numbered placeholder stays the stable key. Restore and near-miss detection must
   accept both forms, and version 1 mapping files must still load.
2. **Wire it into `/api/anonymize`.** The steps are: build the request, call the service, keep
   only names that pass `validate_aliases`, apply them, and run the leak check. Then decide the
   behaviour when the service fails: either refuse, or fall back to numbered placeholders with
   a visible warning.
3. **Fill `usages`** from the classifier's context (qualifier → table).
4. **Audit.** Record that names were sent to the service, and how many (counts only).
5. **Approval.** Get sign-off from security on the service, the network change and the payload.
6. Set `IMPLEMENTED = True`. The UI then enables the option automatically when the server is
   configured (`/api/config` → `semantic_naming.available`).
