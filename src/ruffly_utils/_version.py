"""Version information for ruffly-utils.

This file is automatically updated during installation to include
the git commit hash. If installed from a non-git source, COMMIT_HASH
will be None.
"""

# This gets populated at install time by _build_version.py
COMMIT_HASH: str | None = "9532173ca7b5813e604be8866fa941d24e5110ba"
REPO_URL = "https://github.com/team/internal-agent-utils"


def get_version_info() -> dict:
    """Get version information."""
    from ruffly_utils import __version__

    return {
        "version": __version__,
        "commit_hash": COMMIT_HASH,
        "repo_url": REPO_URL,
    }
