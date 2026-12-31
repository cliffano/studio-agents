"""Goose: MCP servers live in ``extensions`` in ``~/.config/goose/config.yaml``.

Goose expands ``${VAR}`` placeholders in a remote extension's ``uri`` and ``headers``,
but only from the extension's own variables: inline ``envs``, plus each key listed in
``env_keys``, which Goose reads from its environment or else from its secret store (the
system keyring). So every placeholder name is added to ``env_keys``.

Goose does not expand placeholders in a local extension's ``envs``, so an entry
``VAR: ${VAR}`` is replaced by listing ``VAR`` in ``env_keys`` instead.
"""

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

#: Extension fields written by add-mcp or by the secret translation. Stale ones are
#: removed, e.g. ``cmd`` when an extension switches from local to remote.
MANAGED_KEYS = frozenset({"name", "type", "uri", "headers", "cmd", "args", "envs", "env_keys"})

#: Extension fields add-mcp writes with default values, where an existing value is the
#: user's choice and wins, e.g. an extension disabled in Goose stays disabled.
USER_KEYS = frozenset({"enabled", "timeout", "description"})


def new_yaml():
    """Create a round-trip YAML parser and emitter matching Goose's layout.

    :return: ruamel.yaml instance that keeps comments and key order
    :rtype: ruamel.yaml.YAML
    """
    yaml = YAML()
    # Match the layout Goose and add-mcp write: sequences indented under their key
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def translate_secrets(extensions, manager):
    """Make each extension's ``${VAR}`` placeholders resolvable by Goose via ``env_keys``.

    :param extensions: the generated ``extensions`` map, changed in place
    :type extensions: ruamel.yaml.comments.CommentedMap
    :param manager: shared helpers, see :mod:`agents`
    :type manager: types.SimpleNamespace
    :raises ValueError: if a placeholder is used where Goose has no equivalent
    """
    for name, extension in extensions.items():
        env_keys = set(extension.get("env_keys") or [])

        # Remote extensions: Goose fills these in itself, once the variable is declared
        env_keys.update(manager.secret_names(extension.get("uri", "")))
        for value in (extension.get("headers") or {}).values():
            env_keys.update(manager.secret_names(value))

        # Local extensions: Goose passes envs through literally, so declare the key instead
        envs = extension.get("envs") or {}
        for key, value in list(envs.items()):
            if not manager.secret_names(value):
                continue
            # env_keys reads a variable under its own name, so it cannot rename
            if manager.whole_secret(value) != key:
                raise ValueError(
                    f"Extension {name}: Goose can only read env {key} as '${{{key}}}', "
                    f"not {value!r}"
                )
            del envs[key]
            env_keys.add(key)

        # Goose reads these as literal text, so a placeholder here would never be filled in
        for field in ("cmd", "args"):
            if manager.secret_names(extension.get(field, "")):
                raise ValueError(f"Extension {name}: Goose does not expand placeholders in {field}")

        if env_keys:
            extension["env_keys"] = sorted(env_keys)


def gen_mcp_config(servers, work_dir, manager):
    """Generate Goose's MCP config by installing each server into a throwaway home directory.

    add-mcp has no project-level config for Goose, so its global config is pointed at a
    home directory inside ``work_dir`` instead of the user's real one.

    :param servers: server definitions keyed by server name, in generic mcpServers format
    :type servers: dict
    :param work_dir: throwaway directory to create the home directory in
    :type work_dir: str
    :param manager: shared helpers, see :mod:`agents`
    :type manager: types.SimpleNamespace
    :return: generated ``config.yaml`` content, with secrets translated
    :rtype: str
    :raises ValueError: if a placeholder is used where Goose has no equivalent
    """
    home_dir = os.path.join(work_dir, "home")
    os.makedirs(home_dir)
    env = dict(os.environ, HOME=home_dir, XDG_CONFIG_HOME=os.path.join(home_dir, ".config"))
    for name, server in servers.items():
        manager.add_mcp(name, server, ["--agent", "goose", "--global"], cwd=work_dir, env=env)
    generated_path = os.path.join(home_dir, ".config", "goose", "config.yaml")
    yaml = new_yaml()
    with open(generated_path, encoding="utf-8") as generated_file:
        generated = yaml.load(generated_file)
    translate_secrets(generated["extensions"], manager)
    output = io.StringIO()
    yaml.dump(generated, output)
    return output.getvalue()


def is_mcp_extension(extension):
    """Tell whether a Goose extension comes from MCP server config.

    :param extension: extension definition from ``extensions``
    :type extension: dict
    :return: True for MCP server extensions, False for Goose's own, e.g. ``builtin``
    :rtype: bool
    """
    return extension.get("type") in MCP_EXTENSION_TYPES


def install_mcp_config(staged_text, target_text, manager):
    """Merge the staged servers into ``extensions`` in Goose's config.

    Goose's own extensions, such as ``builtin`` and ``platform`` ones, are never removed.
    The YAML is round-tripped with ruamel.yaml, so comments and key order are kept.

    :param staged_text: generated ``config.yaml`` content
    :type staged_text: str
    :param target_text: current ``~/.config/goose/config.yaml`` content, empty if it does
        not exist
    :type target_text: str
    :param manager: shared helpers, see :mod:`agents`
    :type manager: types.SimpleNamespace
    :return: updated ``~/.config/goose/config.yaml`` content
    :rtype: str
    """
    yaml = new_yaml()
    staged = yaml.load(staged_text)
    target = yaml.load(target_text) if target_text else None
    if target is None:
        target = staged
    elif target.get("extensions") is None:
        target["extensions"] = staged["extensions"]
    else:
        manager.merge_servers(
            target["extensions"],
            staged["extensions"],
            MANAGED_KEYS,
            user_keys=USER_KEYS,
            is_managed=is_mcp_extension,
        )
    output = io.StringIO()
    yaml.dump(target, output)
    return output.getvalue()
