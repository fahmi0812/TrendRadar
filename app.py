"""Flask entrypoint for local runs and the published dashboard."""

from trendradar.app import create_app

app = create_app()
