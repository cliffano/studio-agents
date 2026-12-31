"""Claude Code: MCP servers live in ``mcpServers`` in ``~/.claude.json``.

Claude Code expands ``${VAR}`` placeholders itself in ``command``, ``args``, ``env``,
``url`` and ``headers``, so secrets are written through as they are.
"""

import json
import os

#: Agent name used on the command line.
NAME = "claude-code"
#: Generated file name in the stage directory.
OUTPUT_NAME = "claude-code.mcp.json"
#: The agent's local config file.
CONFIG_PATH = "~/.claude.json"

#: Server fields written by add-mcp. Stale ones are removed, e.g. ``command`` when a
#: server switches from local to remote; any other field set by hand is kept.
MANAGED_KEYS = frozenset({"type", "url", "headers", "command", "args", "env"})


def gen_mcp_config(servers, work_dir, manager):
    """Generate Claude Code's MCP config by installing each server into a project directory.

    :param servers: server definitions keyed by server name, in generic mcpServers format
    :type servers: dict
    :param work_dir: throwaway directory used as the add-mcp project directory
    :type work_dir: str
    :param manager: shared helpers, see :mod:`agents`
    :type manager: types.SimpleNamespace
    :return: generated ``.mcp.json`` content
    :rtype: str
    """
    for name, server in servers.items():
        manager.add_mcp(name, server, ["--agent", "claude-code"], cwd=work_dir)
    with open(os.path.join(work_dir, ".mcp.json"), encoding="utf-8") as generated_file:
        return generated_file.read()


def install_mcp_config(staged_text, target_text, manager):
    """Merge the staged servers into ``mcpServers`` in Claude Code's config.

    Only the top-level ``mcpServers`` is changed. Per-project servers under ``projects``
    and every other setting are kept.

    :param staged_text: generated ``.mcp.json`` content
    :type staged_text: str
    :param target_text: current ``~/.claude.json`` content, empty if the file does not exist
    :type target_text: str
    :param manager: shared helpers, see :mod:`agents`
    :type manager: types.SimpleNamespace
    :return: updated ``~/.claude.json`` content
    :rtype: str
    """
    staged = json.loads(staged_text)
    target = json.loads(target_text) if target_text else {}
    manager.merge_servers(target.setdefault("mcpServers", {}), staged["mcpServers"],
                          MANAGED_KEYS)
    return json.dumps(target, indent=2) + "\n"
