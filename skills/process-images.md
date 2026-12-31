---
name: process-images
description: Process a category of images by running `make process-images-<category>` from the automat workspace. Use when the user asks to process, watermark, or sort images (e.g. imageneerium or travel) with automat/process-images.
argument-hint: "[category]"
---

# Process Images

Runs an automat `process-images-<category>` Make target. The target runs an Ansible playbook which in turn runs a container, so it can take a minute or so, and its output arrives in one block when the container exits rather than streaming.

Each category reads images from `~/dev/workspace-control/automat/data/<category>/input/` and writes results to `~/dev/workspace-control/automat/data/<category>/output/`. The Make target creates these directories if they are missing. What a run does to them depends on the category's playbook, `playbooks/process-images-<category>.yaml`: some categories move input images into `output/` and others clear earlier output first. Say so when reporting the result.

## Inputs

Taken from the skill arguments (`$ARGUMENTS`):

1. `category` — the kind of images to process, e.g. `imageneerium`, `travel`.

If it is not supplied, ask the user for it before doing anything else. Do not guess a default.

The valid categories are the `process-images-*` targets in `~/dev/workspace-control/automat/Makefile`. List them with:

```bash
grep -oE '^process-images-[a-z0-9-]+' ~/dev/workspace-control/automat/Makefile | sed 's/^process-images-//'
```

Always read the list from the Makefile rather than relying on the examples above, since new categories are added over time. When asking for `category`, show the user this list. Ask in a plain message with the list rather than with `AskUserQuestion`, so the skill keeps working as the list grows.

## Steps

1. **Normalise `category`.** Lowercase it, strip any leading `process-images-` prefix, and replace underscores and spaces with hyphens, so `process-images-travel`, `Travel` and ` travel ` all become `travel`.
2. **Check `category` is valid.** If the normalised name is not in the category list above, tell the user, show the list, and ask again.
3. **Check there is input.** List the files under `~/dev/workspace-control/automat/data/<category>/input/` (recursively, as some categories use sub-directories). If there are none, stop and tell the user where to put the images rather than running an empty job. If the input directory is missing, show the user the `mkdir -p` line of the target in the Makefile, which names the directories the category expects.
4. **Run the target in the background**, capturing output to a log file so that the large one-shot container dump does not have to be held in the tool result:

   ```bash
   cd ~/dev/workspace-control/automat && \
     set -o pipefail && \
     make process-images-<category> 2>&1 | tee "$TMPDIR/process-images-<category>.log"
   ```

   Call the Bash tool with `run_in_background: true`. The foreground Bash timeout is at most 10 minutes, and a backgrounded command is not subject to it; you are notified automatically when it exits. Do not poll or sleep while waiting.
5. **Report the result** once notified:
   - The playbooks run the processing step with `ignore_errors: true`, so a zero exit status does not by itself mean success. Check the log for `fatal:`, `FAILED!`, `...ignoring`, `ERROR` and `Traceback`, and for a non-empty `stderr_lines` from the processing step, before calling it a success.
   - On success, summarise what was produced (e.g. a count of files per sub-directory under `data/<category>/output/`) and show the `PLAY RECAP` line from the log.
   - On failure, report the exit status and the relevant error lines from the log (the matches above, or the last ~50 lines). Do not retry automatically.
