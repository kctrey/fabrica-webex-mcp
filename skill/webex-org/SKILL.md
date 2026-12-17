---
name: webex-org
description: Query, report on, and (with confirmation) change the user's Webex demo orgs through the `fabrica-webex` MCP server. Use for anything about Webex people, licenses, workspaces, devices, Calling (locations, queues, numbers, CDR), audit events, or org health reports; also when the user mentions a specific Webex org alias.
---

# Webex org management

Use the `fabrica-webex` MCP tools (`webex_request`, `list_orgs`, `people_with_licenses`, `workspace_inventory`, `license_assignment_by_location`, `user_registrations`, `calling_feature_audit`, `calling_feature_bulk_update`). Auth, token refresh, pagination, and 429 retry are handled by the server; never ask the user for tokens.

## Orgs
Call `list_orgs` at the start of a session (and whenever the org is unclear). Every tool takes `org` (an alias); omitted means the default org. `org="all"` runs a **read** across every org and groups results by alias. Each org has a `type`:

| `type` | What it is | Notes |
|---|---|---|
| `primary` | The user's own org and the default alias. | Assumed when the user names no org. |
| `secondary` | Another org with its own admin login (its own tokens). | Never assumed. Use only when the user names it or clearly refers to it. |
| `managed` | An org reached through another org's token (`via` names the parent); the server adds `orgId` itself. | Never pass `orgId` yourself. Xsi tools don't work on it. Read-only unless the user turned writes on. |

**Wrong-org safety (the main risk here).**
- **Reads:** with no org named, use `primary`. State the org in the answer ("From KC Amalgamated: ..."). If the request could plausibly mean another org (the user named a company, a person or a domain that isn't the primary's), ask which org rather than guess. When more than one org is registered, always say which org a result came from.
- **Writes:** before the first write in a conversation, confirm the target org in plain words even if it is the primary: "This will change **<org name>** (<type>, alias `<alias>`): <the change>. Proceed?" This is the same yes the Writing section requires, so fold the org into it, not a second prompt. Once the user has confirmed an org for the conversation, further writes and reads on that same org need no repeat of the org confirmation (each destructive or bulk change still follows the Writing rules).
- **Switching:** the moment a write targets a different org than the one last confirmed, or the user changes org mid-conversation, confirm again with the org named. A write to a `secondary` or `managed` org is always confirmed with that org named, even when the primary was confirmed earlier.
- **Never infer a write target from earlier reads:** if the last read was against `omfs` and the user says "now disable voicemail for Sam", the org is `omfs` only if that was clearly the topic; otherwise ask.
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

## Devices (phones, ATAs, video devices)

