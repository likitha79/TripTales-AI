import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Award,
  CalendarDays,
  Eye,
  ImagePlus,
  RefreshCw,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import {
  acceptHighlight,
  fetchHighlights,
  fetchMemories,
  generateHighlights,
  rejectHighlight,
} from "../api/client.js";
import AuthenticatedThumbnail from "../components/AuthenticatedThumbnail.jsx";
import EmptyState from "../components/EmptyState.jsx";
import ErrorMessage from "../components/ErrorMessage.jsx";
import LoadingState from "../components/LoadingState.jsx";

export default function Highlights({ token, selectedTrip, onNavigate }) {
  const [data, setData] = useState(null);
  const [photos, setPhotos] = useState([]);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [busyMemoryId, setBusyMemoryId] = useState("");
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [viewingItem, setViewingItem] = useState(null);
  const [showAddModal, setShowAddModal] = useState(false);

  const loadHighlights = useCallback(async () => {
    if (!token || !selectedTrip) return;
    setLoading(true);
    setError("");
    try {
      const [highlightRes, photoList] = await Promise.all([
        fetchHighlights(token, selectedTrip.id).catch((err) => {
          if (err.status === 404) return null;
          throw err;
        }),
        fetchMemories(token, selectedTrip.id, "photo").catch(() => []),
      ]);
      setData(highlightRes);
      setPhotos(Array.isArray(photoList) ? photoList : []);
    } catch (err) {
      setError(err.message || "Failed to load AI Best Moments.");
    } finally {
      setLoading(false);
    }
  }, [token, selectedTrip]);

  useEffect(() => {
    loadHighlights();
  }, [loadHighlights]);

  const photosById = useMemo(() => {
    const map = {};
    for (const p of photos) {
      map[p.id] = p;
    }
    return map;
  }, [photos]);

  const activeHighlightIds = useMemo(() => {
    const ids = new Set();
    if (data?.days) {
      for (const day of data.days) {
        for (const item of day.recommended || []) {
          ids.add(item.memory_id);
        }
      }
    }
    return ids;
  }, [data]);

  const availableGalleryPhotos = useMemo(
    () => photos.filter((p) => !activeHighlightIds.has(p.id)),
    [photos, activeHighlightIds]
  );

  const visibleDays = useMemo(
    () => (data?.days || []).filter((day) => (day.recommended || []).length > 0),
    [data]
  );

  async function handleGenerate() {
    if (!selectedTrip) return;
    setGenerating(true);
    setError("");
    setFeedback("");
    try {
      const res = await generateHighlights(token, selectedTrip.id, 3);
      setData(res);
      setFeedback("AI Best Moments updated while preserving your selections.");
    } catch (err) {
      setError(err.message || "Failed to generate AI Best Moments.");
    } finally {
      setGenerating(false);
    }
  }

  async function handleRemove(memoryId) {
    setBusyMemoryId(memoryId);
    setError("");
    setFeedback("");
    try {
      await rejectHighlight(token, selectedTrip.id, memoryId);
      const updated = await fetchHighlights(token, selectedTrip.id);
      setData(updated);
      setFeedback("Photo removed from AI Best Moments.");
    } catch (err) {
      setError(err.message || "Failed to remove photo from highlights.");
    } finally {
      setBusyMemoryId("");
    }
  }

  async function handleAddPhoto(memoryId) {
    setBusyMemoryId(memoryId);
    setError("");
    setFeedback("");
    try {
      await acceptHighlight(token, selectedTrip.id, memoryId);
      const updated = await fetchHighlights(token, selectedTrip.id);
      setData(updated);
      setFeedback("Photo added to AI Best Moments.");
    } catch (err) {
      setError(err.message || "Failed to add photo to highlights.");
    } finally {
      setBusyMemoryId("");
    }
  }

  if (!selectedTrip) {
    return (
      <EmptyState
        title="No trip selected"
        description="Select a trip to view your AI Best Moments."
        actionLabel="Go to My Trips"
        onAction={() => onNavigate("trips")}
      />
    );
  }

  return (
    <div className="space-y-8 w-full">
      <div className="relative overflow-hidden rounded-3xl bg-gradient-to-r from-[#172554] via-[#0D9488] to-[#FBBF24] p-7 sm:p-9 text-white shadow-xl">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <div className="p-3.5 rounded-2xl bg-white/20 backdrop-blur-xs text-white shadow-sm">
              <Award className="h-7 w-7" />
            </div>
            <div>
              <h2 className="text-4xl sm:text-[42px] font-extrabold tracking-tight leading-tight">
                AI Best Moments
              </h2>
              <p className="text-[17px] font-medium text-white/90 mt-1.5">
                Your most memorable travel moments, selected by AI.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => setShowAddModal(true)}
              disabled={photos.length === 0}
              className="inline-flex items-center gap-2 px-5 py-3 rounded-2xl bg-white/20 backdrop-blur-xs text-white text-[15px] font-bold hover:bg-white/30 disabled:opacity-50 border border-white/30 transition-colors cursor-pointer"
            >
              <ImagePlus className="h-4 w-4" />
              Add to Highlights
            </button>

            <button
              type="button"
              onClick={handleGenerate}
              disabled={generating}
              className="inline-flex items-center gap-2 px-6 py-3 rounded-2xl bg-white text-[#172554] text-[15px] font-extrabold hover:bg-[#FFF8EE] disabled:opacity-50 shadow-md transition-colors cursor-pointer"
            >
              {generating ? (
                <RefreshCw className="h-4 w-4 animate-spin" />
              ) : (
                <Sparkles className="h-4 w-4 text-[#0D9488]" />
              )}
              {generating ? "Updating..." : "Regenerate Highlights"}
            </button>
          </div>
        </div>
      </div>

      <ErrorMessage message={error} />

      {feedback && (
        <div className="p-4 rounded-2xl bg-[#ECFDF5] border-2 border-[#0D9488]/30 text-[#172554] text-[15px] font-bold flex items-center justify-between gap-3">
          <span>{feedback}</span>
          <button
            type="button"
            onClick={() => setFeedback("")}
            className="p-1 rounded-lg hover:bg-[#0D9488]/10 text-[#172554]/70"
            aria-label="Dismiss notification"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {loading ? (
        <LoadingState label="Finding your best travel moments..." />
      ) : visibleDays.length === 0 ? (
        <EmptyState
          title="No AI Best Moments yet"
          description="Let AI select your sharpest, most scenic, and most representative photos from each day, or add photos manually from your gallery."
          actionLabel="Generate AI Best Moments"
          onAction={handleGenerate}
        />
      ) : (
        <div className="space-y-8">
          {visibleDays.map((day) => (
            <section
              key={day.day_number}
              className="bg-white rounded-3xl border-2 border-[#0D9488]/20 p-6 sm:p-8 shadow-md space-y-6"
            >
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#172554]/10 pb-4">
                <div className="flex items-center gap-3">
                  <div className="p-2.5 rounded-xl bg-[#FFF8EE] text-[#0D9488] border border-[#0D9488]/20">
                    <CalendarDays className="h-5 w-5" />
                  </div>
                  <h3 className="text-[24px] font-extrabold text-[#172554]">
                    Day {day.day_number} • {day.travel_date}
                  </h3>
                </div>
                <span className="px-4 py-1.5 rounded-full bg-[#FFF8EE] border border-[#FBBF24]/40 text-[#172554] text-[14px] font-bold">
                  {day.recommended.length}{" "}
                  {day.recommended.length === 1 ? "moment" : "moments"}
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
                {day.recommended.map((item) => {
                  const photo = photosById[item.memory_id];
                  const isBusy = busyMemoryId === item.memory_id;
                  const isUserSelected = item.user_selection_status === "accepted";

                  return (
                    <article
                      key={item.memory_id}
                      className="group rounded-3xl border-2 border-[#172554]/10 bg-[#FFF8EE]/50 overflow-hidden flex flex-col justify-between shadow-sm hover:shadow-lg transition-shadow"
                    >
                      <div>
                        <div className="relative bg-[#172554]/5 overflow-hidden">
                          <AuthenticatedThumbnail
                            token={token}
                            thumbnailUrl={`/api/trips/${selectedTrip.id}/memories/${item.memory_id}/media`}
                            alt={
                              photo?.caption ||
                              photo?.original_filename ||
                              `Day ${day.day_number} highlight`
                            }
                            className="w-full h-72 object-cover group-hover:scale-[1.02] transition-transform duration-300"
                          />
                          <div className="absolute top-3 left-3">
                            <span
                              className={`px-3 py-1 rounded-full text-[12px] font-extrabold shadow-sm ${
                                isUserSelected
                                  ? "bg-[#0D9488] text-white"
                                  : "bg-[#172554]/85 text-[#FBBF24]"
                              }`}
                            >
                              {isUserSelected ? "Selected by you" : "AI Pick"}
                            </span>
                          </div>
                        </div>

                        <div className="p-5 space-y-3">
                          <p className="text-[16px] font-bold text-[#172554] line-clamp-2">
                            {photo?.caption ||
                              photo?.original_filename ||
                              `Travel Moment • Day ${day.day_number}`}
                          </p>

                          {item.reasons?.length > 0 && (
                            <div className="space-y-1.5">
                              <p className="text-[12px] font-extrabold uppercase tracking-wider text-[#0D9488]">
                                Why it was chosen
                              </p>
                              <ul className="space-y-1 text-[14px] font-medium text-[#172554]/80">
                                {item.reasons.map((reason, idx) => (
                                  <li key={idx} className="flex items-start gap-2">
                                    <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-[#FF8A3D] shrink-0" />
                                    <span>{reason}</span>
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </div>
                      </div>

                      <div className="px-5 pb-5 pt-2 flex flex-wrap gap-2.5">
                        <button
                          type="button"
                          onClick={() =>
                            setViewingItem({
                              item,
                              photo,
                              dayNumber: day.day_number,
                              travelDate: day.travel_date,
                            })
                          }
                          className="flex-1 inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-white border-2 border-[#172554]/15 text-[#172554] text-[14px] font-bold hover:border-[#0D9488] hover:text-[#0D9488] transition-colors cursor-pointer"
                        >
                          <Eye className="h-4 w-4" />
                          View Photo
                        </button>

                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleRemove(item.memory_id)}
                          className="flex-1 inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#FFF1F2] border-2 border-[#FF6B6B]/30 text-[#BE123C] text-[14px] font-bold hover:bg-[#FFE4E6] disabled:opacity-50 transition-colors cursor-pointer"
                        >
                          <Trash2 className="h-4 w-4" />
                          {isBusy ? "Removing..." : "Remove from Highlights"}
                        </button>
                      </div>
                    </article>
                  );
                })}
              </div>
            </section>
          ))}
        </div>
      )}

      {viewingItem && (
        <div
          className="fixed inset-0 z-50 bg-black/90 flex items-center justify-center p-4 sm:p-8"
          role="dialog"
          aria-modal="true"
          aria-label="View Highlight Photo"
          onClick={() => setViewingItem(null)}
        >
          <button
            type="button"
            onClick={() => setViewingItem(null)}
            className="absolute top-4 right-4 sm:top-6 sm:right-6 z-10 p-2.5 rounded-full bg-white/15 text-white hover:bg-white/25 transition-colors cursor-pointer"
            aria-label="Close photo preview"
          >
            <X className="h-6 w-6" />
          </button>
          <div
            className="flex items-center justify-center w-full h-full max-w-[94vw] max-h-[90vh]"
            onClick={(e) => e.stopPropagation()}
          >
            <AuthenticatedThumbnail
              token={token}
              thumbnailUrl={`/api/trips/${selectedTrip.id}/memories/${viewingItem.item.memory_id}/media`}
              alt={viewingItem.photo?.caption || viewingItem.photo?.original_filename || "Highlight photo"}
              className="max-w-full max-h-[88vh] w-auto h-auto object-contain rounded-lg shadow-2xl"
              placeholderClassName="w-80 h-64 bg-white/10 rounded-xl flex flex-col items-center justify-center gap-2 text-sm text-white/70"
            />
          </div>
        </div>
      )}

      {showAddModal && (
        <div
          className="fixed inset-0 z-50 bg-[#172554]/75 backdrop-blur-xs flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Add Photo to Highlights"
        >
          <div className="bg-white rounded-3xl max-w-3xl w-full max-h-[85vh] flex flex-col overflow-hidden shadow-2xl">
            <div className="flex items-center justify-between px-6 py-5 border-b border-[#172554]/10">
              <div>
                <h4 className="text-[22px] font-extrabold text-[#172554]">
                  Add to Highlights
                </h4>
                <p className="text-[14px] font-medium text-[#172554]/70">
                  Choose any photograph from {selectedTrip.title} to feature in AI Best Moments.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowAddModal(false)}
                className="p-2 rounded-xl bg-[#FFF8EE] text-[#172554] hover:bg-[#FFE4E6] cursor-pointer"
                aria-label="Close add photo dialog"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="p-6 overflow-y-auto space-y-4">
              {availableGalleryPhotos.length === 0 ? (
                <p className="text-[16px] font-medium text-[#172554]/70 text-center py-8">
                  All uploaded photos from this trip are already in your Best Moments.
                </p>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  {availableGalleryPhotos.map((photo) => {
                    const isBusy = busyMemoryId === photo.id;
                    return (
                      <div
                        key={photo.id}
                        className="rounded-2xl border-2 border-[#172554]/10 bg-[#FFF8EE]/50 overflow-hidden flex flex-col justify-between"
                      >
                        <AuthenticatedThumbnail
                          token={token}
                          thumbnailUrl={`/api/trips/${selectedTrip.id}/memories/${photo.id}/media`}
                          alt={photo.caption || photo.original_filename || "Gallery photo"}
                          className="w-full h-44 object-cover"
                        />
                        <div className="p-4 flex items-center justify-between gap-3">
                          <div className="min-w-0">
                            <p className="text-[14px] font-bold text-[#172554] truncate">
                              {photo.caption || photo.original_filename || "Trip Photo"}
                            </p>
                            {photo.trip_day_date && (
                              <p className="text-[12px] font-medium text-[#172554]/60">
                                {photo.trip_day_date}
                              </p>
                            )}
                          </div>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleAddPhoto(photo.id)}
                            className="shrink-0 px-4 py-2 rounded-xl bg-[#0D9488] text-white text-[13px] font-bold hover:bg-[#0F766E] disabled:opacity-50 cursor-pointer"
                          >
                            {isBusy ? "Adding..." : "Add"}
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
