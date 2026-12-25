"""Controller functions for Module 8: Digital Travel Journal and PDF Export."""

from app.schemas.journal import (
    JournalCreateRequest,
    JournalPhotoAddRequest,
    JournalUpdateRequest,
    TravelJournalResponse,
)
from app.services.journal.journal_service import JournalService


def create_trip_journal(
    trip_id: str,
    user_id: str,
    payload: JournalCreateRequest,
    journal_service: JournalService,
) -> TravelJournalResponse:
    """Coordinate creating a digital travel journal for an owned trip."""
    return journal_service.create_journal(trip_id, user_id, payload)


def list_trip_journals(
    trip_id: str,
    user_id: str,
    journal_service: JournalService,
) -> list[TravelJournalResponse]:
    """Coordinate listing digital journals for an owned trip."""
    return journal_service.list_journals(trip_id, user_id)


def get_trip_journal(
    trip_id: str,
    journal_id: str,
    user_id: str,
    journal_service: JournalService,
) -> TravelJournalResponse:
    """Coordinate retrieving/previewing a digital travel journal."""
    return journal_service.get_journal(trip_id, journal_id, user_id)


def update_trip_journal(
    trip_id: str,
    journal_id: str,
    user_id: str,
    payload: JournalUpdateRequest,
    journal_service: JournalService,
) -> TravelJournalResponse:
    """Coordinate customizing a digital travel journal."""
    return journal_service.update_journal(trip_id, journal_id, user_id, payload)


def add_journal_photo(
    trip_id: str,
    journal_id: str,
    user_id: str,
    payload: JournalPhotoAddRequest,
    journal_service: JournalService,
) -> TravelJournalResponse:
    """Coordinate adding a photo memory to a journal."""
    return journal_service.add_photo(trip_id, journal_id, user_id, payload)


def remove_journal_photo(
    trip_id: str,
    journal_id: str,
    memory_id: str,
    user_id: str,
    journal_service: JournalService,
) -> TravelJournalResponse:
    """Coordinate removing a photo from a journal."""
    return journal_service.remove_photo(trip_id, journal_id, memory_id, user_id)


def export_trip_journal_pdf(
    trip_id: str,
    journal_id: str,
    user_id: str,
    journal_service: JournalService,
) -> tuple[bytes, str]:
    """Coordinate generating and returning a downloadable journal PDF."""
    return journal_service.export_pdf(trip_id, journal_id, user_id)


def delete_trip_journal(
    trip_id: str,
    journal_id: str,
    user_id: str,
    journal_service: JournalService,
) -> None:
    """Coordinate deleting a digital travel journal."""
    journal_service.delete_journal(trip_id, journal_id, user_id)
