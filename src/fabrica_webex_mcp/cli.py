"""Admin CLI: fabrica-webex-mcp init | doctor | setup | init-scopes | add-org | list-orgs | test-org | remove-org | set-writable | set-default | serve"""
import argparse
import asyncio
import getpass
from importlib import metadata
import sys
import time
import webbrowser

import httpx

from . import auth, config, login, store
from .client import WebexClient


def _ask(prompt: str, default: str = "") -> str:
    val = input(prompt).strip()
    return val if val else default


def _ask_yes_no(prompt: str, default: bool = True) -> bool:
    hint = "[Y/n]" if default else "[y/N]"
    ans = input(f"{prompt} {hint}: ").strip().lower()
    if not ans:
        return default
    return ans in ("y", "yes")


def cmd_setup(a) -> None:
    secret = getpass.getpass("Integration client secret: ")
    store.set_client(a.client_id, secret)
    print("Stored client credentials in the OS keyring (Windows Credential Manager, macOS Keychain or Secret Service).")
    path, created = login.init_scopes(overwrite=False)
    if created:
        print(f"Created starter scopes file at {path}. Review it so it matches the scopes ticked on your Integration.")
    else:
        print(f"Kept existing scopes file at {path}.")


def cmd_init_scopes(a) -> None:
    path, created = login.init_scopes(overwrite=a.force, include_writes=a.with_writes)
    if created:
        preset = "read + write" if a.with_writes else "read-only"
        print(f"Wrote starter ({preset}) scopes file to {path}.")
    else:
        print(f"Scopes file already exists at {path} (pass --force to overwrite).")


async def _acquire(alias: str, refresh_token: str | None, code: str | None, redirect: str | None) -> dict:
    """Get tokens (from a login code or a pasted refresh token), then identify the org and admin."""
    async with httpx.AsyncClient(timeout=30) as http:
        if code:
            await auth.exchange_code(alias, code, redirect, http)
        else:
            await auth.refresh(alias, refresh_token, http)
        c = WebexClient(http)
        me = (await c.request(alias, "GET", "/people/me"))["data"]
        name = None
        try:
            name = (await c.request(alias, "GET", f"/organizations/{me['orgId']}"))["data"].get("displayName")
        except Exception:
            pass  # org name is cosmetic
    return {"org_id": me.get("orgId"), "name": name, "admin": me.get("emails", ["?"])[0]}


def _register_org(alias: str, *, port: int, replace: bool, refresh_token: bool, with_xsi: bool) -> dict:
    reg = config.load()
    if alias in reg["orgs"] and not replace:
        sys.exit(f"Org '{alias}' already exists. Use --replace to overwrite its tokens.")
    if reg["orgs"].get(alias, {}).get("via"):
        sys.exit(f"'{alias}' is a managed org; remove it first to register it with its own login.")
    if not store.get_client():
        sys.exit("Run `fabrica-webex-mcp init` (or `setup <client_id>`) first.")
    code = redirect = rtok = None
    if refresh_token:
        rtok = getpass.getpass(f"Refresh token for '{alias}': ").strip()
    else:
        code, redirect = login.run_login(port, with_xsi)
    old = store.get_tokens(alias)
    try:
        org = asyncio.run(_acquire(alias, rtok, code, redirect))
    except Exception as e:
        # don't leave half-saved tokens behind from a failed attempt
        store.set_tokens(alias, old) if old else store.delete_tokens(alias)
        sys.exit(f"Validation failed: {e}")
    if org["org_id"] in {o.get("org_id") for k, o in reg["orgs"].items() if k != alias}:
        print("Warning: another alias already points at this org.")
    reg["orgs"][alias] = {
        "org_id": org["org_id"], "name": org["name"], "admin": org["admin"],
        "writable": reg["orgs"].get(alias, {}).get("writable", False),
    }
    reg["default"] = reg.get("default") or alias
    config.save(reg)
    print(f"Added '{alias}': {org['name']} ({org['org_id']}) as {org['admin']}. Read-only; "
          f"enable writes with `fabrica-webex-mcp set-writable {alias} on`.")
    return org


