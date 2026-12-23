# Webex Devices (phones, ATAs, video devices)

References: [Device Developers Guide](https://developer.webex.com/devices/docs/device-developers-guide),
[Calling Device ID Guide](https://developer.webex.com/devices/docs/calling-device-id-guide). Configuration keys and
xAPI commands are listed in the Cisco Collaboration Endpoint Software API Reference Guide.

## Finding devices
`GET /devices` is the inventory for everything (phones, video devices, ATAs, customer-managed SIP endpoints,
accessories). Filter in the path: `locationId` (verified), `personId`, `workspaceId`, `displayName` and `product`
(substring match), `type`, `connectionStatus`, `mac`, `serial`, `tag`*.
Always request at least:
`fields=displayName,product,type,managedBy,software,connectionStatus,id,callingDeviceId,webexDeviceId,personId,workspaceId`.
- `type: accessory` (KEM, headset, desk camera) has a `PERIPHERAL` id. It is not a line target: a KEM's keys are
  configured through its parent phone's layout.
- A person's or workspace's devices: `/telephony/config/people/{id}/devices`*, `/telephony/config/workspaces/{id}/devices`*;
  a virtual line's: `/telephony/config/virtualLines/{id}/devices` (verified; includes devices in other locations).

## Device IDs: pick the right one every time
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

## Classify every device before acting
**Who manages it** (`managedBy`): `CISCO`, `CUSTOMER` or `PARTNER`. Only Cisco-managed devices support configuration
(settings, layout, deviceConfigurations). Customer- and partner-managed devices (Algo, CyberData, Axis, generic SIP,
fax gateways) support line/member assignment and little else.

**Platform** (from `software`):

| `software` | Platform | Examples seen |
|---|---|---|
| starts with `PHONEOS` | PhoneOS | 9851, 9861, 8875 |
| contains `MPP` | MPP | 68xx, 78xx, 88xx, Cisco 191 ATA |
| RoomOS (`type` other than `phone`/`accessory`)* | RoomOS | video devices (unverified live) |
| `unknown` or anything else | Neither | Poly/Polycom, VG400, or a phone that has never connected. Fall back on `product`, say so, and treat config APIs as unverified |

Capabilities by class (use `callingDeviceId` / `webexDeviceId` as shown above):

| Area | MPP | PhoneOS | RoomOS* | Customer/partner-managed |
|---|---|---|---|---|
| Lines (members) | yes | yes | yes* | yes |
| Line key layout | yes | yes | no* | no |
| Device settings | `/telephony/config/devices/{id}/settings` | `/deviceConfigurations` | `/deviceConfigurations` | no |
| xAPI status/commands | no | when `permissions` contains `xapi`* | when `permissions` contains `xapi`* | no |

## The three areas of a device request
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

## Applying changes to the phone
Changes to members, layout or settings reach an MPP at its next resync (within 24 hours).
`POST /telephony/config/devices/{callingDeviceId}/actions/applyChanges/invoke` (204, verified on MPP and PhoneOS)
pushes them now. In the change confirmation, ask whether to apply immediately or let devices pick the change up
within 24 hours. Fold this into the same yes; don't ask a second time. Only apply to devices whose change succeeded.

## Doing many devices
Follow the Writing rules: one device first (read back to verify), then the rest in parallel. Report a table:
device, model/platform, what changed (e.g. "line 3"), verified, error. Failures are not retried blindly.

## xAPI (video devices, some PhoneOS)*
`GET /xapi/status?name=<key>&deviceId={webexDeviceId}` reads status (wildcards allowed);
`POST /xapi/command/{Command.Key}` with `{"deviceId":..., "arguments":{...}}` runs a command. Commands are writes,
some disruptive (reboot, dial, standby): confirm like any write. Needs the `spark:xapi_statuses` /
`spark:xapi_commands` scopes, which the org's login may not include; a 403 most likely means a missing scope.
