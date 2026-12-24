from django.db import migrations

# ``client_id`` changes when two client records are merged; ``previous_id`` only becomes empty when
# the previous form is deleted after the retention time.
FROZEN = (
    "tenant_id",
    "signing_id",
    "booking_id",
    "version_id",
    "content",
    "flags",
    "is_minor",
    "guardian_name",
    "guardian_role",
    "signature",
    "guardian_signature",
    "content_hash",
    "signed_on",
    "signed_at",
    "device",
    "handed_over_by_id",
    "created_at",
)

CREATE = f"""
CREATE FUNCTION treatments_signed_form_is_frozen() RETURNS trigger AS $$
BEGIN
    IF ({", ".join(f"OLD.{column}" for column in FROZEN)})
        IS DISTINCT FROM
       ({", ".join(f"NEW.{column}" for column in FROZEN)})
       OR (NEW.previous_id IS NOT NULL AND NEW.previous_id IS DISTINCT FROM OLD.previous_id)
    THEN
        RAISE EXCEPTION 'A signed form cannot be changed (treatments_signedform %)', OLD.id
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER treatments_signed_form_frozen
    BEFORE UPDATE ON treatments_signedform
    FOR EACH ROW EXECUTE FUNCTION treatments_signed_form_is_frozen();
"""

DROP = """
DROP TRIGGER treatments_signed_form_frozen ON treatments_signedform;
DROP FUNCTION treatments_signed_form_is_frozen();
"""


class Migration(migrations.Migration):
    dependencies = [("treatments", "0004_signed_form")]

    operations = [migrations.RunSQL(CREATE, DROP)]
