"""The dashboard's compose project, which orch.autopilot_up brings up: its
names, and its compose file, written anew for each run because its volumes are
those of the autopilots on the machine. The file is JSON, which compose reads
as the YAML it is, and is handed to compose on stdin, so none is left behind.

The container reads the autopilots' repo volumes and nothing else of the
machine. It gets no Docker socket, no token and no autopilot's env file.
"""
from __future__ import annotations

import json
from typing import Sequence

# Where the server looks for the volumes, and its port, unless its environment
# says otherwise. Here and not in orch.dashboard, which takes them from here:
# the server's modules need fcntl, which the up script must run without on
# Windows.
DIRECTORY_DEFAULT = "/autopilots"
PORT_DEFAULT = "8787"

PROJECT = "orch-dashboard"
# The settings file under docker/ whose presence turns the dashboard on. Not
# named .env.<name>, which would make it an autopilot's.
SETTINGS_FILE = "dashboard.env"
# Removes the dashboard's container from any directory: in one that holds
# another project's compose file, the container is an orphan of that file.
REMOVAL = "docker compose -p %s down --remove-orphans" % PROJECT


def repo_volume(project: str) -> str:
    """The name of the repo volume of the autopilot whose compose project is
    <project>: compose.yaml's volume `repo`, as compose names it."""
    return project + "_repo"


def compose_document(projects: Sequence[str]) -> str:
    """The compose file of a dashboard over the autopilots whose compose
    projects are <projects>, its paths relative to docker/. Each one's repo
    volume is mounted where the dashboard looks for it, under the project's
    name."""
    mounts = [{"type": "volume", "source": repo_volume(project),
               "target": "%s/%s" % (DIRECTORY_DEFAULT, project), "read_only": True,
               # Without it Docker fills an empty volume from the image.
               "volume": {"nocopy": True}} for project in projects]
    service = {
        "build": {"context": "..", "dockerfile": "docker/dashboard.Dockerfile"},
        "restart": "unless-stopped",
        # The server as PID 1 would not end on `docker stop`'s SIGTERM.
        "init": True,
        # The user the files in the volumes belong to.
        "user": "1000:1000",
        "env_file": SETTINGS_FILE,
        # These beat the settings file, whose port is the machine's alone.
        "environment": {"ORCH_DASHBOARD_ADDRESS": "0.0.0.0",
                        "ORCH_DASHBOARD_DIR": DIRECTORY_DEFAULT,
                        "ORCH_DASHBOARD_PORT": PORT_DEFAULT},
        "ports": [{"target": int(PORT_DEFAULT), "host_ip": "127.0.0.1",
                   "published": "${ORCH_DASHBOARD_PORT:-%s}" % PORT_DEFAULT}],
        "volumes": mounts,
    }
    # External: they are the autopilots', so removing the dashboard with its
    # volumes leaves them.
    volumes = {repo_volume(project): {"external": True, "name": repo_volume(project)}
               for project in projects}
    return json.dumps({"services": {"dashboard": service}, "volumes": volumes})
