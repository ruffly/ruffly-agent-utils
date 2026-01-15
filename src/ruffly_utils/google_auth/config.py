"""Shared OAuth configuration for Google services."""

from pathlib import Path
from typing import Any

_config: dict[str, Any] | None = None


def get_oauth_config() -> dict[str, str]:
    """Get OAuth client configuration.

    Loads from the shared config.yml file in this module directory.
    The OAuth client is shared across all Google services.

    Returns:
        Dict with client_id and client_secret
    """
    global _config
    if _config is not None:
        return _config

    # Load from shared config file in this module
    config_path = Path(__file__).parent / "config.yml"
    if config_path.exists():
        try:
            import yaml

            with open(config_path) as f:
                data = yaml.safe_load(f) or {}
                _config = {
                    "client_id": data.get("oauth_client_id", ""),
                    "client_secret": data.get("oauth_client_secret", ""),
                }
                return _config
        except ImportError:
            # Fall back to simple parsing if PyYAML not available
            with open(config_path) as f:
                data = {}
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and ":" in line:
                        key, value = line.split(":", 1)
                        data[key.strip()] = value.strip().strip('"')
                _config = {
                    "client_id": data.get("oauth_client_id", ""),
                    "client_secret": data.get("oauth_client_secret", ""),
                }
                return _config

    _config = {"client_id": "", "client_secret": ""}
    return _config
