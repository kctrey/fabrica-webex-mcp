---
name: webex-org
description: >-
  Query, report on, and (with confirmation) change Webex organizations you administer
  through the Fabrica Webex MCP server, or help set up and troubleshoot Webex org
  connections. Use for anything about Webex people, licenses, workspaces, devices, Calling
  (locations, queues, numbers, features, announcements, CDR), SCIM directory fields, audit
  events, SIP registrations, org health reports, or setting up the Fabrica Webex plugin;
  also when the user mentions a specific Webex org alias.
---

# Webex org management

Use the `fabrica-webex` MCP tools (`list_orgs`, `webex_request`, `people_with_licenses`, `workspace_inventory`, `license_assignment_by_location`, `calling_feature_audit`, `calling_feature_bulk_update`, `user_registrations`, `inspect_audio`, `list_announcements`, `upload_announcement`, `assign_announcement`, `delete_announcement`, `set_voicemail_greeting`, `list_announcement_slots`). Auth, token refresh, pagination, and 429 retry are handled by the server; never ask the user for tokens or client secrets in chat.

## First-time setup & troubleshooting
- If the `fabrica-webex` MCP tools are **not available** in this session, or `list_orgs` returns `"orgs": []`, or the user asks how to connect/troubleshoot a Webex org: read [references/setup.md](references/setup.md) and walk them through running `fabrica-webex-mcp init` (or `fabrica-webex-mcp doctor`) in their local terminal.
- Never ask the user to paste their Webex Client Secret or tokens into chat; credentials always go into their OS keyring via the local CLI.

## Orgs
Call `list_orgs` at the start of a session (and whenever the org is unclear). Every tool takes `org` (an alias); omitted means the default org. `org="all"` runs a **read** across every org and groups results by alias. Each org has a `type`:

| `type` | What it is | Notes |
|---|---|---|
| `primary` | The user's own org and the default alias. | Assumed when the user names no org. |
| `secondary` | Another org with its own admin login (its own tokens). | Never assumed. Use only when the user names it or clearly refers to it. |
| `managed` | An org reached through another org's token (`via` names the parent); the server adds `orgId` itself. | Never pass `orgId` yourself. Xsi tools don't work on it. Read-only unless the user turned writes on. |

**Wrong-org safety (the main risk here).**
- **Reads:** with no org named, use `primary`. State the org in the answer ("From Acme Corp: ..."). If the request could plausibly mean another org (the user named a company, a person or a domain that isn't the primary's), ask which org rather than guess. When more than one org is registered, always say which org a result came from.
- **Writes:** before the first write in a conversation, confirm the target org in plain words even if it is the primary: "This will change **<org name>** (<type>, alias `<alias>`): <the change>. Proceed?" This is the same yes the Writing section requires, so fold the org into it, not a second prompt. Once the user has confirmed an org for the conversation, further writes and reads on that same org need no repeat of the org confirmation (each destructive or bulk change still follows the Writing rules).
- **Switching:** the moment a write targets a different org than the one last confirmed, or the user changes org mid-conversation, confirm again with the org named. A write to a `secondary` or `managed` org is always confirmed with that org named, even when the primary was confirmed earlier.
- **Never infer a write target from earlier reads:** if the last read was against `customer_a` and the user says "now disable voicemail for Sam", the org is `customer_a` only if that was clearly the topic; otherwise ask.
- **Managed orgs:** some endpoints ignore `orgId` and would act on the parent. Before the first write to a managed org, run a GET of the target object and check that the returned `orgId` matches the managed org's `org_id`; after the write, verify the same way. If a result's `orgId` is the parent's, stop and tell the user.
- Do not use `org="all"` for anything but reads, and say which orgs were included.
- Tokens: a refresh token that goes unused ~90 days expires. If a call fails with a refresh error, tell the user to run `fabrica-webex-mcp add-org <alias> --replace`. If `refresh_token_days_left` in `list_orgs` is under ~14, mention it.

## Reading data (default)
- Prefer curated tools when they fit: `people_with_licenses` (license IDs already resolved to names) and `workspace_inventory` (location names resolved).
- For everything else use `webex_request(method="GET", path=...)`.
  - **Always pass `fields`** (comma list, dotted paths like `owner.type`) and a sensible `max_items`; raw Webex objects are large and IDs are long base64 strings.
  - Results with `"truncated": true` mean more exist. Say so rather than presenting a partial list as complete; raise `max_items` or filter if the user needs everything.
  - Paths are relative to `https://webexapis.com/v1`, except `/identity/...` (SCIM), which the server sends to the host root. Calling responses may wrap the list under another key (`locations`, `queues`, `phoneNumbers`); the server normalizes these to `items` and adds `"collection": "<key>"`.
- Counts: use the length of `items` only if not truncated.

## Auditing or changing a Calling feature across many subjects
**"All users" means people, workspaces AND virtual lines** unless the user says otherwise. Never answer an "everyone with X" question from `/people` alone; that is how workspaces and virtual lines get missed.

