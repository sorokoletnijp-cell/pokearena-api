"""Выгружает автоматически сгенерированную OpenAPI-спецификацию в openapi.yaml."""

from __future__ import annotations

import sys
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.main import create_app  # noqa: E402


def main() -> int:
    application = create_app()
    specification = application.openapi()
    target = ROOT / "openapi.yaml"
    with target.open("w", encoding="utf-8") as stream:
        yaml.safe_dump(specification, stream, allow_unicode=True, sort_keys=False, width=120)
    operations = sum(
        1
        for path_item in specification.get("paths", {}).values()
        for method in path_item
        if method.lower() in {"get", "post", "put", "patch", "delete"}
    )
    print(f"openapi.yaml сохранён: {operations} операций, {target.stat().st_size} байт")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

