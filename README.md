# fabrica-webex-mcp

A local [MCP](https://modelcontextprotocol.io) server and cross-platform AI agent plugin (Antigravity, Claude Code,
VS Code / GitHub Copilot, Cursor, OpenAI Codex, Gemini CLI, and any MCP client) that lets an AI assistant query,
report on, and (with confirmation) change Webex orgs you administer.

- Runs locally on your machine over stdio. No hosted service; your tokens never leave your OS keyring.
- Multi-org: register several orgs under aliases and read across all of them (`org="all"`).
- Read-only by default. Writes need `allow_write=true` on the call **and** the org marked writable by you.
- Auth, token refresh, pagination and 429 retry are handled for you.

## Tools

| Tool | Does |
|---|---|
| `list_orgs` | Registered orgs, default, write permission, refresh-token age |
| `webex_request` | Any Webex REST call (`webexapis.com`, plus the CDR analytics host), with field filtering and size caps |
| `people_with_licenses` | People with license IDs resolved to names |
| `workspace_inventory` | Workspaces with location names and calling type |
| `license_assignment_by_location` | Webex Calling Professional / Workspace / Outbound Calling Plan counts per location, computed server-side (one call instead of ~100) |
| `calling_feature_audit` | Read one Calling feature (voicemail, doNotDisturb, callForwarding, callRecording) for every person, workspace and virtual line: counts, a compact table, the org-level setting, related non-default settings, and separate not-applicable / error lists. Read-only |
| `calling_feature_bulk_update` | Change that feature on many subjects (or the org-level setting): `dry_run` returns a before/after plan and a `plan_id`; applying needs the matching `plan_id`, `allow_write=true` and a writable org, updates a canary first, then verifies every target |
| `user_registrations` | Live SIP registrations (device, MAC, IPs, expiry) for a user, workspace or virtual line, by name or email, via Xsi-Actions |
| `inspect_audio` | Check a local WAV (format, rate, duration, size) before upload. Read-only, standard library only |
| `list_announcements` | Announcement Repository files (org or location level), storage usage, optional per-file reference counts |
| `upload_announcement` | Upload a WAV to the repository (org or location level) after validating it against the org's limits |
| `assign_announcement` | Point a call queue or auto attendant greeting slot at repository files; `dry_run` preview, returns before/after and warnings |
| `delete_announcement` | Delete a repository file, refusing while any feature still references it |
| `set_voicemail_greeting` | Upload a person's custom no-answer or busy voicemail greeting and read it back |
| `list_announcement_slots` | The greeting slots `assign_announcement` knows, with file limits and verification status |

`webex_request` also accepts `file_path`, `file_field` and `form` for any other multipart upload. The audio tools
never generate or convert audio, so they work with a WAV from any source (Windows speech, a recording, a TTS
service). Set `WEBEX_MCP_UPLOAD_DIR` to restrict uploads to a single folder.
It also accepts `content_type` to send a JSON body as another JSON media type, such as
`application/json-patch+json` for `PATCH /deviceConfigurations` (PhoneOS and RoomOS device settings).
SCIM 2 paths (`/identity/scim/{orgUUID}/v2/Users/...`) are sent to the `webexapis.com` root rather than under
`/v1`. Use them for directory fields the People API can't set, such as Control Hub's "Alternate Number 1/2"
(`phoneNumbers` type `alternate1`/`alternate2`). Reading needs `identity:people_read` and writing needs
`identity:people_rw`. The skill has the request body and the rules.

The bundled skill (`skills/webex-org/SKILL.md` + `skills/webex-org/references/`) adds the workflow rules (field
filtering, wrong-org safety, "describe the change and get a yes before any write", verify afterwards) and report
recipes (org health, license utilization, devices, SCIM, audio announcements).

## Requirements

