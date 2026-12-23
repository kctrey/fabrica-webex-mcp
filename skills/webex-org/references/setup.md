# First-time setup & troubleshooting (`fabrica-webex-mcp`)

Use this guide when the `fabrica-webex` MCP tools are missing from the session, when `list_orgs` returns an empty list, or when a user asks how to connect or troubleshoot a Webex org.

**Security rule:** Never ask the user to paste a Webex Client Secret, access token, or refresh token in chat. Always direct them to run the local CLI commands in their own terminal so secrets go directly into their OS keyring.

## Why a local CLI + own Webex Integration?
`fabrica-webex-mcp` runs locally over stdio and stores tokens in the OS keyring (Windows Credential Manager, macOS Keychain, or Linux Secret Service). No third-party hosted service ever sees admin tokens or org data. That requires:
1. Installing the `fabrica-webex-mcp` CLI on the user's machine (`PATH`).
2. Creating their own Webex Integration at <https://developer.webex.com/my-apps/new/integration> (free, takes ~2 minutes).
3. Running the guided `fabrica-webex-mcp init` wizard in a local terminal.

Note: Because this is a local stdio server with a localhost OAuth callback and OS keyring storage, it works on local AI clients (Antigravity App/CLI/IDE, Claude Code, Cursor, VS Code, Codex CLI, Gemini CLI), not cloud-only remote sandboxes.

## Case 1: The `fabrica-webex` MCP tools are not available in this session
The plugin is installed, but the `fabrica-webex-mcp` executable is likely not installed on `PATH` yet (or the client needs a reload after installing it). Tell the user to run in a local terminal:

```bash
pipx install git+https://github.com/kctrey/fabrica-webex-mcp
# or with uv:
uv tool install git+https://github.com/kctrey/fabrica-webex-mcp
```

Then run the guided setup wizard:

```bash
fabrica-webex-mcp init
```

After `init` succeeds, reload/restart the AI client (or MCP server) so it connects to `fabrica-webex-mcp serve`.

## Case 2: `list_orgs` works, but `"orgs": []`
Inspect the `"setup"` object returned by `list_orgs`:
- If `client_configured` is `false` or `scopes_exists` is `false`, tell the user to run `fabrica-webex-mcp init` in a local terminal. Explain briefly that `init` will:
  1. Let them pick a **Read-only** or **Read + Write** scope preset and create `scopes.txt`.
  2. Print the exact Redirect URI (`http://localhost:8765/callback`) and scope checklist to tick on <https://developer.webex.com/my-apps/new/integration>, then store the Client ID and Client Secret in their OS keyring.
  3. Open a browser to sign in as an admin of their first Webex org (read-only by default).
- If `client_configured` and `scopes_exists` are both `true`, tell them to run `fabrica-webex-mcp add-org <alias>` (or `fabrica-webex-mcp init`) in a local terminal.

## Case 3: Troubleshooting common errors
Tell the user to run `fabrica-webex-mcp doctor` in a local terminal to diagnose credentials, `scopes.txt`, token expiry, and live Webex API connectivity in one command.

- **`invalid_scope` during `add-org` / `init`:** Webex rejects the whole login if *any* uncommented scope in `scopes.txt` is not ticked on the Integration at <https://developer.webex.com/my-apps> (or if `--with-xsi` was passed for an org where Cisco has not enabled `spark-admin:xsi`). Compare `scopes.txt` against the Integration's ticked scopes and retry.
- **Refresh token expired (~90 days unused):** Run `fabrica-webex-mcp add-org <alias> --replace`.
- **Write blocked ("read-only"):** Orgs start read-only for safety. The user must explicitly opt in from their terminal: `fabrica-webex-mcp set-writable <alias> on`.
- **Adding another org:** Run `fabrica-webex-mcp add-org <alias>` (use a private browser window for a different admin login), or for partner/managed orgs reachable via an existing token, run `fabrica-webex-mcp discover-orgs <parent>` and `fabrica-webex-mcp add-managed-org <alias> --via <parent> --name "<Org Name>"`.
