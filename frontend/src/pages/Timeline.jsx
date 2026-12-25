import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  Camera,
  Compass,
  FolderOpen,
  Landmark,
  MapPin,
  Mountain,
  Palmtree,
  ShoppingBag,
  Sparkles,
  Trees,
  Utensils,
  Waves,
  X,
} from "lucide-react";
import {
  fetchMemories,
  fetchOrganization,
  organizeTrip,
} from "../api/client.js";
import AuthenticatedThumbnail from "../components/AuthenticatedThumbnail.jsx";
import EmptyState from "../components/EmptyState.jsx";
import ErrorMessage from "../components/ErrorMessage.jsx";
import LoadingState from "../components/LoadingState.jsx";
import PeopleAlbumsSection from "../components/PeopleAlbumsSection.jsx";

const CATEGORY_ORDER = [
  "Nature",
  "Food",
  "Architecture",
  "Sightseeing",
  "Adventure",
  "Beaches",
  "Wildlife",
  "Culture",
  "Shopping",
  "Activities",
];

const CATEGORY_META = {
  Nature: { icon: Trees, accent: "from-[#0D9488] to-[#059669]" },
  Food: { icon: Utensils, accent: "from-[#FF8A3D] to-[#EA580C]" },
  Architecture: { icon: Landmark, accent: "from-[#6366F1] to-[#4338CA]" },
  Sightseeing: { icon: Compass, accent: "from-[#3B82F6] to-[#1D4ED8]" },
  Adventure: { icon: Mountain, accent: "from-[#172554] to-[#0D9488]" },
  Beaches: { icon: Waves, accent: "from-[#06B6D4] to-[#2563EB]" },
  Wildlife: { icon: Palmtree, accent: "from-[#15803D] to-[#0D9488]" },
  Culture: { icon: Sparkles, accent: "from-[#8B5CF6] to-[#DB2777]" },
  Shopping: { icon: ShoppingBag, accent: "from-[#F59E0B] to-[#FF6B6B]" },
  Activities: { icon: Camera, accent: "from-[#FF6B6B] to-[#8B5CF6]" },
};

function dedupeIds(ids) {
  return Array.from(new Set((ids || []).filter(Boolean)));
}

function buildCollections(organization, mediaById) {
  if (!organization) return { places: [], themes: [] };

  const places = [];
  const seenPlaceIds = new Set();

  for (const loc of organization.location_groups || []) {
    if (!loc.is_location_known) continue;
    const rawIds = loc.memory_ids || [];
    const validIds = dedupeIds(rawIds.filter((id) => Boolean(mediaById[id])));
    if (validIds.length === 0) continue;
    const key = `place-${loc.group_id || loc.label}`;
    if (seenPlaceIds.has(key)) continue;
    seenPlaceIds.add(key);
    places.push({
      id: key,
      title: loc.label,
      subtitle: "Place",
      memoryIds: validIds,
      coverMemory: mediaById[validIds[0]],
    });
  }

  const themeBuckets = new Map();

  // Pull from category_groups strictly using known categories returned by backend organizer
  for (const group of organization.category_groups || []) {
    const rawCat = String(group.category || "").trim();
    if (!rawCat || rawCat.toLowerCase() === "uncategorized") continue;
    const canonical =
      CATEGORY_ORDER.find((c) => c.toLowerCase() === rawCat.toLowerCase()) || rawCat;
    const rawIds = (group.memories || []).map((m) =>
      typeof m === "string" ? m : m.memory_id
    );
    const validIds = dedupeIds(rawIds.filter((id) => Boolean(mediaById[id])));
    if (validIds.length === 0) continue;

    if (!themeBuckets.has(canonical)) {
      themeBuckets.set(canonical, []);
    }
    themeBuckets.set(canonical, dedupeIds([...themeBuckets.get(canonical), ...validIds]));
  }

  // Also include non-day category albums if their category wasn't already covered
  for (const album of organization.albums || []) {
    if (album.album_type === "day" || album.album_type === "location") continue;
    if (/^day\s+\d+/i.test(String(album.title || ""))) continue;
    const validIds = dedupeIds((album.memory_ids || []).filter((id) => Boolean(mediaById[id])));
    if (validIds.length === 0) continue;
    const title = String(album.title || "").trim();
    if (!title || themeBuckets.has(title)) continue;
    // Skip redundant bundle if every single photo is already in one of the canonical category buckets
    const alreadyCovered = Array.from(themeBuckets.values()).some(
      (ids) => validIds.every((id) => ids.includes(id))
    );
    if (alreadyCovered) continue;
    themeBuckets.set(title, validIds);
  }

  const themes = [];
  const orderedKeys = [
    ...CATEGORY_ORDER.filter((k) => themeBuckets.has(k)),
    ...Array.from(themeBuckets.keys()).filter((k) => !CATEGORY_ORDER.includes(k)),
  ];

  for (const name of orderedKeys) {
    const ids = themeBuckets.get(name) || [];
    if (ids.length === 0) continue;
    themes.push({
      id: `theme-${name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`,
      title: name,
      subtitle: "Collection",
      category: name,
      memoryIds: ids,
      coverMemory: mediaById[ids[0]],
    });
  }

  return { places, themes };
}

