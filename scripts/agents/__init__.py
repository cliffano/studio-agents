"""Agent-specific MCP config support, one module per agent.

Each agent module provides:

- ``NAME``: agent name used on the command line
- ``OUTPUT_NAME``: generated file name in the stage directory
- ``CONFIG_PATH``: the agent's local config file
- ``gen_mcp_config(servers, work_dir, manager)``: returns the generated config text
- ``install_mcp_config(staged_text, target_text, manager)``: returns ``target_text``
  with its MCP servers merged from the staged config, leaving other settings untouched

``manager`` bundles the shared helpers from ``mcp_config_manager``: ``add_mcp``,
``merge_servers``, ``secret_names`` and ``whole_secret``. They are passed in rather than
imported, because ``mcp_config_manager`` imports this package.

Secrets are written in the source file as ``${VAR}`` placeholders, Claude Code's syntax.
Agents that do not expand placeholders themselves translate them into their own way of
reading a value from the environment.
"""

from agents import claudecode, codex, goose

#: Agent modules keyed by agent name.
AGENTS = {module.NAME: module for module in (claudecode, codex, goose)}
