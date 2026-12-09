"""
config.py

Reads the settings file (config.json).

A configuration file keeps settings such as file paths and default
thresholds OUT of the code. To change where the database lives, or how
strict the shopping-missions are, you edit config.json and do not touch
any Python.

If a setting is missing from the file, a built-in default is used. If a
setting has the wrong type (for example a word where a number is needed),
we stop with a clear message instead of failing later in a confusing way.
"""

import json
import os


class ConfigError(Exception):
    """Raised when the settings file cannot be read or has a bad value."""
    pass


class AppConfig:
    """Holds the program's settings."""

    # Every setting, with its default value. The type of the default is
    # also the type the setting must have.
    DEFAULTS = {
        "raw_csv": "data/raw/Supermarket_dataset_PAI.csv",
        "clean_csv": "data/processed/cleaned_supermarket.csv",
        "database": "data/processed/supermarket.db",
        "schema": "sql/schema.sql",
        "log_file": "outputs/activity.log",
        "export_folder": "outputs/exports",
        "chart_folder": "outputs/charts",
        "top_n": 10,
        "min_together": 20,
        "mission_min_together": 10,
        "mission_min_lift": 1.5,
        "mission_min_size": 3,
    }

    def __init__(self, values=None):
        self.values = dict(self.DEFAULTS)
        if values is not None:
            self.values.update(values)

    @classmethod
    def load(cls, path):
        """Read the settings file. A missing file just means 'use the defaults'."""
        if not os.path.exists(path):
            return cls()

        try:
            with open(path, "r", encoding="utf-8") as file:
                data = json.load(file)
        except json.JSONDecodeError as error:
            raise ConfigError(f"'{path}' is not valid JSON: {error}")
        except OSError as error:
            raise ConfigError(f"Could not read '{path}': {error}")

        if not isinstance(data, dict):
            raise ConfigError(f"'{path}' must contain a JSON object ({{...}}).")

        cls._check_values(data)
        return cls(data)

    @classmethod
    def _check_values(cls, data):
        """Make sure each known setting has the right type and a sensible value."""
        for key, value in data.items():
            if key not in cls.DEFAULTS:
                continue   # unknown settings are ignored

            default = cls.DEFAULTS[key]
            if isinstance(value, bool):
                raise ConfigError(f"Setting '{key}' must not be true/false.")
            if isinstance(default, str):
                if not isinstance(value, str) or value.strip() == "":
                    raise ConfigError(f"Setting '{key}' must be a non-empty piece of text.")
            elif isinstance(default, int):
                if not isinstance(value, int) or value < 1:
                    raise ConfigError(f"Setting '{key}' must be a whole number of 1 or more.")
            else:   # a decimal number such as mission_min_lift
                if not isinstance(value, (int, float)) or value <= 0:
                    raise ConfigError(f"Setting '{key}' must be a number above 0.")

    def get(self, key):
        """Return one setting."""
        if key not in self.values:
            raise ConfigError(f"There is no setting called '{key}'.")
        return self.values[key]
