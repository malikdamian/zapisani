"""Messages seen from the client's side: removing her data."""

from clients.removal import Person, clear, on_removal

from .models import Message, MessageStatus


@on_removal
def clear_messages(person: Person) -> None:
    """What was sent, when and for how much stays, without the number and the text. The
    provider's error goes too: it may repeat the address."""
    messages = Message.objects.filter(client__in=person.ids)
    codes = Message.objects.filter(
        tenant=person.tenant, client__isnull=True, recipient__in=person.contacts
    )
    for message in messages.filter(status=MessageStatus.SCHEDULED).select_for_update():
        message.status = MessageStatus.CANCELLED
        message.save()
    for records in (messages, codes):
        clear(records, recipient="", subject="", text="", error="")
