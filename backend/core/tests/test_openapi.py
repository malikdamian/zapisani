from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command

PUBLIC = "--custom-settings=online.schema.PUBLIC_SCHEMA"


@pytest.mark.parametrize(
    ("name", "options"), [("openapi.yaml", []), ("openapi-public.yaml", [PUBLIC])]
)
def test_openapi_schema_file_is_up_to_date(tmp_path, name, options):
    generated = tmp_path / name

    # Test settings use a URLconf with test-only endpoints, so the real one is named here.
    call_command(
        "spectacular",
        "--urlconf=config.urls",
        "--lang=en",
        "--validate",
        "--fail-on-warn",
        f"--file={generated}",
        *options,
    )

    assert generated.read_text() == (Path(settings.BASE_DIR) / name).read_text(), (
        f"{name} is out of date. Run the commands in README.md, 'API client'."
    )