def cmd_add_org(a) -> None:
    _register_org(a.alias, port=a.port, replace=a.replace, refresh_token=a.refresh_token, with_xsi=a.with_xsi)


def cmd_init(a) -> None:
    """Guided interactive setup: scopes.txt -> Webex Integration credentials -> first org login."""
    print("Fabrica Webex MCP guided setup")
    print(f"Config folder: {config.home()} (secrets are stored locally in your OS keyring)\n")

    # Step 1: scopes.txt
    sp = login.scopes_path()
    if sp.exists():
        active = login.parse_scopes(sp.read_text(encoding="utf-8-sig"), with_xsi=a.with_xsi)
        print(f"1. Scopes: keeping existing {sp} ({len(active)} scopes).")
    else:
        print("1. Choose a starter scope preset for scopes.txt:")
        print("   [1] Read-only (recommended to start: audits, health snapshots, license reports)")
        print("   [2] Read + Write (adds write scopes; orgs still stay read-only until you enable writes)")
        choice = _ask("Preset [1]: ", "1")
        include_writes = choice == "2"
        sp, _ = login.init_scopes(overwrite=False, include_writes=include_writes)
        active = login.parse_scopes(sp.read_text(encoding="utf-8-sig"), with_xsi=a.with_xsi)
        print(f"   Created {sp} ({len(active)} scopes).")

    # Step 2: Integration credentials
    has_client = bool(store.get_client())
    configure_client = not has_client
    if has_client:
        print("\n2. Webex Integration credentials: already stored in the OS keyring.")
        configure_client = _ask_yes_no("   Replace stored Integration credentials?", default=False)
    if configure_client:
        redirect = f"http://localhost:{a.port}/callback"
        print("\n2. Create (or open) your Webex Integration:")
        print(f"   URL:          {login.INTEGRATION_CREATE_URL}")
        print(f"   Redirect URI: {redirect}")
        print("   Tick these exact scopes on your Integration (matching scopes.txt):")
        for scope in active:
            print(f"     - {scope}")
        if _ask_yes_no("   Open developer.webex.com in your browser now?", default=True):
            webbrowser.open(login.INTEGRATION_CREATE_URL)
        print('   After saving, copy the "OAuth Authorization URL" (lets setup verify your')
        print("   Redirect URI and scopes), or paste just the Client ID.")
        while True:
            raw = _ask("   OAuth Authorization URL or Client ID: ")
            if not raw:
                sys.exit("OAuth Authorization URL or Client ID is required.")
            try:
                parsed = login.parse_oauth_url(raw)
            except ValueError as e:
                print(f"   [WARN] {e} Please paste the full OAuth Authorization URL or just the Client ID.")
                continue
            if parsed is None:
                client_id = raw
                break
            client_id = parsed["client_id"]
            if parsed["redirect_uri"] == redirect:
                print(f"   [OK]   Redirect URI verified ({redirect})")
            else:
                got = parsed["redirect_uri"] or "(none)"
                print(f"   [WARN] Redirect URI mismatch: Integration has '{got}', expected '{redirect}'.")
                print("          Update the Redirect URI on developer.webex.com and save (or pass --port to match).")
                if _ask_yes_no("   Re-paste the updated OAuth Authorization URL now?", default=True):
                    continue
            actual = set(parsed["scopes"])
            wanted = set(active)
            missing = [s for s in active if s not in actual]
            extra = [s for s in parsed["scopes"] if s not in wanted and s != login.XSI_SCOPE]
            if not missing:
                print(f"   [OK]   All {len(active)} scopes in scopes.txt are enabled on the Integration.")
                if extra:
                    print(f"   [NOTE] Integration also has {len(extra)} extra scope(s) not in scopes.txt: {', '.join(extra)}")
                    if _ask_yes_no("   Add those extra scopes to scopes.txt too?", default=False):
                        merged = [s for s in active if s != login.XSI_SCOPE] + extra
                        login.write_scopes(merged)
                        active = login.parse_scopes(sp.read_text(encoding="utf-8-sig"), with_xsi=a.with_xsi)
                        print(f"   Updated {sp} ({len(active)} scopes).")
                break
            print(f"   [WARN] {len(missing)} scope(s) in scopes.txt are NOT ticked on your Integration (login would fail with invalid_scope):")
            for s in missing:
                print(f"            - {s}")
            print("   [1] Re-paste the OAuth Authorization URL after ticking them on developer.webex.com")
            print("   [2] Update scopes.txt to match what is ticked on your Integration")
            print("   [3] Continue anyway")
            action = _ask("   Choice [1]: ", "1")
            if action == "1":
                continue
            if action == "2":
                login.write_scopes(parsed["scopes"])
                active = login.parse_scopes(sp.read_text(encoding="utf-8-sig"), with_xsi=a.with_xsi)
                print(f"   Updated {sp} to match your Integration ({len(active)} scopes).")
            break
        secret = getpass.getpass("   Integration Client Secret: ").strip()
        if not secret:
            sys.exit("Client Secret is required.")
        store.set_client(client_id, secret)
        print("   Stored Integration credentials in the OS keyring.")

    # Step 3: Register an org
    reg = config.load()
    add_now = True
    if reg["orgs"]:
        print(f"\n3. Registered orgs: {', '.join(sorted(reg['orgs']))}")
        add_now = _ask_yes_no("   Register another Webex org now?", default=False)
    else:
        print("\n3. Register your first Webex org (opens a browser login as an admin of that org):")
    if add_now:
        default_alias = "primary" if not reg["orgs"] else ""
        prompt = f"   Short alias for this org [{default_alias}]: " if default_alias else "   Short alias for this org: "
        alias = _ask(prompt, default_alias)
        if not alias:
            sys.exit("Org alias is required.")
        _register_org(alias, port=a.port, replace=False, refresh_token=a.refresh_token, with_xsi=a.with_xsi)

    print("\nSetup complete! Run `fabrica-webex-mcp doctor` anytime to verify your configuration.")


