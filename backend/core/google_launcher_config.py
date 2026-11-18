"""Load the launcher's Google settings without importing unrelated local secrets."""

import os
import shlex
from pathlib import Path


def load_google_launcher_config(path: Path) -> None:
    if not path.is_file():
        return
    allowed = {"GOOGLE_CLIENT_ID", "GOOGLE_CALLBACK_URI"}
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            key, separator, raw_value = line.strip().removeprefix("export ").partition("=")
            key = key.strip()
            if not separator or key not in allowed or key in os.environ:
                continue
            try:
                values = shlex.split(raw_value, comments=True)
            except ValueError:
                raise ValueError(f"Invalid quoting for {key} in local Google configuration") from None
            if len(values) == 1 and values[0]:
                os.environ[key] = values[0]
