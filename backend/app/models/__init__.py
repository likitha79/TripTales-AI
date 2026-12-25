"""Domain and database models."""

from app.models.embedding import (
    MEMORY_EMBEDDINGS_COLLECTION,
    MemoryEmbeddingDocument,
)
from app.models.image_analysis import (
    IMAGE_ANALYSES_COLLECTION,
    AnalysisStatus,
    ImageAnalysisDocument,
)
from app.models.journal import (
    TRAVEL_JOURNALS_COLLECTION,
    JournalStatus,
    JournalTheme,
    TravelJournalDocument,
)
from app.models.location import (
    MEMORY_LOCATIONS_COLLECTION,
    LocationSource,
    MemoryLocationDocument,
    VerificationStatus,
)
from app.models.memory import MEMORIES_COLLECTION, MemoryDocument, MemoryType
from app.models.story import (
    TRAVEL_STORIES_COLLECTION,
    StoryStatus,
    StoryStyle,
    TravelStoryDocument,
)
from app.models.trip import TRIPS_COLLECTION, TripDocument
from app.models.user import USERS_COLLECTION, UserDocument, normalize_email

__all__ = [
    "IMAGE_ANALYSES_COLLECTION",
    "MEMORIES_COLLECTION",
    "MEMORY_EMBEDDINGS_COLLECTION",
    "MEMORY_LOCATIONS_COLLECTION",
    "TRAVEL_JOURNALS_COLLECTION",
    "TRAVEL_STORIES_COLLECTION",
    "TRIPS_COLLECTION",
    "USERS_COLLECTION",
    "AnalysisStatus",
    "ImageAnalysisDocument",
    "JournalStatus",
    "JournalTheme",
    "LocationSource",
    "MemoryDocument",
    "MemoryEmbeddingDocument",
    "MemoryLocationDocument",
    "MemoryType",
    "StoryStatus",
    "StoryStyle",
    "TravelJournalDocument",
    "TravelStoryDocument",
    "TripDocument",
    "UserDocument",
    "VerificationStatus",
    "normalize_email",
]
