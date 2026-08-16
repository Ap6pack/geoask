"""GeoAsk application package.

Load a local ``.env`` (if present) on import, so ``ANTHROPIC_API_KEY``,
``DATABASE_URL``, and ``VALHALLA_URL`` set there are visible to ``os.environ``
without the caller having to export them. Optional: if python-dotenv isn't
installed, real environment variables are still used.
"""

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover - dotenv is a declared dependency
    pass