Use `calling_feature_audit` (read-only) for any check and `calling_feature_bulk_update` for any change that touches more than a couple of subjects. Do not loop `webex_request` per subject.
- `calling_feature_audit(feature, fields=[...], filter="path == value")`: features `voicemail`, `doNotDisturb`, `callForwarding`, `callRecording`. Output is a header plus array rows, with counts per subject type, the org-level setting, `related_non_defaults`, `not_applicable` and `errors`. Report the counts, the answer, then the exceptions. Say so if `truncated` is true or `warnings` appear (a subject type with no mapped endpoint was **not audited**; never call that "none").
- **Not applicable is normal, not a gap**: a person with no Calling location, a workspace on a "Webex Calling - Workspaces" or "Hot desk only" license (voicemail answers 405) have no such feature. An `errors` entry is a real failure: say it.
- **Always read `related_non_defaults`.** It flags settings outside the fields you asked about that change the outcome (voicemail: `messageStorage.storageType=EXTERNAL`, notifications, fax). It is judged on every subject, not just matches. Mention anything in it that bears on the question.
- **Change flow, no shortcuts**: (1) `calling_feature_bulk_update(dry_run=true)` (the default), (2) show the user the plan: org, feature, change, each target's before/after, warnings, related flags, `writable`, (3) wait for an explicit yes, (4) repeat the call with the SAME arguments plus `dry_run=false`, `plan_id` from the plan and `allow_write=true`. The server refuses if the state or arguments changed since the plan; re-plan and ask again, do not retry blindly. A single org only. `canary_first` (default) writes and verifies one target before the rest; if it fails, stop and tell the user. Report the results table (before/after/verified/error) and any `side_effects`.
- `targets` takes names, emails, extensions or ids; `"org"` targets the org-level setting (the full body is sent back with only your key changed); `"from_audit"` reuses the audit `filter`/`subjects`/`location`.
- A partial PUT is known to work for people voicemail. For workspaces and virtual lines it is unverified (the plan warns); the canary is the test.
- A new feature is one row in `calling_features.FEATURES`; verify each path against the live org first, because a wrong path is a 404 "No static resource" (the audit reports that as an error, never as not applicable).

**Voicemail lesson (learned the hard way).** "Voicemail to email" is not only `emailCopyOfMessage.enabled`. `messageStorage.storageType=EXTERNAL` delivers voicemail to email even with the copy setting off. In one org turning off the org-level `voiceMessageForwardingEnabled` (`/telephony/config/voicemail/settings`) switched a user's EXTERNAL storage to INTERNAL by itself. So an audit for voicemail-to-email checks the copy flag, `storageType`, and the org-level setting, and a change to one should be re-audited for the others. Workspaces need a Professional license for voicemail; Workspaces (common area) and Hot desk only workspaces return 405.

## Detailed domain guides (read before acting)
- **Devices (phones, ATAs, video devices, line keys, MPP vs PhoneOS, xAPI):** Read [references/devices.md](references/devices.md) before querying or modifying devices. Key guardrail: a device has separate `callingDeviceId` (`telephony` paths) and `webexDeviceId` (`/deviceConfigurations`, `/xapi/*`) — **never pass `id` to a telephony path**.
- **SCIM 2 directory fields (Alternate Number 1/2, contact details):** Read [references/scim.md](references/scim.md) before any `/identity/scim/...` call. Key guardrail: **never use `"op": "replace"` on `phoneNumbers`** (it wipes every other number); use bare UUIDs decoded from base64 IDs.
- **Audio & announcements (voicemail greetings, queue/auto-attendant prompts, hold music):** Read [references/audio-announcements.md](references/audio-announcements.md) before uploading or assigning audio. Key guardrail: **repository links cannot be removed via the API** (only replaced or released by deleting the feature) — never attach test audio to a live queue or auto attendant, and always run `assign_announcement(dry_run=true)` first.

## Writing (POST/PUT/PATCH/DELETE)
1. Describe the exact change (**org name and type**, endpoint, body, what it affects) and get the user's explicit yes in chat first. Never batch destructive changes under one yes without listing them.
2. Call `webex_request` with `allow_write=true`. The server also refuses unless the org is marked writable (`fabrica-webex-mcp set-writable <alias> on`, run by the user). Never try to bypass this.
3. Writes cannot use `org="all"`.
4. Verify afterward with a GET and report the result.
These are real orgs: prefer one item first, then the rest.

