from pathlib import Path

from django.conf import settings
from django.core.management import call_command

SCHEMA_FILE = Path(settings.BASE_DIR) / "openapi.yaml"


def test_openapi_schema_file_is_up_to_date(tmp_path):
    """The frontend API client is generated from openapi.yaml, so the file must match the code.

    To update it: docker compose exec backend python manage.py spectacular --file openapi.yaml
    """
    generated = tmp_path / "openapi.yaml"

    # Test settings use a URLconf with test-only endpoints, so the real one is named here.
    call_command(
        "spectacular",
        "--urlconf=config.urls",
        "--validate",
        "--fail-on-warn",
        f"--file={generated}",
    )

    assert generated.read_text() == SCHEMA_FILE.read_text(), "openapi.yaml is out of date"
