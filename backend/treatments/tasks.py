from celery import shared_task

from .models import SignedForm
from .signed_form_pdf import stored_pdf


@shared_task
def make_signed_form_pdf(form_id: int) -> None:
    """Right after signing. A form without its PDF gets one when somebody opens it."""
    stored_pdf(SignedForm.objects.get(pk=form_id))
