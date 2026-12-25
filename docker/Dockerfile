# The autopilot watcher's image. Build context: the plugin root (see compose.yaml).

# What every project shares, built once: no build arg is declared here, so no
# project's settings are part of these layers' cache keys.
FROM node:22-bookworm-slim AS base

RUN apt-get update \
 && apt-get install -y --no-install-recommends bash ca-certificates curl git gnupg python3 python3-venv tini \
 && mkdir -p -m 755 /etc/apt/keyrings \
 && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg -o /etc/apt/keyrings/githubcli.gpg \
 && echo "deb [signed-by=/etc/apt/keyrings/githubcli.gpg] https://cli.github.com/packages stable main" > /etc/apt/sources.list.d/github-cli.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends gh \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g @anthropic-ai/claude-code

# python3 runs orch.sh's converted nouns (ADR-0067). The /opt/orch-dev venv holds
# the pinned dev requirements the pytest suite (scripts/test/all.sh) runs on,
# so the image can run the Python tests.
COPY scripts/orch_py/requirements-dev.txt /opt/orch-dev-requirements.txt
RUN python3 -m venv /opt/orch-dev \
 && /opt/orch-dev/bin/pip install --no-cache-dir -r /opt/orch-dev-requirements.txt

# Python 3.9, the plugin's minimum version, with the same dev requirements in a
# venv of its own, for all.sh's pytest-3.9 part alone. bookworm has no package
# for it, so uv installs a prebuilt one: under /opt, since orch cannot read
# root's home, and with no link on PATH, so python3 stays the default for
# everything else. uv is pinned, which also pins the 3.9 build it picks, and is
# removed in the same step, so no layer holds it.
RUN python3 -m venv /tmp/uv \
 && /tmp/uv/bin/pip install --no-cache-dir uv==0.14.0 \
 && export UV_PYTHON_INSTALL_DIR=/opt/python-3.9 UV_NO_CACHE=1 \
 && /tmp/uv/bin/uv python install --no-bin 3.9 \
 && python39="$(/tmp/uv/bin/uv python find --managed-python --no-project 3.9)" \
 && "$python39" -m venv /opt/orch-dev-3.9 \
 && /opt/orch-dev-3.9/bin/pip install --no-cache-dir -r /opt/orch-dev-requirements.txt \
 && rm -rf /tmp/uv

# What is per project or per checkout, on top of the shared base stage. Both
# per-project build args are declared here, each just above the step that uses
# it: changing one reruns that step and the ones after it, never the base stage.
FROM base

# The project's own apt packages, installed before its build command runs. The
# list is unquoted so that it splits into package names.
ARG EXTRA_APT_PACKAGES=""
RUN if [ -n "$EXTRA_APT_PACKAGES" ]; then \
      apt-get update \
        && apt-get install -y --no-install-recommends $EXTRA_APT_PACKAGES \
        && rm -rf /var/lib/apt/lists/*; \
    fi

# Per-project build hook, run as root once the base tools and the project's
# packages are installed. bash, not sh (dash has no pipefail), so a failing
# `curl` in `curl ... | sh` fails the build.
ARG EXTRA_BUILD_COMMAND=""
RUN if [ -n "$EXTRA_BUILD_COMMAND" ]; then \
      bash -eo pipefail -c "$EXTRA_BUILD_COMMAND" \
        || { echo "build failed: EXTRA_BUILD_COMMAND" >&2; exit 1; }; \
    fi

# Claude Code refuses bypassPermissions as root, so the watcher runs as orch.
# The node base image ships a uid-1000 "node" user; drop it so orch can take 1000.
RUN userdel -r node 2>/dev/null; useradd --create-home --shell /bin/bash --uid 1000 orch \
 && mkdir -p /home/orch/repo \
 && chown -R orch:orch /home/orch

COPY --chown=orch:orch . /home/orch/orchestrator-src

USER orch
WORKDIR /home/orch

# Install the plugin from the build context as a local marketplace. There is no
# copy fallback: a failing step fails the build, naming the step.
# /home/orch/orchestrator is a stable link to the installed plugin root.
RUN set -eu; \
    version="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["version"])' /home/orch/orchestrator-src/.claude-plugin/plugin.json)"; \
    installed="/home/orch/.claude/plugins/cache/orchestrator/orchestrator/$version"; \
    claude plugin marketplace add /home/orch/orchestrator-src \
      || { echo "build failed: claude plugin marketplace add" >&2; exit 1; }; \
    claude plugin install orchestrator@orchestrator \
      || { echo "build failed: claude plugin install" >&2; exit 1; }; \
    [ -f "$installed/scripts/orch.sh" ] \
      || { echo "build failed: installed orch.sh not found at $installed/scripts/orch.sh" >&2; exit 1; }; \
    ln -s "$installed" /home/orch/orchestrator

ENV CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
ENV CLAUDE_CODE_DISABLE_FILE_CHECKPOINTING=1
ENV ORCH_SH=/home/orch/orchestrator/scripts/orch.sh

# tini is PID 1: it reaps the orphans reparented to it (finished session
# wrappers and their descendants), which the watcher, waiting only on its own
# tick, never would, and forwards signals to the watcher, its only child.
ENTRYPOINT ["/usr/bin/tini", "--", "python3", "/home/orch/orchestrator/scripts/orch_py/autopilot_container.py"]