- Python 3.11+
- You are an admin of each org you register. The token acts as that admin, so what works depends on your roles.
- Your own Webex Integration (below). Integrations are per-developer; don't share one client secret between people.
- A **local** AI client surface (Antigravity App/CLI/IDE, Claude Code, Cursor, VS Code, Codex CLI, Gemini CLI). Because
  the server runs over local stdio, reads tokens from your OS keyring, and uses a localhost OAuth callback, it cannot
  run inside cloud-only remote sandboxes (such as Antigravity Remote Agents or claude.ai web).

## 1. Create an Integration

1. Sign in at <https://developer.webex.com/my-apps> and create an **Integration**.
2. Redirect URI: `http://localhost:8765/callback` (or another port; then pass `--port` to `add-org`).
3. Tick the scopes you plan to use (see `scopes.example.txt`). Anything in your `scopes.txt` must also be
   ticked here, or the login is refused.
4. Copy the Client ID and Client Secret.

Some scopes need roles beyond full admin (for example Compliance Officer for compliance scopes). If your
Integration asks for admin scopes, your org may require approving it in Control Hub.

**`spark-admin:xsi` is optional and off by default.** It is gated by a Cisco-controlled toggle, and most orgs
do not have it: the Webex product team must approve it for your org. Without it, every tool works except
`user_registrations`. The login never requests it unless you pass `--with-xsi` to `add-org`, even if it is
listed in `scopes.txt`. Only use the flag if you know Cisco has enabled Xsi for your org and your Integration
has the scope ticked, because Webex rejects the whole login when a requested scope is not available to you.

## 2. Install the CLI

Install `fabrica-webex-mcp` onto your `PATH` (every plugin manifest launches `fabrica-webex-mcp serve`):

```bash
pipx install git+https://github.com/kctrey/fabrica-webex-mcp
# or with uv:
uv tool install git+https://github.com/kctrey/fabrica-webex-mcp
```

Or from a local checkout: `pip install -e .` (add `[dev]` to run the tests).

## 3. Configure

```bash
fabrica-webex-mcp setup <client_id>        # prompts for the client secret (OS keyring) and creates starter scopes.txt
```

Review the `scopes.txt` path printed by `setup` so it matches the scopes ticked on your Integration (you can also
regenerate it anytime with `fabrica-webex-mcp init-scopes --force`).

```bash
fabrica-webex-mcp add-org myorg            # opens a browser; log in as an admin of that org
fabrica-webex-mcp test-org myorg
fabrica-webex-mcp list-orgs
```

Use a private browser window to log in to a different org. To allow writes for one org:

```bash
fabrica-webex-mcp set-writable myorg on
```

Other commands: `init-scopes`, `set-default`, `remove-org`, `add-org <alias> --replace` (re-login),
`add-org --refresh-token` (paste a refresh token instead of a browser login), and `add-org --with-xsi` (also request
the Xsi scope, for orgs where Cisco has enabled it; to add it to an org you already registered, run
`add-org <alias> --replace --with-xsi`).

### Managed orgs (other orgs your admin token can reach)

An admin token for a partner or parent org can often read, and sometimes write, other orgs by naming them with
`orgId`. Register those as managed orgs instead of logging in to each one:

```bash
fabrica-webex-mcp discover-orgs myorg                              # orgs myorg's token can reach
fabrica-webex-mcp add-managed-org customer_a --via myorg --name "Customer A"
fabrica-webex-mcp set-writable customer_a on                       # optional; read-only by default
```

A managed alias borrows its parent's login and the server adds `orgId` to every call (and to the body of
`POST /people`). Each alias has its own `writable` flag. Xsi (`user_registrations`) is not available for them.
`orgId` support varies by endpoint, so verify a write on a managed org before trusting it: an endpoint that ignores
`orgId` would act on the parent org instead.

## 4. Install the plugin in your assistant

This repository ships manifests for all major plugin-capable assistants so both the `fabrica-webex` MCP server and the
`webex-org` skill install together:

