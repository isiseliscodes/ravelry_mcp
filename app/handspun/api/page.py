"""The read-only web page that shows all handspun projects."""

from collections.abc import Iterable
from html import escape
from urllib.parse import quote

from app.handspun.constants import HANDSPUN_PAGE_URL, PROJECT_STATUSES
from app.handspun.domain import HandspunProject

_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Handspun projects</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ font: 16px/1.5 system-ui, sans-serif; max-width: 45rem;
  margin: 2rem auto; padding: 0 1rem; }}
article {{ border-top: 1px solid #8888; padding: 1rem 0; }}
h2, p {{ margin: 0; overflow-wrap: anywhere; }}
h2 {{ font-size: 1.2rem; }}
dl {{ display: grid; grid-template-columns: 8rem 1fr; gap: .25rem 1rem;
  margin: .75rem 0 0; }}
dt {{ opacity: .75; }}
dd {{ margin: 0; white-space: pre-line; overflow-wrap: anywhere; }}
</style>
</head>
<body>
<h1>Handspun projects ({count})</h1>
{projects}
</body>
</html>
"""


def render_projects_page(projects: list[HandspunProject]) -> str:
    """Return the page as HTML, with the projects in the given order."""
    articles = "\n".join(_render_project(project) for project in projects)
    return _PAGE.format(
        count=len(projects), projects=articles or "<p>No handspun projects yet.</p>"
    )


def _render_project(project: HandspunProject) -> str:
    status = PROJECT_STATUSES[project.project_status_id]
    mark = "Synchronized with Ravelry" if project.synchronized else "Not synchronized"
    details = "".join(
        f"<dt>{label}</dt><dd>{escape(value)}</dd>"
        for label, value in _filled_details(project)
    )
    return (
        f"<article><h2>{_render_name(project)}</h2>"
        f"<p>{status} · {project.progress}% · {mark}</p>"
        f"<dl>{details}</dl></article>"
    )


def _render_name(project: HandspunProject) -> str:
    """Return the name, linked to the project's page on Ravelry if it is known."""
    name = escape(project.name)
    if project.ravelry_id is None:
        return name
    url = HANDSPUN_PAGE_URL.format(
        username=quote(project.username, safe=""), ravelry_id=project.ravelry_id
    )
    return f'<a href="{url}">{name}</a>'


def _filled_details(project: HandspunProject) -> Iterable[tuple[str, str]]:
    """Yield the label and text of each field that has a value."""
    grist = project.grist and f"{project.grist:.10g} yards per pound"
    values = {
        "Started": project.started,
        "Completed": project.completed,
        "Plies": project.plies,
        "Twist": project.twist_direction,
        "WPI": project.wpi,
        "Grist": grist,
        "Tools": ", ".join(project.tools),
        "Skeins": ", ".join(project.skein_names),
        "Fiber stash ID": project.fiber_stash_id,
        "Yarn stash ID": project.stash_id,
        "Notes": project.notes,
    }
    return ((label, str(value)) for label, value in values.items() if value)