function getMediaUrl(tripId, memory) {
  if (!tripId || !memory?.id) return null;
  if (memory.memory_type === "photo") {
    return `/api/trips/${tripId}/memories/${memory.id}/media`;
  }
  if (
    memory.memory_type === "video" &&
    Array.isArray(memory.metadata?.frames) &&
    memory.metadata.frames.length > 0
  ) {
    return `/api/trips/${tripId}/memories/${memory.id}/media`;
  }
  return null;
}

export default function Timeline({ token, selectedTrip, onNavigate }) {
  const [organization, setOrganization] = useState(null);
  const [memories, setMemories] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [activeCollection, setActiveCollection] = useState(null);
  const [lightboxMemory, setLightboxMemory] = useState(null);

  const loadAlbums = useCallback(async () => {
    if (!token || !selectedTrip) return;
    setLoading(true);
    setError("");
    setActiveCollection(null);
    setLightboxMemory(null);
    try {
      const [memList, orgData] = await Promise.all([
        fetchMemories(token, selectedTrip.id),
        fetchOrganization(token, selectedTrip.id).catch((err) => {
          if (err?.status === 404) return null;
          throw err;
        }),
      ]);
      const mediaOnly = (Array.isArray(memList) ? memList : []).filter(
        (m) => m.memory_type === "photo" || m.memory_type === "video"
      );
      setMemories(mediaOnly);

      if (orgData) {
        setOrganization(orgData);
      } else if (mediaOnly.length > 0) {
        // Automatically build organization behind the scenes without requiring a manual button
        try {
          const generated = await organizeTrip(token, selectedTrip.id);
          setOrganization(generated);
        } catch {
          setOrganization(null);
        }
      } else {
        setOrganization(null);
      }
    } catch (err) {
      setError(err.message || "Failed to load albums.");
    } finally {
      setLoading(false);
    }
  }, [token, selectedTrip]);

  useEffect(() => {
    loadAlbums();
  }, [loadAlbums]);

  const mediaById = useMemo(() => {
    const map = {};
    for (const m of memories) {
      map[m.id] = m;
    }
    return map;
  }, [memories]);

  const { places, themes } = useMemo(
    () => buildCollections(organization, mediaById),
    [organization, mediaById]
  );

  if (!selectedTrip) {
    return (
      <EmptyState
        title="No trip selected"
        description="Select a trip to browse your automatically organized People, Places, and thematic albums."
        actionLabel="Go to My Trips"
        onAction={() => onNavigate("trips")}
      />
    );
  }

  const hasCollections = places.length > 0 || themes.length > 0;

  return (
    <div className="space-y-8 w-full">
      {/* Header Banner */}
      <div className="relative overflow-hidden rounded-3xl bg-gradient-to-r from-[#172554] via-[#0D9488] to-[#FBBF24] p-7 sm:p-9 text-white shadow-xl">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <div className="p-3.5 rounded-2xl bg-white/20 backdrop-blur-xs text-white shadow-sm">
              <FolderOpen className="h-7 w-7" />
            </div>
            <div>
              <h2 className="text-4xl sm:text-[42px] font-extrabold tracking-tight leading-tight">
                Albums
              </h2>
              <p className="text-[17px] font-medium text-white/90 mt-1.5">
                Your trip memories automatically organized by people, places, and moments in{" "}
                {selectedTrip.title}
              </p>
            </div>
          </div>
        </div>
      </div>

      <ErrorMessage message={error} onDismiss={() => setError("")} />

      {/* Active Place / Thematic Album Detail View */}
      {activeCollection ? (
        <section
          aria-label={`${activeCollection.title} album`}
          className="bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#172554]/10 shadow-md space-y-6"
        >
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#172554]/10 pb-4">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setActiveCollection(null)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border-2 border-[#172554]/15 text-[#172554] text-[14px] font-bold hover:bg-[#FFF8EE] cursor-pointer"
              >
                <ArrowLeft className="h-4 w-4" />
                Back to Albums
              </button>
              <div>
                <h3 className="text-[24px] font-extrabold text-[#172554]">
                  {activeCollection.title}
                </h3>
                <p className="text-[14px] font-semibold text-[#0D9488]">
                  {activeCollection.memoryIds.length}{" "}
                  {activeCollection.memoryIds.length === 1 ? "item" : "items"}
                </p>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-5">
            {activeCollection.memoryIds.map((mid) => {
              const mem = mediaById[mid];
              if (!mem) return null;
              const mediaUrl = getMediaUrl(selectedTrip.id, mem);
              return (
                <button
                  key={mid}
                  type="button"
                  onClick={() => setLightboxMemory(mem)}
                  className="group rounded-3xl border-2 border-[#172554]/10 bg-[#FFF8EE]/50 overflow-hidden text-left shadow-sm hover:shadow-lg hover:border-[#0D9488] transition-all cursor-pointer"
                >
                  {mediaUrl && (
                    <AuthenticatedThumbnail
                      token={token}
                      thumbnailUrl={mediaUrl}
                      alt={mem.caption || mem.original_filename || activeCollection.title}
                      className="w-full h-56 object-cover group-hover:scale-[1.03] transition-transform duration-300"
                    />
                  )}
                  <div className="p-4 space-y-1">
                    <p className="text-[15px] font-bold text-[#172554] line-clamp-2">
                      {mem.caption || mem.original_filename || "Travel memory"}
                    </p>
                    {mem.trip_day_date && (
                      <p className="text-[12px] font-semibold text-[#172554]/60">
                        {mem.trip_day_date}
                      </p>
                    )}
                  </div>
                </button>
              );
            })}
          </div>
        </section>
      ) : (
        <div className="space-y-8">
          {/* People Albums (face detection & clustering, preserved fully) */}
          <PeopleAlbumsSection token={token} selectedTrip={selectedTrip} />

          {loading ? (
            <LoadingState message="Loading album collections..." />
          ) : !hasCollections ? (
            <EmptyState
              title="No places or thematic albums yet"
              description="Upload photos with captions or generate AI descriptions in Memory Gallery to discover Places, Nature, Food, Architecture, and other collections automatically."
              actionLabel="Go to Memory Gallery"
              onAction={() => onNavigate("gallery")}
            />
          ) : (
            <>
              {/* Places Albums */}
              {places.length > 0 && (
                <section aria-label="Places albums" className="space-y-4">
                  <div className="flex items-center gap-3">
                    <div className="p-2.5 rounded-2xl bg-[#3B82F6] text-white shadow-xs">
                      <MapPin className="h-5 w-5" />
                    </div>
                    <h3 className="text-[26px] font-extrabold text-[#172554]">Places</h3>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-6">
                    {places.map((place) => {
                      const coverUrl = getMediaUrl(selectedTrip.id, place.coverMemory);
                      return (
                        <button
                          key={place.id}
                          type="button"
                          onClick={() => setActiveCollection(place)}
                          className="group rounded-3xl bg-white border-2 border-[#172554]/10 overflow-hidden shadow-md hover:shadow-xl hover:border-[#3B82F6] transition-all text-left cursor-pointer"
                        >
                          <div className="relative h-56 bg-slate-100 overflow-hidden">
                            {coverUrl ? (
                              <AuthenticatedThumbnail
                                token={token}
                                thumbnailUrl={coverUrl}
                                alt={place.title}
                                className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                              />
                            ) : (
                              <div className="w-full h-full flex items-center justify-center bg-[#EFF6FF] text-[#3B82F6]">
                                <MapPin className="h-10 w-10" />
                              </div>
                            )}
                            <span className="absolute top-3 left-3 px-3 py-1 rounded-full bg-[#172554]/85 text-white text-[12px] font-extrabold">
                              Place
                            </span>
                          </div>
                          <div className="p-5">
                            <h4 className="text-[20px] font-extrabold text-[#172554] truncate">
                              {place.title}
                            </h4>
                            <p className="text-[14px] font-bold text-[#0D9488] mt-1">
                              {place.memoryIds.length}{" "}
                              {place.memoryIds.length === 1 ? "memory" : "memories"}
                            </p>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </section>
              )}

              {/* Thematic & Activity Collections */}
              {themes.length > 0 && (
                <section aria-label="Thematic albums" className="space-y-4">
                  <div className="flex items-center gap-3">
                    <div className="p-2.5 rounded-2xl bg-[#8B5CF6] text-white shadow-xs">
                      <Sparkles className="h-5 w-5" />
                    </div>
                    <h3 className="text-[26px] font-extrabold text-[#172554]">Collections</h3>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-6">
                    {themes.map((album) => {
                      const coverUrl = getMediaUrl(selectedTrip.id, album.coverMemory);
                      const meta = CATEGORY_META[album.category] || {
                        icon: Camera,
                        accent: "from-[#0D9488] to-[#3B82F6]",
                      };
                      const Icon = meta.icon;
                      return (
                        <button
                          key={album.id}
                          type="button"
                          onClick={() => setActiveCollection(album)}
                          className="group rounded-3xl bg-white border-2 border-[#172554]/10 overflow-hidden shadow-md hover:shadow-xl hover:border-[#8B5CF6] transition-all text-left cursor-pointer"
                        >
                          <div className="relative h-56 bg-slate-100 overflow-hidden">
                            {coverUrl ? (
                              <AuthenticatedThumbnail
                                token={token}
                                thumbnailUrl={coverUrl}
                                alt={album.title}
                                className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                              />
                            ) : (
                              <div
                                className={`w-full h-full flex items-center justify-center bg-gradient-to-br ${meta.accent} text-white`}
                              >
                                <Icon className="h-12 w-12" />
                              </div>
                            )}
                            <span
                              className={`absolute top-3 left-3 inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-gradient-to-r ${meta.accent} text-white text-[12px] font-extrabold shadow-xs`}
                            >
                              <Icon className="h-3.5 w-3.5" />
                              {album.title}
                            </span>
                          </div>
                          <div className="p-5">
                            <h4 className="text-[20px] font-extrabold text-[#172554] truncate">
                              {album.title}
                            </h4>
                            <p className="text-[14px] font-bold text-[#0D9488] mt-1">
                              {album.memoryIds.length}{" "}
                              {album.memoryIds.length === 1 ? "memory" : "memories"}
                            </p>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </section>
              )}
            </>
          )}
        </div>
      )}

      {/* Clean Full-Image Lightbox */}
      {lightboxMemory && (
        <div
          className="fixed inset-0 z-50 bg-black/90 flex items-center justify-center p-4 sm:p-8"
          role="dialog"
          aria-modal="true"
          aria-label="Album photo viewer"
          onClick={() => setLightboxMemory(null)}
        >
          <button
            type="button"
            onClick={() => setLightboxMemory(null)}
            className="absolute top-4 right-4 sm:top-6 sm:right-6 z-10 p-2.5 rounded-full bg-white/15 text-white hover:bg-white/25 transition-colors cursor-pointer"
            aria-label="Close photo viewer"
          >
            <X className="h-6 w-6" />
          </button>
          <div
            className="flex items-center justify-center w-full h-full max-w-[94vw] max-h-[90vh]"
            onClick={(e) => e.stopPropagation()}
          >
            <AuthenticatedThumbnail
              token={token}
              thumbnailUrl={getMediaUrl(selectedTrip.id, lightboxMemory)}
              alt={lightboxMemory.caption || lightboxMemory.original_filename || "Album photo"}
              className="max-w-full max-h-[88vh] w-auto h-auto object-contain rounded-lg shadow-2xl"
              placeholderClassName="w-80 h-64 bg-white/10 rounded-xl flex flex-col items-center justify-center gap-2 text-sm text-white/70"
            />
          </div>
        </div>
      )}
    </div>
  );
}
