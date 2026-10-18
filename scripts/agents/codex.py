"""Codex: MCP servers live in the ``mcp_servers`` tables in ``~/.codex/config.toml``."""

import os

import tomlkit

#: Agent name used on the command line.
NAME = "codex"
#: Generated file name in the stage directory.
OUTPUT_NAME = "codex.config.toml"
#: The agent's local config file.
CONFIG_PATH = "~/.codex/config.toml"

#: Server fields written by add-mcp. Stale ones are removed, e.g. ``command`` when a
#: server switches from local to remote; any other field set by hand, such as tool
#: allowlists or startup timeouts, is kept.
MANAGED_KEYS = frozenset({"type", "url", "http_headers", "command", "args", "env"})


def gen_mcp_config(servers, work_dir, add_mcp):
    """Generate Codex's MCP config by installing each server into a project directory.

    :param servers: server definitions keyed by server name, in generic mcpServers format
    :type servers: dict
    :param work_dir: throwaway directory used as the add-mcp project directory
    :type work_dir: str
    :param add_mcp: function that runs add-mcp for one server, see ``mcp_manager.add_mcp``
    :type add_mcp: callable
    :return: generated ``.codex/config.toml`` content
    :rtype: str
    """
    for name, server in servers.items():
        add_mcp(name, server, ["--agent", "codex"], cwd=work_dir)
    generated_path = os.path.join(work_dir, ".codex", "config.toml")
    with open(generated_path, encoding="utf-8") as generated_file:
        return generated_file.read()


def install_mcp_config(staged_text, target_text, merge_servers):
    """Merge the staged servers into the ``mcp_servers`` tables in Codex's config.

    The tables are updated in place with tomlkit, so comments and formatting are kept
    everywhere except in the fields that are replaced.

    :param staged_text: generated ``config.toml`` content
    :type staged_text: str
    :param target_text: current ``~/.codex/config.toml`` content, empty if it does not exist
    :type target_text: str
    :param merge_servers: function that merges servers in place, see
        ``mcp_manager.merge_servers``
    :type merge_servers: callable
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
        merge_servers(target["mcp_servers"], staged["mcp_servers"], MANAGED_KEYS)
    else:
        target["mcp_servers"] = staged["mcp_servers"]
    return tomlkit.dumps(target)