def cmd_doctor(a) -> None:
    """Check local CLI configuration, keyring credentials, scopes.txt, and org token health."""
    try:
        ver = metadata.version("fabrica-webex-mcp")
    except metadata.PackageNotFoundError:
        ver = "dev"
    print(f"fabrica-webex-mcp {ver}")
    print(f"Config folder: {config.home()}")

    ok = True
    if store.get_client():
        print("[OK]   Integration client credentials found in OS keyring")
    else:
        print("[FAIL] Integration client credentials missing -> run `fabrica-webex-mcp init`")
        ok = False

    sp = login.scopes_path()
    if sp.exists():
        scopes = login.parse_scopes(sp.read_text(encoding="utf-8-sig"))
        if scopes:
            print(f"[OK]   Scopes file: {sp} ({len(scopes)} scopes)")
        else:
            print(f"[FAIL] Scopes file has no active scopes: {sp} -> run `fabrica-webex-mcp init-scopes --force`")
            ok = False
    else:
        print(f"[FAIL] Scopes file missing: {sp} -> run `fabrica-webex-mcp init` (or `init-scopes`)")
        ok = False

    reg = config.load()
    if not reg["orgs"]:
        print("[FAIL] No Webex orgs registered -> run `fabrica-webex-mcp init` (or `add-org <alias>`)")
        ok = False
    else:
        now = time.time()

        async def _probe(alias: str) -> str:
            async with httpx.AsyncClient(timeout=30) as http:
                r = await WebexClient(http).request(alias, "GET", f"/organizations/{config.get_org(alias)['org_id']}")
                return r["data"].get("displayName", "?")

        for alias, o in sorted(reg["orgs"].items()):
            via = o.get("via")
            tok_alias = via or alias
            t = store.get_tokens(tok_alias)
            role = f"managed via {via}" if via else ("primary" if alias == reg.get("default") else "secondary")
            mode = "writable" if o.get("writable", False) else "read-only"
            if not t:
                print(f"[FAIL] Org '{alias}' ({role}, {mode}): missing tokens -> run `fabrica-webex-mcp add-org {tok_alias} --replace`")
                ok = False
                continue
            days = round((t.refresh_expires_at - now) / 86400, 1) if t.refresh_expires_at else None
            expiry_note = f", refresh expires in {days}d" if days is not None else ""
            if days is not None and days <= 0:
                print(f"[FAIL] Org '{alias}' ({role}, {mode}): refresh token expired -> run `fabrica-webex-mcp add-org {tok_alias} --replace`")
                ok = False
                continue
            if a.offline:
                level = "[WARN]" if days is not None and days < 14 else "[OK]  "
                print(f"{level} Org '{alias}' ({role}, {mode}): tokens present{expiry_note} (offline check)")
            else:
                try:
                    name = asyncio.run(_probe(alias))
                    level = "[WARN]" if days is not None and days < 14 else "[OK]  "
                    print(f"{level} Org '{alias}' ({role}, {mode}) -> {name}{expiry_note}")
                except Exception as e:
                    print(f"[FAIL] Org '{alias}' ({role}, {mode}): API check failed ({e})")
                    ok = False

    if not ok:
        sys.exit(1)


