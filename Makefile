ci: lint

define python_venv
	. .venv/bin/activate && $(1)
endef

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
	python3 -m venv .venv
	$(call python_venv,python3 -m pip install -r requirements.txt)

deps-upgrade:
	python3 -m venv .venv
	$(call python_venv,python3 -m pip install -r requirements-dev.txt)
	$(call python_venv,pip-compile --upgrade)

deps-extra-apt:
	apt-get install -y markdownlint

rmdeps:
	rm -rf .venv

lint:
	mdl -r ~MD002,~MD013,~MD029,~MD033 $(shell find . -path ./stage -prune -o -name "*.md" -print)
	PYTHONPATH=scripts pylint scripts/mcp_config_manager.py scripts/agents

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

# Generate agent $(1)'s MCP config into stage/, then merge it into the agent's local config
define install_mcp_config
	python3 scripts/mcp_config_manager.py gen --agent $(1)
	python3 scripts/mcp_config_manager.py install $(1)
endef

setup-local: setup-local-claude-code setup-local-codex setup-local-goose

setup-local-codex:
	mkdir -p ~/.codex/
	# Codex only loads global instructions from ~/.codex/AGENTS.md, so it is generated from persona and rules, overwriting any existing content
	$(call concat_md,personas/ro0k.md rules/*.md,~/.codex/AGENTS.md)
	$(call install_skills,~/.agents/skills)
	$(call install_mcp_config,codex)

setup-local-goose:
	mkdir -p ~/.config/goose/
	# Goose loads ~/.config/goose/AGENTS.md as global hints by default, so it is generated from persona and rules, overwriting any existing content
	$(call concat_md,personas/gus.md rules/*.md,~/.config/goose/AGENTS.md)
	$(call install_skills,~/.agents/skills)
	$(call install_mcp_config,goose)

setup-local-claude-code:
	mkdir -p ~/.claude/rules/
	cp personas/kyo.md ~/.claude/rules/
	cp rules/*.md ~/.claude/rules/
	$(call install_skills,~/.claude/skills)
	$(call install_mcp_config,claude-code)

gen-mcp-config:
	python3 scripts/mcp_config_manager.py gen

start-local-mcp-proxy:
	docker compose -f tools/studio-konoha/docker-compose.yaml up -d

stop-local-mcp-proxy:
	docker compose -f tools/studio-konoha/docker-compose.yaml down

.PHONY: ci deps deps-extra-apt gen-mcp-config lint setup-local setup-local-claude-code setup-local-codex setup-local-goose start-local-mcp-proxy stop-local-mcp-proxy