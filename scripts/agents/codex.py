"""Codex: MCP servers live in the ``mcp_servers`` tables in ``~/.codex/config.toml``.

Codex does not expand ``${VAR}`` placeholders in its config. Instead it has fields that
name an environment variable to read a value from, so secrets are translated into those:

- an ``Authorization: Bearer ${VAR}`` header becomes ``bearer_token_env_var = "VAR"``
- any other header whose whole value is ``${VAR}`` becomes an ``env_http_headers`` entry
- a local server env entry ``VAR = "${VAR}"`` becomes an ``env_vars`` entry, which passes
  ``VAR`` through from Codex's own environment

Any other use of a placeholder has no Codex equivalent and fails generation.
"""

import os

import tomlkit

#: Agent name used on the command line.
NAME = "codex"
#: Generated file name in the stage directory.
OUTPUT_NAME = "codex.config.toml"
#: The agent's local config file.
CONFIG_PATH = "~/.codex/config.toml"

#: Server fields written by add-mcp or by the secret translation. Stale ones are
#: removed, e.g. ``command`` when a server switches from local to remote; any other field
#: set by hand, such as tool allowlists or startup timeouts, is kept.
MANAGED_KEYS = frozenset({
    "type", "url", "http_headers", "command", "args", "env",
    "bearer_token_env_var", "env_http_headers", "env_vars",
})


def translate_headers(name, server, manager):
    """Move secret headers of one server into Codex's environment-backed header fields.

    :param name: server name, used in error messages
    :type name: str
    :param server: server table from the generated config, changed in place
    :type server: tomlkit.items.Table
    :param manager: shared helpers, see :mod:`agents`
    :type manager: types.SimpleNamespace
    :raises ValueError: if a header uses a placeholder in a way Codex cannot express
    """
    headers = server.get("http_headers")
    if headers is None:
        return
    for header, value in list(headers.items()):
        if not manager.secret_names(value):
            continue
        bearer_var = manager.whole_secret(value, prefix="Bearer ")
        header_var = manager.whole_secret(value)
        if header.lower() == "authorization" and bearer_var:
            server["bearer_token_env_var"] = bearer_var
        elif header_var:
            if "env_http_headers" not in server:
                server["env_http_headers"] = tomlkit.inline_table()
            server["env_http_headers"][header] = header_var
        else:
            raise ValueError(
                f"Server {name}: Codex cannot read header {header} = {value!r} from the "
                "environment, use either 'Bearer ${VAR}' for Authorization or '${VAR}' alone"
            )
        del headers[header]
    if not headers:
        del server["http_headers"]


def translate_env(name, server, manager):
    """Turn secret env entries of one local server into Codex ``env_vars`` pass-throughs.

    :param name: server name, used in error messages
    :type name: str
    :param server: server table from the generated config, changed in place
    :type server: tomlkit.items.Table
    :param manager: shared helpers, see :mod:`agents`
    :type manager: types.SimpleNamespace
    :raises ValueError: if an env entry uses a placeholder other than its own name
    """
    env = server.get("env")
    if env is None:
        return
    for key, value in list(env.items()):
        if not manager.secret_names(value):
            continue
        # env_vars passes a variable through under its own name, so it cannot rename
        if manager.whole_secret(value) != key:
            raise ValueError(
                f"Server {name}: Codex can only pass env {key} through as '${{{key}}}', "
                f"not {value!r}"
            )
        if "env_vars" not in server:
            server["env_vars"] = tomlkit.array()
        server["env_vars"].append(key)
        del env[key]
    if not env:
        del server["env"]


def translate_secrets(servers, manager):
    """Translate ``${VAR}`` placeholders in all servers into Codex's secret fields.

    :param servers: the generated ``mcp_servers`` table, changed in place
    :type servers: tomlkit.items.Table
    :param manager: shared helpers, see :mod:`agents`
    :type manager: types.SimpleNamespace
    :raises ValueError: if a placeholder is used where Codex has no equivalent
    """
    for name, server in servers.items():
        translate_headers(name, server, manager)
        translate_env(name, server, manager)
        # Codex reads these as literal text, so a placeholder here would never be filled in
        for field in ("url", "command", "args"):
            if manager.secret_names(server.get(field, "")):
                raise ValueError(f"Server {name}: Codex does not expand placeholders in {field}")


def gen_mcp_config(servers, work_dir, manager):
    """Generate Codex's MCP config by installing each server into a project directory.

    :param servers: server definitions keyed by server name, in generic mcpServers format
    :type servers: dict
    :param work_dir: throwaway directory used as the add-mcp project directory
    :type work_dir: str
    :param manager: shared helpers, see :mod:`agents`
    :type manager: types.SimpleNamespace
    :return: generated ``.codex/config.toml`` content, with secrets translated
    :rtype: str
    :raises ValueError: if a placeholder is used where Codex has no equivalent
    """
    for name, server in servers.items():
        manager.add_mcp(name, server, ["--agent", "codex"], cwd=work_dir)
    generated_path = os.path.join(work_dir, ".codex", "config.toml")
    with open(generated_path, encoding="utf-8") as generated_file:
        generated = tomlkit.parse(generated_file.read())
    translate_secrets(generated["mcp_servers"], manager)
    return tomlkit.dumps(generated)


def install_mcp_config(staged_text, target_text, manager):
    """Merge the staged servers into the ``mcp_servers`` tables in Codex's config.

    The tables are updated in place with tomlkit, so comments and formatting are kept
    everywhere except in the fields that are replaced.

    :param staged_text: generated ``config.toml`` content
    :type staged_text: str
    :param target_text: current ``~/.codex/config.toml`` content, empty if it does not exist
    :type target_text: str
    :param manager: shared helpers, see :mod:`agents`
    :type manager: types.SimpleNamespace
    :return: updated ``~/.codex/config.toml`` content
    :rtype: str
    """
    staged = tomlkit.parse(staged_text)
    target = tomlkit.parse(target_text)
    # End each staged server table with a blank line, so a server added in front of
    # another table, e.g. [profiles.fast], stays visually separated from it
    for server_table in staged["mcp_servers"].values():
        server_table.add(tomlkit.nl())
    if "mcp_servers" in target:
        manager.merge_servers(target["mcp_servers"], staged["mcp_servers"], MANAGED_KEYS)
    else:
        target["mcp_servers"] = staged["mcp_servers"]
    return tomlkit.dumps(target)