def cmd_list_orgs(a) -> None:
    reg = config.load()
    for alias, o in sorted(reg["orgs"].items()):
        mark = "*" if alias == reg.get("default") else " "
        via = o.get("via")
        auth_note = f"via={via}" if via else f"tokens={'yes' if store.get_tokens(alias) else 'NO'}"
        print(f"{mark} {alias:15} {o.get('name')}  writable={o.get('writable', False)}  {auth_note}")


async def _visible_orgs(parent: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=30) as http:
        return (await WebexClient(http).request(parent, "GET", "/organizations"))["items"]


def cmd_discover_orgs(a) -> None:
    parent = config.resolve(a.parent)
    if config.get_org(parent).get("via"):
        sys.exit(f"'{parent}' is itself a managed org; discover through a registered org.")
    for o in asyncio.run(_visible_orgs(parent)):
        print(f"{o['displayName']}  {o['id']}")


def cmd_add_managed_org(a) -> None:
    reg = config.load()
    parent = config.resolve(a.via)
    if reg["orgs"][parent].get("via"):
        sys.exit(f"'{parent}' is itself a managed org; use a registered org as --via.")
    if a.alias in reg["orgs"]:
        sys.exit(f"Alias '{a.alias}' already exists.")
    visible = asyncio.run(_visible_orgs(parent))
    if a.org_id:
        match = [o for o in visible if o["id"] == a.org_id]
    else:
        match = [o for o in visible if o["displayName"].lower() == a.name.lower()]
    if not match:
        sys.exit(f"No org matching that {'id' if a.org_id else 'name'} is visible to '{parent}'. "
                 f"Run `fabrica-webex-mcp discover-orgs {parent}` to see what is.")
    if len(match) > 1:
        sys.exit("More than one org has that name; pass --org-id instead.")
    org = match[0]
    reg["orgs"][a.alias] = {"org_id": org["id"], "name": org["displayName"], "via": parent, "writable": False}
    config.save(reg)
    print(f"Added managed org '{a.alias}': {org['displayName']} via '{parent}'. Read-only; "
          f"enable writes with `fabrica-webex-mcp set-writable {a.alias} on`.")


def cmd_test_org(a) -> None:
    alias = config.resolve(a.alias)

    async def go():
        async with httpx.AsyncClient(timeout=30) as http:
            return await WebexClient(http).request(alias, "GET", f"/organizations/{config.get_org(alias)['org_id']}")
    r = asyncio.run(go())
    print(f"OK: {alias} -> {r['data'].get('displayName', '?')}")


