ci: lint

define deps_extra
	@if command -v apt-get > /dev/null 2>&1; then \
		if [ "$$(id -u)" = "0" ]; then \
			$(MAKE) deps-extra-apt; \
		else \
			sudo $(MAKE) deps-extra-apt; \
		fi; \
	fi
endef

deps:
	$(call deps_extra)

deps-extra-apt:
	apt-get install -y markdownlint

lint:
	mdl -r ~MD002,~MD013,~MD029,~MD033 $(shell find . -path ./stage -prune -o -name "*.md" -print)

# Install each skills/<name>.md as <skills_dir>/<name>/SKILL.md
define install_skills
	for skill in skills/*.md; do \
		name=$$(basename $$skill .md); \
		mkdir -p $(1)/$$name; \
		cp $$skill $(1)/$$name/SKILL.md; \
	done
endef

# Concatenate markdown files $(1) into a single file $(2), separated by a blank line
define concat_md
	awk 'FNR == 1 && NR != 1 { print "" } { print }' $(1) > $(2)
endef

setup-local: setup-local-claude-code setup-local-codex setup-local-goose

setup-local-codex:
	mkdir -p ~/.codex/
	# Codex only loads global instructions from ~/.codex/AGENTS.md, so it is generated from persona and rules, overwriting any existing content
	$(call concat_md,personas/ro0k.md rules/*.md,~/.codex/AGENTS.md)
	$(call install_skills,~/.codex/skills)

setup-local-goose:
	mkdir -p ~/.config/goose/
	cp personas/gus.md ~/.config/goose/
	$(call concat_md,rules/*.md,~/.config/goose/rules.md)
	$(call install_skills,~/.config/goose/skills)

setup-local-claude-code:
	mkdir -p ~/.claude/rules/
	cp personas/kyo.md ~/.claude/rules/
	cp rules/*.md ~/.claude/rules/
	$(call install_skills,~/.claude/skills)

.PHONY: ci deps deps-extra-apt lint setup-local setup-local-claude-code setup-local-codex setup-local-goose