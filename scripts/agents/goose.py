"""Goose: MCP servers live in ``extensions`` in ``~/.config/goose/config.yaml``."""

import io
import os

from ruamel.yaml import YAML

#: Agent name used on the command line.
NAME = "goose"
#: Generated file name in the stage directory.
OUTPUT_NAME = "goose.config.yaml"
#: The agent's local config file.
CONFIG_PATH = "~/.config/goose/config.yaml"

#: Extension types that come from MCP server config; any other type is Goose's own.
MCP_EXTENSION_TYPES = frozenset({"stdio", "sse", "streamable_http"})

#: Extension fields written by add-mcp. Stale ones are removed, e.g. ``cmd`` when an
#: extension switches from local to remote.
MANAGED_KEYS = frozenset({"name", "type", "uri", "headers", "cmd", "args", "envs"})

#: Extension fields add-mcp writes with default values, where an existing value is the
#: user's choice and wins, e.g. an extension disabled in Goose stays disabled.
USER_KEYS = frozenset({"enabled", "timeout", "description"})


def gen_mcp_config(servers, work_dir, add_mcp):
    """Generate Goose's MCP config by installing each server into a throwaway home directory.

    add-mcp has no project-level config for Goose, so its global config is pointed at a
    home directory inside ``work_dir`` instead of the user's real one.

    :param servers: server definitions keyed by server name, in generic mcpServers format
    :type servers: dict
    :param work_dir: throwaway directory to create the home directory in
    :type work_dir: str
    :param add_mcp: function that runs add-mcp for one server, see ``mcp_manager.add_mcp``
    :type add_mcp: callable
    :return: generated ``config.yaml`` content
    :rtype: str
    """
    home_dir = os.path.join(work_dir, "home")
    os.makedirs(home_dir)
    env = dict(os.environ, HOME=home_dir, XDG_CONFIG_HOME=os.path.join(home_dir, ".config"))
    for name, server in servers.items():
        add_mcp(name, server, ["--agent", "goose", "--global"], cwd=work_dir, env=env)
    generated_path = os.path.join(home_dir, ".config", "goose", "config.yaml")
    with open(generated_path, encoding="utf-8") as generated_file:
        return generated_file.read()


def is_mcp_extension(extension):
    """Tell whether a Goose extension comes from MCP server config.

    :param extension: extension definition from ``extensions``
    :type extension: dict
    :return: True for MCP server extensions, False for Goose's own, e.g. ``builtin``
    :rtype: bool
    """
    return extension.get("type") in MCP_EXTENSION_TYPES


def install_mcp_config(staged_text, target_text, merge_servers):
    """Merge the staged servers into ``extensions`` in Goose's config.

    Goose's own extensions, such as ``builtin`` and ``platform`` ones, are never removed.
    The YAML is round-tripped with ruamel.yaml, so comments and key order are kept.

    :param staged_text: generated ``config.yaml`` content
    :type staged_text: str
    :param target_text: current ``~/.config/goose/config.yaml`` content, empty if it does
        not exist
    :type target_text: str
    :param merge_servers: function that merges servers in place, see
        ``mcp_manager.merge_servers``
    :type merge_servers: callable
    :return: updated ``~/.config/goose/config.yaml`` content
    :rtype: str
    """
    yaml = YAML()
    # Match the layout Goose and add-mcp write: sequences indented under their key
    yaml.indent(mapping=2, sequence=4, offset=2)
    staged = yaml.load(staged_text)
    target = yaml.load(target_text) if target_text else None
    if target is None:
        target = staged
    elif target.get("extensions") is None:
        target["extensions"] = staged["extensions"]
    else:
        merge_servers(
            target["extensions"],
            staged["extensions"],
            MANAGED_KEYS,
            user_keys=USER_KEYS,
            is_managed=is_mcp_extension,
        )
    output = io.StringIO()
    yaml.dump(target, output)
    return output.getvalue()
