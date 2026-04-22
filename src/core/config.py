"""Configuration loader."""

import os
from pathlib import Path
from typing import Any, Dict

import yaml
from dotenv import load_dotenv
from loguru import logger

# Load .env file
load_dotenv()


class Config:
    """Configuration manager."""

    def __init__(self, settings_path: str = None, cities_path: str = None):
        """Load configuration files."""
        if settings_path is None:
            base_dir = Path(__file__).parent.parent.parent
            settings_path = base_dir / "config" / "settings.yaml"
            cities_path = base_dir / "config" / "cities.yaml"

        self.settings = self._load_yaml(settings_path)
        self.cities = self._load_yaml(cities_path)

        # Substitute environment variables
        self._substitute_env_vars(self.settings)

    def _load_yaml(self, path: Path) -> Dict[str, Any]:
        """Load YAML file."""
        with open(path, 'r') as f:
            return yaml.safe_load(f)

    def _substitute_env_vars(self, config: Dict[str, Any]):
        """Recursively substitute ${VAR_NAME} with environment variables."""
        for key, value in config.items():
            if isinstance(value, str) and value.startswith('${') and value.endswith('}'):
                env_var = value[2:-1]
                config[key] = os.environ.get(env_var, value)
                if config[key] == value:
                    logger.warning(f"Environment variable {env_var} not set")
            elif isinstance(value, dict):
                self._substitute_env_vars(value)

    def get(self, key_path: str, default=None):
        """Get config value by dot-separated path."""
        keys = key_path.split('.')
        value = self.settings
        for key in keys:
            if isinstance(value, dict) and key in value:
                value = value[key]
            else:
                return default
        return value

    def get_city(self, city_name: str) -> Dict[str, Any]:
        """Get city configuration."""
        return self.cities.get('cities', {}).get(city_name.lower())

    def get_all_cities(self) -> Dict[str, Dict[str, Any]]:
        """Get all city configurations."""
        return self.cities.get('cities', {})


# Global config instance
_config = None


def get_config() -> Config:
    """Get global config instance."""
    global _config
    if _config is None:
        _config = Config()
    return _config
