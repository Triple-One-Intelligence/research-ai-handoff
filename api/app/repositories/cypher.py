# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from pathlib import Path

_DIR = Path(__file__).parent / "cypher"


def load(name: str) -> str:
    """Load a Cypher query file from the repository query directory.

    Raises:
        ValueError: If `name` resolves outside the Cypher directory (path traversal).
    """
    path = (_DIR / name).resolve()
    if not path.is_relative_to(_DIR.resolve()):
        raise ValueError(f"Invalid cypher file name: {name!r}")
    return path.read_text()