- **Google Antigravity (App / CLI / IDE):**
  ```bash
  agy plugin install https://github.com/kctrey/fabrica-webex-mcp
  ```
  Or in the Antigravity App: **Plugins → Discover → Install from local directory** (from a local clone). Uses
  `.antigravity-plugin/plugin.json` and `mcp_config.json`.
- **Claude Code:**
  ```bash
  claude plugin marketplace add kctrey/fabrica-webex-mcp
  claude plugin install fabrica-webex@fabrica-webex-mcp
  ```
  For local development: `claude --plugin-dir /path/to/fabrica-webex-mcp`. Uses `.claude-plugin/` and `.mcp.json`.
- **Gemini CLI:**
  ```bash
  gemini extensions install https://github.com/kctrey/fabrica-webex-mcp
  ```
  For local development: `gemini extensions link /path/to/fabrica-webex-mcp`. Uses `gemini-extension.json`.
- **VS Code / GitHub Copilot:**
  In chat, run `/plugin marketplace add kctrey/fabrica-webex-mcp` followed by
  `/plugin install fabrica-webex@fabrica-webex-mcp`, or register a local checkout in `chat.pluginLocations`. Uses the
  portable Agent Plugins 1.0.0 manifests (`plugin.json` + `mcp.json`).
- **OpenAI Codex:**
  ```bash
  codex plugin marketplace add kctrey/fabrica-webex-mcp
  codex plugin add fabrica-webex@fabrica-webex-mcp
  ```
  Uses `plugin.json` + `mcp.json` (and `.claude-plugin/marketplace.json`).
- **Cursor:**
  Clone or copy the repo into `~/.cursor/plugins/local/fabrica-webex` and reload Cursor (uses portable `plugin.json`,
  `mcp.json`, and `skills/`).
- **Manual / any other MCP client:**
  Add the stdio server to your client's MCP config:
  ```json
  { "mcpServers": { "fabrica-webex": { "command": "fabrica-webex-mcp", "args": ["serve"] } } }
  ```
  Then copy `skills/webex-org/` into your client's skills folder (or paste `skills/webex-org/SKILL.md` into your
  client's rules/instructions file such as `AGENTS.md`). The write guard is enforced by the server either way, but the
  "confirm org and ask before you write" behaviour comes from those instructions.

## Where files live

| What | Where |
|---|---|
| Org list, `scopes.txt` | `%APPDATA%\fabrica-webex-mcp` on Windows; `$XDG_CONFIG_HOME/fabrica-webex-mcp` or `~/.config/fabrica-webex-mcp` elsewhere. Override with `FABRICA_WEBEX_MCP_HOME`. |
| Client ID/secret, access and refresh tokens | OS keyring (Windows Credential Manager, macOS Keychain, Secret Service) under the service name `fabrica-webex-mcp` |

Nothing secret is written to the config folder or the repo. A refresh token that goes unused for about 90 days
expires; `list_orgs` shows days left, and `add-org <alias> --replace` logs in again.

## Safety

- Tokens are only sent to `webexapis.com`, `analytics.webexapis.com`, and (for registrations) the org's own
  Xsi-Actions endpoint on a `.webex.com` host.
- Writes are refused unless the call sets `allow_write=true` and the org is writable; they cannot target `org="all"`.
- These are real orgs. Test writes on a demo org first.

## Known limits

- The license report finds licenses by name (`Webex Calling - Professional`, `Webex Calling - Workspaces`). If
  your org's plan names differ, those columns can read zero; the report warns when it cannot recognise any
  calling workspace license.
- Outbound Calling Plan status is one lookup per licensed person/workspace and only applies to Cisco Calling
  Plan locations (others show as "not applicable"). Use `include_ocp=false` for a quick report on large orgs.
- Registrations need the `spark-admin:xsi` scope, which Cisco must enable for your org (see above), and the
  subject must be a Webex Calling user, workspace or virtual line. Live Xsi-Events subscriptions are deliberately not supported.

## Development

```
pip install -e ".[dev]"
pytest
```

## License

MIT. See `LICENSE`.
