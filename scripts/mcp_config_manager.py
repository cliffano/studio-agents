"""Generate and install MCP configs for coding agents from a generic mcpServers JSON file.

Usage::

  python3 mcp_config_manager.py gen [--agent AGENT ...] [--source SOURCE] [--stage-dir DIR]
  python3 mcp_config_manager.py install AGENT [--stage-dir DIR] [--target FILE]

``gen`` uses add-mcp to convert SOURCE (default ``tools/studio-konoha-mcp-servers.json``)
into each agent's format, written to DIR (default ``stage/``). It regenerates from scratch,
so servers removed from SOURCE disappear too. AGENT defaults to all agents.

``install`` merges an agent's generated file from DIR into its local config (or FILE).
Servers not in SOURCE are removed, and each remaining server keeps any fields set by
hand that add-mcp does not write. Settings outside the MCP servers are untouched.
Symlinked configs are updated through the link, and the file's permissions are kept.

Two backups are kept next to the config: ``.orig`` is the config before the first
install and is never overwritten, and ``.bak`` is the config before the latest install.

Secrets are written in SOURCE as ``${VAR}`` placeholders, e.g.
``"Authorization": "Bearer ${API_TOKEN}"``, and never as literal values. Each agent
reads ``VAR`` from its environment at runtime; agents that do not expand placeholders
themselves get them translated into their own equivalent during ``gen``.

Agent-specific details live in the :mod:`agents` package, one module per agent.
"""

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import types

from agents import AGENTS

#: Command used to run add-mcp, pinned to a known version.
ADD_MCP = ["npx", "-y", "add-mcp@2.4.1"]

#: Repository root directory.
REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
#: Default generic mcpServers JSON file.
DEFAULT_SOURCE = os.path.join(REPO_DIR, "tools", "studio-konoha-mcp-servers.json")
#: Default directory for generated agent configs.
DEFAULT_STAGE_DIR = os.path.join(REPO_DIR, "stage")

#: A secret placeholder, ``${VAR}``, capturing the variable name.
SECRET_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def secret_names(value):
    """Find the variable names of all secret placeholders in a config value.

    :param value: a config value; lists, e.g. command arguments, are searched item by item
    :type value: str or list
    :return: variable names in order of appearance, e.g. ``["API_TOKEN"]``
    :rtype: list[str]
    """
    if isinstance(value, list):
        return [name for item in value for name in secret_names(item)]
    if not isinstance(value, str):
        return []
    return SECRET_PATTERN.findall(value)


def whole_secret(value, prefix=""):
    """Return the variable name if a value is exactly one placeholder after a prefix.

    :param value: a config value, e.g. ``"Bearer ${API_TOKEN}"``
    :type value: str
    :param prefix: text expected before the placeholder, e.g. ``"Bearer "``
    :type prefix: str
    :return: the variable name, e.g. ``"API_TOKEN"``, or None if the value has any other
        shape
    :rtype: str or None
    """
    if not value.startswith(prefix):
        return None
    match = SECRET_PATTERN.fullmatch(value[len(prefix):])
    return match.group(1) if match else None


def add_mcp_args(name, server):
    """Build add-mcp arguments for one server definition.

    Remote servers (with ``url``) map to a URL target plus headers, and local servers
    (with ``command``) map to a command-line target plus environment variables.

    :param name: server name
    :type name: str
    :param server: server definition in generic mcpServers format
    :type server: dict
    :return: add-mcp arguments, without agent selection
    :rtype: list[str]
    """
    if "url" in server:
        args = [server["url"], "--name", name]
        if server.get("type") == "sse":
            args += ["--transport", "sse"]
        for key, value in server.get("headers", {}).items():
            args += ["--header", f"{key}: {value}"]
    else:
        target = shlex.join([server["command"], *server.get("args", [])])
        args = [target, "--name", name]
        for key, value in server.get("env", {}).items():
            args += ["--env", f"{key}={value}"]
    return args


def add_mcp(name, server, agent_args, cwd, env=None):
    """Run add-mcp for one server, with agent-specific arguments.

    :param name: server name
    :type name: str
    :param server: server definition in generic mcpServers format
    :type server: dict
    :param agent_args: agent selection arguments, e.g. ``["--agent", "codex"]``
    :type agent_args: list[str]
    :param cwd: directory to run add-mcp in, used as its project directory
    :type cwd: str
    :param env: environment for add-mcp, defaults to the current environment
    :type env: dict or None
    :raises subprocess.CalledProcessError: if add-mcp fails
    """
    command = [*ADD_MCP, *add_mcp_args(name, server), *agent_args, "--yes"]
    subprocess.run(command, cwd=cwd, env=env, check=True)


def merge_servers(target_servers, staged_servers, managed_keys, user_keys=frozenset(),
                  is_managed=None):
    """Merge staged server definitions into an agent's servers, in place.

    The target mapping is changed in place rather than rebuilt, so format-preserving
    containers (tomlkit tables, ruamel.yaml maps) keep their comments and key order.

    - Servers missing from ``staged_servers`` are removed, unless ``is_managed`` says
      they are not MCP servers, e.g. Goose's own extensions.
    - Servers only in ``staged_servers`` are added as they are.
    - Servers in both are updated field by field: staged fields are written, fields in
      ``managed_keys`` that the staged server no longer has are removed, and any other
      existing field is kept. Fields in ``user_keys`` keep their existing value.

    :param target_servers: the agent's current servers, keyed by server name
    :type target_servers: collections.abc.MutableMapping
    :param staged_servers: the generated servers, keyed by server name
    :type staged_servers: collections.abc.Mapping
    :param managed_keys: server fields written by add-mcp
    :type managed_keys: frozenset[str]
    :param user_keys: server fields where an existing value wins over the staged one
    :type user_keys: frozenset[str]
    :param is_managed: tells whether an existing server is an MCP server this tool may
        remove, defaults to treating every server as one
    :type is_managed: callable or None
    """
    for name in list(target_servers):
        if name in staged_servers:
            continue
        if is_managed is None or is_managed(target_servers[name]):
            del target_servers[name]

    for name, staged_server in staged_servers.items():
        if name not in target_servers:
            target_servers[name] = staged_server
            continue
        server = target_servers[name]
        for key in list(server):
            if key in managed_keys and key not in staged_server:
                del server[key]
        for key, value in staged_server.items():
            if key in user_keys and key in server:
                continue
            server[key] = value