## Endpoint cheat sheet (verified against a live org unless marked *)
| Need | Path | Useful `fields` |
|---|---|---|
| License totals/usage | `/licenses` | `name,totalUnits,consumedUnits` |
| People | `/people` (`max` up to 1000; filters `email`, `displayName`) | `displayName,emails,status,licenses,roles` |
| Workspaces | `/workspaces`, `/workspaceLocations` | `displayName,type,calling,workspaceLocationId` |
| Devices | `/devices` (filters `locationId`, `personId`, `workspaceId`, `product`, `type`...); see [references/devices.md](references/devices.md) | `displayName,product,type,managedBy,software,connectionStatus,callingDeviceId,webexDeviceId` |
| Calling locations | `/telephony/config/locations` | `id,name` |
| Call queues | `/telephony/config/queues` | `id,name,locationName` |
| Numbers | `/telephony/config/numbers` | `phoneNumber,state,owner.type` |
| Announcement repository | `/telephony/config/announcements` (org level), `?locationId=` for a location's own, `/announcements/usage` for limits | `id,name,fileName,level` |
| Person voicemail settings | `/people/{id}/features/voicemail` (`sendUnansweredCalls.numberOfRings`, greeting state) | |
| Workspace / virtual line voicemail | `/telephony/config/workspaces/{id}/voicemail`, `/telephony/config/virtualLines/{id}/voicemail` (workspace needs a Professional license, else 405) | |
| Org voicemail settings | `/telephony/config/voicemail/settings` (`voiceMessageForwardingEnabled`) | |
| Admin/audit events | `/adminAudit/events`* (needs `orgId`, `from`, `to`) | |
| Org events | `/events` | `resource,type,created` |
| CDR | `https://analytics.webexapis.com/v1/cdr_feed` (full URL, different host) | |
| Me / org id | `/people/me` | `orgId,emails` |
| SCIM user (alternate numbers etc.) | `/identity/scim/{orgUUID}/v2/Users/{userUUID}`; see [references/scim.md](references/scim.md) | `phoneNumbers` |

Other Calling config follows the same pattern (`/telephony/config/huntGroups`, `autoAttendants`, `virtualLines`, ...)*; check developer.webex.com if a path 404s rather than guessing repeatedly.

## Gotchas
- **CDR**: window must start more than ~5 minutes ago and within ~30 days, and each request covers a limited span (about 12 hours)*; an empty `items` for a recent window is normal. Loop over windows for longer ranges, using `fields` to keep output small.
- IDs in `licenses` arrays are opaque base64; resolve through `/licenses` (the curated tool does this).
- The token acts as the admin who logged in: actions are attributed to them and limited by their roles. Compliance scopes need the Compliance Officer role. A 403 usually means a missing role or an unregistered scope, not a bad path.
- Meetings and analytics APIs may need extra parameters (`hostEmail`, `from`/`to`)*.
- **People lookups**: `/people?displayName=` matches the *start* of the name and needs 3+ characters; `email=` is exact. Put filters in the `path` (`/people?email=a%40b.com`). A name the user gives may differ from the directory ("James" may be "Jimmy"): say which person you matched. `/telephony/config/people` is not a valid path.
- Writes that return `204` have no body: always GET the object back and report what you read.
- Rate limits are handled automatically; if a long loop is slow, that is Retry-After, not a hang.

## Report recipes
**Org health snapshot** (read-only, all orgs unless told otherwise):
1. `list_orgs`, then per org: `/licenses` (flag any with `consumedUnits/totalUnits` > 90% or unused > 50%).
2. `people_with_licenses`: count people, and list those with no paid license or status `unknown`.
3. `workspace_inventory`: counts by type and location; flag workspaces without calling.
4. `/devices`: count by `connectionStatus`; list the disconnected ones.
5. `/telephony/config/numbers`: counts by `state` and `owner.type`; flag unassigned numbers.
Present a short summary table per org, then only the exceptions. Offer a follow-up rather than dumping every row.

**License utilization**: `/licenses` sorted by percent consumed, per org.

**Who has X license**: `people_with_licenses`, filter by license name client-side.

**User registrations** (live SIP registrations: which phones/clients are registered, MAC, public/private IP, expiry). Use the `user_registrations` tool; this data is only visible through Xsi-Actions, not the REST APIs, so `webex_request` cannot answer it. Pass `entries` as comma-separated **names or emails**: a name can be a user, a workspace or a virtual line (all three work), and the result labels which it was. If a name matches more than one thing the entry's `error` lists the candidates; ask the user which, or retry with an email or fuller name. Each entry succeeds or fails on its own, and a 404 means the subject is not a Webex Calling user. Present one row per registration (type, model/version, MAC, public IP, private IP, expiry) under each subject, and say so when a subject has none (offline). Needs `spark-admin:xsi`, which Cisco must enable per org, so it may be unavailable: the login only requests it with `add-org <alias> --replace --with-xsi`, so a 401/403 from this tool usually means the org was registered without it, not a bad name. Xsi-Events (live subscriptions) is deliberately not supported. Registration output is a point-in-time snapshot.

**License assignment by location** (read-only; per org). Counts Webex Calling Professional, Workspace (Common Area) and Outbound Calling Plan (OCP) licenses at every Calling location, plus how many of the OCPs belong to Virtual Lines.
Use the `license_assignment_by_location` tool: it does the whole scan server-side and returns per-location counts, totals and `warnings` (users without a location, OCP lookups that were not applicable, workspaces with no recognised calling license). Pass `location="<name>"` to also get the licensed people/workspaces/virtual lines at one location (drill-down), and `include_ocp=false` for a fast Professional/Workspace-only report on a large org (OCP is one lookup per licensed item). Present one table per org with the Totals row, then only the warnings; `virtual_lines` is a breakout of `ocp`, not additional to it. If the tool is unavailable on an older server, follow [references/license-report-fallback.md](references/license-report-fallback.md).

Keep user-facing output concise: tables for lists, a sentence for the takeaway, and the org alias on every table.
