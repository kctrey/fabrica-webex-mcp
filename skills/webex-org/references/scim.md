# Directory fields through SCIM (alternate numbers and other contact details)

Some user directory fields, such as Control Hub's **Alternate Number 1/2**, can only be set through SCIM 2, not `/people`.
Use `webex_request` with path `/identity/scim/{orgUUID}/v2/Users[/{userUUID}]` (verified against a live org).

- **IDs are bare UUIDs, not base64.** `orgUUID` = the UUID at the end of the base64-decoded `org_id` from
  `list_orgs`; `userUUID` = the UUID at the end of the decoded `/people` id (`.../PEOPLE/<uuid>`).
- **Scopes:** reading needs `identity:people_read`, writing needs `identity:people_rw` (both must be on the Integration
  and in `scopes.txt`). A 403 usually means the scope is missing.
- **Read one user:** `GET .../Users/{userUUID}` with `fields=phoneNumbers` (or whatever you need).
- **Search:** `GET .../Users` with `query={"filter": "...", "attributes": "id,displayName,phoneNumbers", "count": 100}`.
  Results come back under `data.Resources` (no `items`, no automatic paging: use `startIndex`/`count` and compare
  `totalResults`). Put `id` in `attributes` or it is left out. Don't pass `fields` on a search. Filters that work:
  `displayName eq "Alex Rivera"`, `userName eq "a@b.com"`, `phoneNumbers[type eq "alternate1"]`.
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