#: Shared helpers passed to agent modules, which cannot import this module directly
#: because it imports them.
MANAGER = types.SimpleNamespace(
    add_mcp=add_mcp,
    merge_servers=merge_servers,
    secret_names=secret_names,
    whole_secret=whole_secret,
)


def default_file_mode():
    """Return the permissions a newly created file gets under the current umask.

    :return: file mode bits, e.g. ``0o644`` under a ``022`` umask
    :rtype: int
    """
    # The umask can only be read by setting it, so set it and put it straight back
    umask = os.umask(0)
    os.umask(umask)
    return 0o666 & ~umask


def write_atomically(path, text, mode):
    """Write text to a file via a temporary file in the same directory, then rename it.

    The rename is atomic, so an interrupted write never leaves a half-written file.

    :param path: file to write, which must not be a symlink since it gets replaced
    :type path: str
    :param text: content to write
    :type text: str
    :param mode: permission bits for the written file
    :type mode: int
    """
    directory = os.path.dirname(path)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=directory, delete=False
    ) as temp_file:
        temp_file.write(text)
    # NamedTemporaryFile creates files readable only by the owner, so set the real mode
    os.chmod(temp_file.name, mode)
    os.replace(temp_file.name, path)


def gen(opts):
    """Generate MCP configs for the selected agents into the stage directory.

    :param opts: parsed arguments with ``source``, ``stage_dir`` and ``agent`` (list of
        agent names, or None for all agents)
    :type opts: argparse.Namespace
    """
    with open(opts.source, encoding="utf-8") as source_file:
        servers = json.load(source_file)["mcpServers"]

    os.makedirs(opts.stage_dir, exist_ok=True)
    for name in opts.agent or AGENTS:
        agent = AGENTS[name]
        with tempfile.TemporaryDirectory() as work_dir:
            generated_text = agent.gen_mcp_config(servers, work_dir, MANAGER)
        staged_path = os.path.join(opts.stage_dir, agent.OUTPUT_NAME)
        with open(staged_path, "w", encoding="utf-8") as staged_file:
            staged_file.write(generated_text)
        print(f"Generated {staged_path}")


def install(opts):
    """Merge an agent's generated MCP config into its local config.

    The merged content is worked out before anything is written, so a failed merge
    leaves the config and its backups untouched.

    :param opts: parsed arguments with ``agent``, ``stage_dir`` and ``target`` (config file
        to update, or None for the agent's local config)
    :type opts: argparse.Namespace
    """
    agent = AGENTS[opts.agent]
    staged_path = os.path.join(opts.stage_dir, agent.OUTPUT_NAME)
    # Resolve symlinks, so a config linked from e.g. a dotfiles repo is updated in place
    # instead of the link being replaced by a regular file
    target_path = os.path.realpath(os.path.expanduser(opts.target or agent.CONFIG_PATH))

    with open(staged_path, encoding="utf-8") as staged_file:
        staged_text = staged_file.read()

    exists = os.path.exists(target_path)
    target_text = ""
    if exists:
        with open(target_path, encoding="utf-8") as target_file:
            target_text = target_file.read()

    merged_text = agent.install_mcp_config(staged_text, target_text, MANAGER)

    if exists:
        mode = os.stat(target_path).st_mode & 0o777
        if not os.path.exists(target_path + ".orig"):
            shutil.copy2(target_path, target_path + ".orig")
        shutil.copy2(target_path, target_path + ".bak")
    else:
        mode = default_file_mode()
        os.makedirs(os.path.dirname(target_path), exist_ok=True)

    write_atomically(target_path, merged_text, mode)
    print(f"Installed {staged_path} into {target_path}")


def main():
    """Parse command-line arguments and run the ``gen`` or ``install`` command."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)

    gen_parser = commands.add_parser(
        "gen", help="generate agent MCP configs into the stage directory"
    )
    gen_parser.add_argument(
        "--agent", action="append", choices=list(AGENTS), help="agent to generate for (repeatable)"
    )
    gen_parser.add_argument("--source", default=DEFAULT_SOURCE)
    gen_parser.add_argument("--stage-dir", default=DEFAULT_STAGE_DIR)
    gen_parser.set_defaults(func=gen)

    install_parser = commands.add_parser(
        "install", help="merge a generated MCP config into an agent's local config"
    )
    install_parser.add_argument("agent", choices=list(AGENTS))
    install_parser.add_argument("--stage-dir", default=DEFAULT_STAGE_DIR)
    install_parser.add_argument(
        "--target", help="config file to update, defaults to the agent's local config"
    )
    install_parser.set_defaults(func=install)

    opts = parser.parse_args()
    try:
        opts.func(opts)
    except ValueError as error:
        # Raised for config the agents cannot express, e.g. an unsupported secret placement
        parser.exit(1, f"error: {error}\n")


if __name__ == "__main__":
    main()
