# The dashboard's image: Python and the plugin's package, nothing else. Build
# context: the plugin root. scripts/autopilot-up.py builds and runs it, with
# the compose file scripts/orch_py/orch/dashboard_compose.py writes.
FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1

# The checkout's own layout: the package finds the plugin manifest by it. The
# files keep their modes, so uid 1000 has to own them to be sure to read them.
WORKDIR /opt/orchestrator
COPY --chown=1000:1000 .claude-plugin/plugin.json .claude-plugin/plugin.json
COPY --chown=1000:1000 scripts/orch_py/dashboard.py scripts/orch_py/dashboard.py
COPY --chown=1000:1000 scripts/orch_py/orch scripts/orch_py/orch

# Where the volumes are mounted, there even when no autopilot has one yet.
RUN mkdir /autopilots

# The user the files in the volumes belong to.
USER 1000:1000

ENTRYPOINT ["python3", "scripts/orch_py/dashboard.py"]
