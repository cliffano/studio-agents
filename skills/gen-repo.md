---
name: gen-repo
description: Generate a repository's code by running `make gen-repo-<component> repo_dir=<repo_dir>` from the automat workspace. Use when the user asks to generate, regenerate, or scaffold a repo with automat/gen-repo.
argument-hint: "[component] [repo_dir]"
---

# Generate Repo

Runs an automat `gen-repo-<component>` Make target against a target repository directory. The target runs an Ansible playbook which in turn runs a container, so it can take a minute or so, and its output arrives in one block when the container exits rather than streaming.

## Inputs

Taken from the skill arguments (`$ARGUMENTS`), in order:

1. `component` — the kind of repo to generate, e.g. `python-lib`, `node-cli`, `tf-module`.
2. `repo_dir` — the repository directory to generate into.

If either is not supplied, ask the user for it before doing anything else. Do not guess a default.

The valid components are the `gen-repo-*` targets in `~/dev/workspace-control/automat/Makefile`. List them with:

```bash
grep -oE '^gen-repo-[a-z0-9-]+' ~/dev/workspace-control/automat/Makefile | sed 's/^gen-repo-//'
```

When asking for `component`, show the user this list. There are more components than `AskUserQuestion` can offer as options, so ask in a plain message with the list.

## Steps

1. **Normalise `component`.** Lowercase it, strip any leading `gen-repo-` prefix, and replace underscores and spaces with hyphens, so `gen-repo-python-lib`, `Python_Lib` and `python lib` all become `python-lib`.
2. **Check `component` is valid.** If the normalised name is not in the component list above, tell the user, show the list, and ask again.
3. **Resolve `repo_dir` to an absolute path.** The command runs from `~/dev/workspace-control/automat/`, so a relative path would be resolved against automat rather than the user's location. Expand `~` and resolve relative paths against the current working directory, e.g. `realpath "<repo_dir>"`.
4. **Check `repo_dir` exists.** If it does not, stop and tell the user rather than letting the playbook fail.
5. **Run the target in the background**, capturing output to a log file so that the large one-shot container dump does not have to be held in the tool result:

   ```bash
   cd ~/dev/workspace-control/automat && \
     set -o pipefail && \
     make gen-repo-<component> repo_dir="<absolute_repo_dir>" 2>&1 | tee "$TMPDIR/gen-repo.log"
   ```

   Call the Bash tool with `run_in_background: true`. The foreground Bash timeout is at most 10 minutes, and a backgrounded command is not subject to it; you are notified automatically when it exits. Do not poll or sleep while waiting.
6. **Report the result** once notified:
   - On success, summarise what was generated (e.g. `git -C <absolute_repo_dir> status --short`) and show the `PLAY RECAP` line from the log.
   - On failure, report the exit status and the relevant error lines from the log (search for `fatal:`, `FAILED!`, `ERROR`, or the last ~50 lines). Do not retry automatically.
