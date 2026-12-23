"""Admin CLI: fabrica-webex-mcp setup | init-scopes | add-org | list-orgs | test-org | remove-org | set-writable | set-default | serve"""
import argparse
import asyncio
import getpass
import sys

import httpx

from . import auth, config, login, store
from .client import WebexClient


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
    path, created = login.init_scopes(overwrite=a.force)
    if created:
        print(f"Wrote starter scopes file to {path}.")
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


def cmd_add_org(a) -> None:
    reg = config.load()
    if a.alias in reg["orgs"] and not a.replace:
        sys.exit(f"Org '{a.alias}' already exists. Use --replace to overwrite its tokens.")
    if reg["orgs"].get(a.alias, {}).get("via"):
        sys.exit(f"'{a.alias}' is a managed org; remove it first to register it with its own login.")
    if not store.get_client():
        sys.exit("Run `fabrica-webex-mcp setup <client_id>` first.")
    code = redirect = refresh_token = None
    if a.refresh_token:
        refresh_token = getpass.getpass(f"Refresh token for '{a.alias}': ").strip()
    else:
        code, redirect = login.run_login(a.port, a.with_xsi)
    old = store.get_tokens(a.alias)
    try:
        org = asyncio.run(_acquire(a.alias, refresh_token, code, redirect))
    except Exception as e:
        # don't leave half-saved tokens behind from a failed attempt
        store.set_tokens(a.alias, old) if old else store.delete_tokens(a.alias)
        sys.exit(f"Validation failed: {e}")
    if org["org_id"] in {o.get("org_id") for k, o in reg["orgs"].items() if k != a.alias}:
        print("Warning: another alias already points at this org.")
    reg["orgs"][a.alias] = {
        "org_id": org["org_id"], "name": org["name"], "admin": org["admin"],
        "writable": reg["orgs"].get(a.alias, {}).get("writable", False),
    }
    reg["default"] = reg.get("default") or a.alias
    config.save(reg)
    print(f"Added '{a.alias}': {org['name']} ({org['org_id']}) as {org['admin']}. Read-only; "
          f"enable writes with `fabrica-webex-mcp set-writable {a.alias} on`.")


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
    s = sub.add_parser("setup", help="store Integration client id + secret (and scaffold scopes.txt if missing)"); s.add_argument("client_id"); s.set_defaults(f=cmd_setup)
    s = sub.add_parser("init-scopes", help="write starter scopes.txt into the config folder"); s.add_argument("--force", action="store_true", help="overwrite an existing scopes.txt"); s.set_defaults(f=cmd_init_scopes)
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
