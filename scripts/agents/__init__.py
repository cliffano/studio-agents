"""Agent-specific MCP config support, one module per agent.

Each agent module provides:

- ``NAME``: agent name used on the command line
- ``OUTPUT_NAME``: generated file name in the stage directory
- ``CONFIG_PATH``: the agent's local config file
- ``gen_mcp_config(servers, work_dir, add_mcp)``: returns the generated config text
- ``install_mcp_config(staged_text, target_text, merge_servers)``: returns ``target_text``
  with its MCP servers merged from the staged config, leaving other settings untouched
"""

from agents import claudecode, codex, goose

#: Agent modules keyed by agent name.
AGENTS = {module.NAME: module for module in (claudecode, codex, goose)}