def cmd_remove_org(a) -> None:
    reg = config.load()
    dependents = [k for k, o in reg["orgs"].items() if o.get("via") == a.alias]
    if dependents:
        sys.exit(f"Managed orgs depend on '{a.alias}': {', '.join(sorted(dependents))}. Remove them first.")
    reg["orgs"].pop(a.alias, None)
    if reg.get("default") == a.alias:
        reg["default"] = next(iter(sorted(reg["orgs"])), None)
    config.save(reg)
    store.delete_tokens(a.alias)
    print(f"Removed '{a.alias}'.")


def cmd_set_writable(a) -> None:
    reg = config.load()
    config.get_org(a.alias)
    reg["orgs"][a.alias]["writable"] = a.state == "on"
    config.save(reg)
    print(f"{a.alias}: writable={a.state == 'on'}")


def cmd_set_default(a) -> None:
    reg = config.load()
    config.get_org(a.alias)
    reg["default"] = a.alias
    config.save(reg)


def cmd_serve(a) -> None:
    from .server import run
    run()


def main() -> None:
    p = argparse.ArgumentParser(prog="fabrica-webex-mcp")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("init", help="guided interactive setup (scopes, Integration credentials, first org)")
    s.add_argument("--port", type=int, default=login.DEFAULT_PORT)
    s.add_argument("--refresh-token", action="store_true", help="paste a refresh token instead of logging in")
    s.add_argument("--with-xsi", action="store_true",
                   help="also request spark-admin:xsi (only if Cisco enabled it for your org)")
    s.set_defaults(f=cmd_init)
    s = sub.add_parser("doctor", help="check credentials, scopes.txt, and org token health")
    s.add_argument("--offline", action="store_true", help="skip live Webex API probes")
    s.set_defaults(f=cmd_doctor)
    s = sub.add_parser("setup", help="store Integration client id + secret (and scaffold scopes.txt if missing)"); s.add_argument("client_id"); s.set_defaults(f=cmd_setup)
    s = sub.add_parser("init-scopes", help="write starter scopes.txt into the config folder")
    s.add_argument("--force", action="store_true", help="overwrite an existing scopes.txt")
    s.add_argument("--with-writes", action="store_true", help="uncomment write scopes in the starter template")
    s.set_defaults(f=cmd_init_scopes)
    s = sub.add_parser("add-org", help="register an org via browser login (admin of that org)")
    s.add_argument("alias"); s.add_argument("--replace", action="store_true")
    s.add_argument("--port", type=int, default=login.DEFAULT_PORT)
    s.add_argument("--refresh-token", action="store_true", help="paste a refresh token instead of logging in")
    s.add_argument("--with-xsi", action="store_true",
                   help="also request spark-admin:xsi (only if Cisco enabled it for your org); needed by user_registrations")
    s.set_defaults(f=cmd_add_org)
    s = sub.add_parser("discover-orgs", help="list the orgs a registered org's token can reach")
    s.add_argument("parent", nargs="?"); s.set_defaults(f=cmd_discover_orgs)
    s = sub.add_parser("add-managed-org", help="register an org reached through another org's token (sends orgId)")
    s.add_argument("alias"); s.add_argument("--via", required=True, help="registered alias whose token has access")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--name", help="exact org display name"); g.add_argument("--org-id")
    s.set_defaults(f=cmd_add_managed_org)
    sub.add_parser("list-orgs").set_defaults(f=cmd_list_orgs)
    s = sub.add_parser("test-org"); s.add_argument("alias", nargs="?"); s.set_defaults(f=cmd_test_org)
    s = sub.add_parser("remove-org"); s.add_argument("alias"); s.set_defaults(f=cmd_remove_org)
    s = sub.add_parser("set-writable"); s.add_argument("alias"); s.add_argument("state", choices=["on", "off"]); s.set_defaults(f=cmd_set_writable)
    s = sub.add_parser("set-default"); s.add_argument("alias"); s.set_defaults(f=cmd_set_default)
    sub.add_parser("serve", help="run the stdio MCP server").set_defaults(f=cmd_serve)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