References: [Device Developers Guide](https://developer.webex.com/devices/docs/device-developers-guide),
[Calling Device ID Guide](https://developer.webex.com/devices/docs/calling-device-id-guide). Configuration keys and
xAPI commands are listed in the Cisco Collaboration Endpoint Software API Reference Guide.

### Finding devices
`GET /devices` is the inventory for everything (phones, video devices, ATAs, customer-managed SIP endpoints,
accessories). Filter in the path: `locationId` (verified), `personId`, `workspaceId`, `displayName` and `product`
(substring match), `type`, `connectionStatus`, `mac`, `serial`, `tag`*.
Always request at least:
`fields=displayName,product,type,managedBy,software,connectionStatus,id,callingDeviceId,webexDeviceId,personId,workspaceId`.
- `type: accessory` (KEM, headset, desk camera) has a `PERIPHERAL` id. It is not a line target: a KEM's keys are
  configured through its parent phone's layout.
- A person's or workspace's devices: `/telephony/config/people/{id}/devices`*, `/telephony/config/workspaces/{id}/devices`*;
  a virtual line's: `/telephony/config/virtualLines/{id}/devices` (verified; includes devices in other locations).

### Device IDs: pick the right one every time
A device can have up to three IDs. The base64 decodes to `.../DEVICE/...`, `.../CALLING_DEVICE/...` or `.../PERIPHERAL/...`.

| Field from `/devices` | Type | Use it for |
|---|---|---|
| `callingDeviceId` | CALLING_DEVICE | Every path with `telephony` in it: members, layout, settings, applyChanges |
| `webexDeviceId` | DEVICE | `/deviceConfigurations`, `/xapi/*` |
| `id` | either one | `/devices/{id}` only (that endpoint accepts either type). **Never pass `id` to a telephony path.** |

- PhoneOS phones onboarded by activation code have `id` = DEVICE, so `id` on a telephony path returns
  **404 error 27123 "Group access device not found"**. That error means the wrong ID type, not a missing device.
- Customer/partner-managed devices have only `callingDeviceId`. MPP phones have `webexDeviceId` only when Webex Aware.
- IDs change over a device's life: an activation-code MPP gets a temporary `callingDeviceId` that is replaced when it
  activates; activation-code PhoneOS/RoomOS have no `callingDeviceId` until they activate; a factory reset issues a
  new DEVICE id. Re-read IDs from `/devices` for each task; never reuse IDs from an earlier conversation.

### Classify every device before acting
**Who manages it** (`managedBy`): `CISCO`, `CUSTOMER` or `PARTNER`. Only Cisco-managed devices support configuration
(settings, layout, deviceConfigurations). Customer- and partner-managed devices (Algo, CyberData, Axis, generic SIP,
fax gateways) support line/member assignment and little else.

**Platform** (from `software`):

| `software` | Platform | Examples seen |
|---|---|---|
| starts with `PHONEOS` | PhoneOS | 9851, 9861, 8875 |
| contains `MPP` | MPP | 68xx, 78xx, 88xx, Cisco 191 ATA |
| RoomOS (`type` other than `phone`/`accessory`)* | RoomOS | video devices; none in `kc_amalgamated` yet |
| `unknown` or anything else | Neither | Poly/Polycom, VG400, or a phone that has never connected. Fall back on `product`, say so, and treat config APIs as unverified |

Capabilities by class (use `callingDeviceId` / `webexDeviceId` as shown above):

| Area | MPP | PhoneOS | RoomOS* | Customer/partner-managed |
|---|---|---|---|---|
| Lines (members) | yes | yes | yes* | yes |
| Line key layout | yes | yes | no* | no |
| Device settings | `/telephony/config/devices/{id}/settings` | `/deviceConfigurations` | `/deviceConfigurations` | no |
| xAPI status/commands | no | when `permissions` contains `xapi`* | when `permissions` contains `xapi`* | no |

### The three areas of a device request
User requests about a device touch one or more of these. Name which ones before acting.

**1. Lines (the API calls them "members")**
- `GET /telephony/config/devices/{callingDeviceId}/members` returns `model`, `maxLineCount` and `members[]`
  (`port`, `lineType` PRIMARY or SHARED_CALL_APPEARANCE, `lineWeight`, `memberType` PEOPLE/PLACE/VIRTUAL_LINE,
  `lineLabel`, `location`). Don't pass `fields` here: the response is wrapped and comes back empty.
- `PUT` on the same path **replaces the whole list**. Send back every existing member (`id`, `port`, `primaryOwner`,
  `lineType`, `lineWeight`, `hotlineEnabled`, `allowCallDeclineEnabled`, and `lineLabel` when set) plus your change.
  A member left out is removed.
- Next free port = the highest `port` + its `lineWeight` (a member with `lineWeight` 2 takes two keys). Check it
  against `maxLineCount` (an ATA has 2).
- Members from other Calling locations are allowed.
- "Device does not support virtual profile" (400): the device belongs to a workspace on the
  **Webex Calling - Workspaces** (common area) license, which can't carry shared or virtual lines; Professional can.
  Not retryable. Report it with the license.
- "Add to all devices": filter out paging speakers, strobes, door stations, panic buttons, fax and full ATAs. List what
  you excluded and why, and let the user add any back.
- Hot-desk workspaces (`hotdeskingStatus: on`) show their own lines only while nobody is signed in. Say so.

**2. Device configuration (the main MPP vs PhoneOS split)**
- **MPP**: `GET`/`PUT /telephony/config/devices/{callingDeviceId}/settings` (verified GET). The body is
  `customizations.mpp{...}` (backlight, VLAN, softkeys, PSKs, volumes, codecs...) plus `customEnabled`; `false`
  means the device inherits location/org settings. To change one setting, GET, edit that key, PUT the whole object
  back, then GET and diff.
- **PhoneOS and RoomOS**: `GET /deviceConfigurations?deviceId={webexDeviceId}&key=<pattern>` (verified on PhoneOS).
  Keys support wildcards (`Phone.*`) and ranges (`X[1..3]`). PhoneOS keys are `Phone.*`, `User.*` etc., not RoomOS's
  `Audio.*`/`Video.*`. **A pattern that matches nothing returns 204 with no body: that means "no such key", not an
  error.** Each key has `value`, `source` and `sources.default`/`sources.configured` (`value`,
  `editability.isEditable`, `reason`) and `valueSpace` (enum/min/max/pattern). Check `isEditable` and `valueSpace`
  before proposing a change; `CONFIG_MANAGED_BY_DIFFERENT_AUTHORITY` means someone else owns it.
- **Keys differ by model and firmware**, even within PhoneOS: a 9861 has `User.AudioVolume.BluetoothVolume`, a 9851
  does not. Before planning a change on several devices, read the key on each one (a 204 means that device lacks it)
  and tell the user which devices can't take the change, rather than assuming one model's keys apply to another.
- Changes are a JSON Patch (verified on 9861 and 9851): `webex_request(method="PATCH", path="/deviceConfigurations",
  query={"deviceId": <webexDeviceId>}, body=[{"op":"replace","path":"<key>/sources/configured/value","value":...}],
  content_type="application/json-patch+json", allow_write=true, max_chars=300)`. Several keys can go in one list
  and are applied together. `content_type` is required by the API; the tool rejects non-JSON media types.
- **The PATCH response is the device's entire configuration** (hundreds of keys), not just what changed: pass a
  small `max_chars` and ignore the body beyond `status: 200`. Verify with a follow-up GET of only the changed keys
  (`key=` exact or wildcard) and check each one's `value` and `source: configured`.
- `"op":"remove"` (no `value`) reverts a key to its **factory default**, not to its previous value. Before changing
  a key that already has `source: configured`, record that value; to undo, `replace` it back. Use `remove` only for
  keys that were on `default` before.

**3. Line key layout**
- `GET /telephony/config/devices/{callingDeviceId}/layout` (verified on MPP and PhoneOS). `layoutMode: DEFAULT`
  with no key list means members fill keys in port order. A CUSTOM layout returns `lineKeys[]` (`lineKeyIndex`,
  `lineKeyType`, e.g. PRIMARY_LINE, SHARED_LINE, MONITOR, SPEED_DIAL, OPEN) and KEM keys*.
- `PUT` replaces the whole layout*. Changing members does not rewrite a CUSTOM layout, so a new line may get no key.
  After any members change, read the layout and tell the user if it is CUSTOM.

### Applying changes to the phone
Changes to members, layout or settings reach an MPP at its next resync (within 24 hours).
`POST /telephony/config/devices/{callingDeviceId}/actions/applyChanges/invoke` (204, verified on MPP and PhoneOS)
pushes them now. In the change confirmation, ask whether to apply immediately or let devices pick the change up
within 24 hours. Fold this into the same yes; don't ask a second time. Only apply to devices whose change succeeded.

### Doing many devices
Follow the Writing rules: one device first (read back to verify), then the rest in parallel. Report a table:
device, model/platform, what changed (e.g. "line 3"), verified, error. Failures are not retried blindly.

### xAPI (video devices, some PhoneOS)*
`GET /xapi/status?name=<key>&deviceId={webexDeviceId}` reads status (wildcards allowed);
`POST /xapi/command/{Command.Key}` with `{"deviceId":..., "arguments":{...}}` runs a command. Commands are writes,
some disruptive (reboot, dial, standby): confirm like any write. Needs the `spark:xapi_statuses` /
`spark:xapi_commands` scopes, which the org's login may not include; a 403 most likely means a missing scope.

## Directory fields through SCIM (alternate numbers and other contact details)
Some user directory fields, such as Control Hub's **Alternate Number 1/2**, can only be set through SCIM 2, not `/people`.
Use `webex_request` with path `/identity/scim/{orgUUID}/v2/Users[/{userUUID}]` (verified on `kc_amalgamated`).
- **IDs are bare UUIDs, not base64.** `orgUUID` = the UUID at the end of the base64-decoded `org_id` from
  `list_orgs`; `userUUID` = the UUID at the end of the decoded `/people` id (`.../PEOPLE/<uuid>`).
- **Scopes:** reading needs `identity:people_read`, writing needs `identity:people_rw` (both must be on the Integration
  and in `scopes.txt`). A 403 usually means the scope is missing.
- **Read one user:** `GET .../Users/{userUUID}` with `fields=phoneNumbers` (or whatever you need).
- **Search:** `GET .../Users` with `query={"filter": "...", "attributes": "id,displayName,phoneNumbers", "count": 100}`.
  Results come back under `data.Resources` (no `items`, no automatic paging: use `startIndex`/`count` and compare
  `totalResults`). Put `id` in `attributes` or it is left out. Don't pass `fields` on a search. Filters that work:
  `displayName eq "Jimmy Carr"`, `userName eq "a@b.com"`, `phoneNumbers[type eq "alternate1"]`.
- **Phone number types** (`phoneNumbers[].type`): `work`, `work_extension`, `mobile`, `alternate1` (= Alternate
  Number 1, verified), `alternate2` (= Alternate Number 2*). `work`/`work_extension` reflect Webex Calling
  assignments; change those through Calling, not SCIM.
- **Add an alternate number** (verified; appends, other numbers untouched):
  ```json
  PATCH /identity/scim/{orgUUID}/v2/Users/{userUUID}
  {"schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
   "Operations": [{"op": "add", "path": "phoneNumbers",
                   "value": [{"type": "alternate1", "value": "+16205550100"}]}]}
  ```
  The response is the full updated user (200). Two numbers can go in one `value` list.
- **Never `"op": "replace"` with `"path": "phoneNumbers"`**: it replaces the whole list and deletes every number not sent.
  To change an existing alternate, first check whether the user already has one (some do, with junk values): adding
  a second `alternate1` is not a clean change. Replace it with two operations in one PATCH (verified; other numbers
  untouched, also clears duplicate alternate1 entries):
  `{"op": "remove", "path": "phoneNumbers[type eq \"alternate1\"]"}` then the `add` above. Read the user back.
- A single-user GET ignores `attributes` and returns the whole record; use `fields` to trim it.
- Bulk changes follow the Writing rules: show the user list with before/after alternates, one user first, verify, then
  the rest; report a table. `/people` shows the new number too (`phoneNumbers` type `alternate1`).
- Managed orgs*: the org is named by the UUID in the path, but the server still adds `orgId` to the query. Untested:
  read a user first and check `meta.organizationId` before any write.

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
| Devices | `/devices` (filters `locationId`, `personId`, `workspaceId`, `product`, `type`...); see Devices | `displayName,product,type,managedBy,software,connectionStatus,callingDeviceId,webexDeviceId` |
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
| SCIM user (alternate numbers etc.) | `/identity/scim/{orgUUID}/v2/Users/{userUUID}`; see Directory fields through SCIM | `phoneNumbers` |

Other Calling config follows the same pattern (`/telephony/config/huntGroups`, `autoAttendants`, `virtualLines`, ...)*; check developer.webex.com if a path 404s rather than guessing repeatedly.

## Gotchas
- **CDR**: window must start more than ~5 minutes ago and within ~30 days, and each request covers a limited span (about 12 hours)*; an empty `items` for a recent window is normal. Loop over windows for longer ranges, using `fields` to keep output small.
- IDs in `licenses` arrays are opaque base64; resolve through `/licenses` (the curated tool does this).
- The token acts as the admin who logged in: actions are attributed to them and limited by their roles. Compliance scopes need the Compliance Officer role. A 403 usually means a missing role or an unregistered scope, not a bad path.
- Meetings and analytics APIs may need extra parameters (`hostEmail`, `from`/`to`)*.
- **People lookups**: `/people?displayName=` matches the *start* of the name and needs 3+ characters; `email=` is exact. Put filters in the `path` (`/people?email=a%40b.com`). A name the user gives may differ from the directory ("James" may be "Jimmy"): say which person you matched. `/telephony/config/people` is not a valid path.
- Writes that return `204` have no body: always GET the object back and report what you read.
- Rate limits are handled automatically; if a long loop is slow, that is Retry-After, not a hang.

## Audio and announcements (greetings, prompts, hold music)
Uploads are common (voicemail greetings, queue and auto attendant prompts). Keep the *audio source* separate from
the Webex work: the server never generates or converts audio, so this works with any way of producing a WAV.

**Tools** (all writes need `allow_write=true` and a writable org, after the usual described-change-and-yes):
`inspect_audio` (check a WAV first, read-only), `list_announcements` (add `include_references=true` for usage
counts), `upload_announcement`, `assign_announcement` (`dry_run=true` previews the exact request), `delete_announcement`,
`set_voicemail_greeting`, `list_announcement_slots`. `webex_request` also accepts `file_path`/`form` for any other
multipart endpoint.

**Which place does the audio go?**
| Goal | Do this |
|---|---|
| Voicemail greeting for one person | `set_voicemail_greeting` (entity-level upload; no repository entry) |
| Greeting/prompt for a call queue or auto attendant | `upload_announcement` (repository), then `assign_announcement` to the slot |
| Prompt shared by several features, or one location only | Upload once at org level (or with `location`), assign it to each feature |
| Anything else (hunt group, call park, ...) | Same two steps if its GET shows `greeting` plus `audioAnnouncementFile(s)`; check with a `GET` and `dry_run`; tell the user the slot is unverified |

Webex rejects direct uploads to a queue or auto attendant (404). Features reference repository files by ID with
`greeting: "CUSTOM"`; a queue slot takes a list (up to 4, played in order), an auto attendant menu takes one file.
Slots: queue `welcome, comfort, moh, moh_alternate, whisper, comfort_bypass, overflow`; auto attendant
`business_hours, after_hours` (run `list_announcement_slots` for the current table).

**Workflow**
1. Get a WAV from whatever the user has (see below). Run `inspect_audio`; relay any warnings. Mono 8 kHz 16-bit PCM is the safe choice for phone audio; the org's per-file limit comes from `/announcements/usage`.
2. Say what will happen (org, feature, slot, files) and wait for a yes. `upload_announcement` needs a `name` (Webex requires it).
3. `assign_announcement` with `dry_run=true` first for anything on a live feature, then for real. It returns `before` (keep it to undo) and `after`; trust `verified` and the warnings, not the 204.
4. Tell the user what was set and ask them to place a test call; only they can hear it.

**Rules learned the hard way**
- **Links cannot be removed through the API.** Setting a slot back to DEFAULT keeps the stored file links; an empty list or null does nothing. They are only replaced by assigning other files, or released by deleting the feature. So never attach test or demo files to a live queue or auto attendant: build a throwaway one, test, delete it.
- A file with references cannot be deleted (error 6575). `delete_announcement` checks first and explains; never delete without the user naming the file.
- A slot that is `enabled: false` (or overflow with `playOverflowGreetingEnabled: false`) will not play even when CUSTOM; the tool warns, tell the user.
- Before changing any existing feature by hand, save its current settings and diff afterwards; do not restore from a copy taken after you changed it.
- Location files and org files can be mixed in one queue list. A location file is only valid for features in that location.

**Making a WAV without any outside service**
- Windows (built in, no install):
  ```powershell
  Add-Type -AssemblyName System.Speech
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(8000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
  $s.SetOutputToWaveFile("greeting.wav", $fmt); $s.Speak("Your text here"); $s.Dispose()
  ```
- macOS: `say -o greeting.aiff "Your text"` then `afconvert -f WAVE -d LEI16@8000 -c 1 greeting.aiff greeting.wav` (not tested here).
- Any recording or a TTS service the user already has (e.g. ElevenLabs via its REST API, a PBX prompt library): ask for the WAV, or generate it with whatever key they have set in the environment. Never ask for the key in chat; if it is not in the environment, tell them how to set it.
- If the file is MP3 or another format, convert it first (`ffmpeg -i in.mp3 -ac 1 -ar 8000 out.wav` if ffmpeg exists); `inspect_audio` will say when a file is not WAV.
- Optional hardening for shared machines: set `WEBEX_MCP_UPLOAD_DIR` to restrict uploads to one folder.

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
Use the `license_assignment_by_location` tool: it does the whole scan server-side and returns per-location counts, totals and `warnings` (users without a location, OCP lookups that were not applicable, workspaces with no recognised calling license). Pass `location="<name>"` to also get the licensed people/workspaces/virtual lines at one location (drill-down), and `include_ocp=false` for a fast Professional/Workspace-only report on a large org (OCP is one lookup per licensed item). Present one table per org with the Totals row, then only the warnings; `virtual_lines` is a breakout of `ocp`, not additional to it.
If the tool is not available (older server), assemble it by hand; no single endpoint answers this:
1. `/licenses` (`fields=id,name`): store the IDs named `Webex Calling - Professional` and `Webex Calling - Workspaces`. People/Workspaces list licenses as bare IDs, so this is the only way to interpret them. Any ID not in these two is not a calling license.
2. `/locations` (`fields=id,name`): location ID to name. These are Locations, not `/workspaceLocations`.
3. People: `/people?callingData=true` (`fields=id,displayName,licenses,locationId`, `max_items` high). `callingData=true` is what fills `locationId`. Keep users whose `licenses` contains a calling license ID. Use this org-wide call; per-location people queries drop the `licenses` field.
4. Workspaces: `/workspaces` with `fields=id,displayName,locationId,calling` (the licenses are at `calling.webexCalling.licenses`, not top level, and only present for Calling workspaces). A workspace can hold either Professional or Workspace license, so check which ID it carries; don't assume. If none of the calling workspaces match a known license ID, say so rather than reporting zero.
5. Virtual Lines: `/telephony/config/virtualLines`. They hold no calling license but can consume an OCP, so leave them out and OCP comes up short. The response is under `data.virtualLines` (the `fields` filter does not apply; omit it), each with `location.name` inline and `billingPlan` (e.g. `BCOCP1`) present when an OCP is assigned. Treat a line with `billingPlan` as having an OCP.
6. OCP for People and Workspaces: there is no bulk form. For each licensed item, `GET /telephony/config/people/{personId}/outboundBillingPlan` or `/telephony/config/workspaces/{workspaceId}/outboundBillingPlan` and read `enabled`. Only ask about items that already hold a calling license. An error (item not in a Cisco Calling Plan location) means "not applicable", not zero; report it separately. If the org has more than ~50 licensed items, tell the user this is one call each, and offer a licenses-only report (Professional/Workspace exact, OCP omitted) first. Calls in one response can be issued in parallel.
7. Count by location name. Every location starts at zero so empty ones still appear; items with no `locationId` go under "No Location". Report per location: Professional, Workspace, OCP, and Virtual Line OCPs (a breakout of OCP, not additional to it).
Output: one table per org with a Totals row, sorted by location name; mention items needing attention (users with no location, N/A OCP lookups). Offer drill-down (the licensed users/workspaces behind any location row) rather than listing everyone. This is a point-in-time snapshot; say so if reusing it for later follow-ups.

Keep user-facing output concise: tables for lists, a sentence for the takeaway, and the org alias on every table.
