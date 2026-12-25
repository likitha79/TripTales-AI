import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CalendarDays,
  CheckCircle2,
  Database,
  Images,
  MapPin,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import {
  analyzeMemory,
  deleteMemory,
  fetchEmbeddingStatus,
  fetchMemories,
  fetchMemoryAnalysis,
  indexTripEmbeddings,
  rebuildTripEmbeddings,
  searchTripMemories,
  updateMemoryNote,
} from "../api/client.js";
import AuthenticatedThumbnail from "../components/AuthenticatedThumbnail.jsx";
import EmptyState from "../components/EmptyState.jsx";
import ErrorMessage from "../components/ErrorMessage.jsx";
import LoadingState from "../components/LoadingState.jsx";
import MemoryCard from "../components/MemoryCard.jsx";
import { buildTripDays } from "./UploadMemories.jsx";

function getSortableTimestamp(memory) {
  const captured = memory?.metadata?.captured_at;
  if (typeof captured === "string" && captured.trim()) {
    const parsed = Date.parse(captured);
    if (!Number.isNaN(parsed)) return parsed;
  }
  if (typeof memory?.created_at === "string" && memory.created_at.trim()) {
    const parsed = Date.parse(memory.created_at);
    if (!Number.isNaN(parsed)) return parsed;
  }
  return 0;
}

function sortMemoriesChronologically(items) {
  return [...items].sort((a, b) => {
    const diff = getSortableTimestamp(a) - getSortableTimestamp(b);
    if (diff !== 0) return diff;
    return String(a.id || "").localeCompare(String(b.id || ""));
  });
}

export function groupMemoriesByDay(trip, memories, isFiltered = false) {
  const tripDays = buildTripDays(trip?.start_date, trip?.end_date);
  const buckets = new Map();
  const dateToDayNumber = new Map();

  for (const day of tripDays) {
    buckets.set(day.dayNumber, []);
    dateToDayNumber.set(day.date, day.dayNumber);
  }

  const unassigned = [];
  for (const mem of memories) {
    let targetDay = null;
    if (mem.trip_day_number != null && buckets.has(mem.trip_day_number)) {
      targetDay = mem.trip_day_number;
    } else if (mem.trip_day_date && dateToDayNumber.has(mem.trip_day_date)) {
      targetDay = dateToDayNumber.get(mem.trip_day_date);
    }

    if (targetDay !== null) {
      buckets.get(targetDay).push(mem);
    } else {
      unassigned.push(mem);
    }
  }

  const sections = [];
  for (const day of tripDays) {
    const dayMemories = sortMemoriesChronologically(buckets.get(day.dayNumber) || []);
    if (isFiltered && dayMemories.length === 0) {
      continue;
    }
    sections.push({
      key: `day-${day.dayNumber}`,
      title: day.label,
      memories: dayMemories,
    });
  }

  if (unassigned.length > 0) {
    sections.push({
      key: "unassigned",
      title: "Unassigned Memories",
      memories: sortMemoriesChronologically(unassigned),
    });
  }

  return sections;
}

export default function MemoryGallery({ token, selectedTrip, onNavigate }) {
  const [memories, setMemories] = useState([]);
  const [analyses, setAnalyses] = useState({});
  const [filterType, setFilterType] = useState("");
  const [loading, setLoading] = useState(false);
  const [analyzingId, setAnalyzingId] = useState("");
  const [confirmDeleteMemory, setConfirmDeleteMemory] = useState(null);
  const [lightboxItem, setLightboxItem] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [statusMessage, setStatusMessage] = useState("");
  const [error, setError] = useState("");

  // Integrated Semantic Search state
  const [mode, setMode] = useState("browse"); // "browse" | "search"
  const [searchQuery, setSearchQuery] = useState("");
  const [activeQuery, setActiveQuery] = useState("");
  const [searchResponse, setSearchResponse] = useState(null);
  const [searchError, setSearchError] = useState("");
  const [searching, setSearching] = useState(false);
  const [embeddingStatus, setEmbeddingStatus] = useState(null);
  const [indexing, setIndexing] = useState(false);

  useEffect(() => {
    setMemories([]);
    setAnalyses({});
    setConfirmDeleteMemory(null);
    setLightboxItem(null);
    setStatusMessage("");
    setMode("browse");
    setSearchQuery("");
    setActiveQuery("");
    setSearchResponse(null);
    setSearchError("");
    setEmbeddingStatus(null);
  }, [selectedTrip?.id]);

  const loadMemories = useCallback(async () => {
    if (!token || !selectedTrip) return;
    setLoading(true);
    setError("");
    try {
      const list = await fetchMemories(token, selectedTrip.id, filterType);
      const mediaOnly = list.filter(
        (m) => m.memory_type === "photo" || m.memory_type === "video"
      );
      setMemories(mediaOnly);

      const photoIds = mediaOnly.filter((m) => m.memory_type === "photo").map((m) => m.id);
      const entries = await Promise.all(
        photoIds.map(async (id) => {
          try {
            const res = await fetchMemoryAnalysis(token, id);
            return [id, res];
          } catch {
            return [id, null];
          }
        })
      );
      setAnalyses(Object.fromEntries(entries.filter(([, val]) => val !== null)));
    } catch (err) {
      setError(err.message || "Failed to load memories.");
    } finally {
      setLoading(false);
    }
  }, [token, selectedTrip, filterType]);

  const loadEmbeddingStatus = useCallback(async () => {
    if (!token || !selectedTrip) return;
    try {
      const st = await fetchEmbeddingStatus(token, selectedTrip.id);
      setEmbeddingStatus(st);
    } catch {
      // Non-fatal on browse load; detailed errors appear when searching/indexing.
    }
  }, [token, selectedTrip]);

  useEffect(() => {
    loadMemories();
    loadEmbeddingStatus();
  }, [loadMemories, loadEmbeddingStatus]);

  const memoriesById = useMemo(() => {
    const map = {};
    for (const m of memories) {
      map[m.id] = m;
    }
    return map;
  }, [memories]);

  async function runSemanticSearch(rawQuery) {
    const q = (rawQuery ?? searchQuery).trim();
    if (!selectedTrip || !q) return;
    setMode("search");
    setActiveQuery(q);
    setSearching(true);
    setSearchError("");
    try {
      const res = await searchTripMemories(token, selectedTrip.id, q, 12);
      setSearchResponse(res);
    } catch (err) {
      setSearchResponse(null);
      setSearchError(
        err.message || "Semantic search is currently unavailable. Please try again."
      );
    } finally {
      setSearching(false);
    }
  }

  function handleSearchSubmit(e) {
    e.preventDefault();
    runSemanticSearch(searchQuery);
  }

  function handleClearSearch() {
    setSearchQuery("");
    setActiveQuery("");
    setSearchResponse(null);
    setSearchError("");
    setMode("browse");
  }

  async function handleIndexMemories(rebuild = false) {
    if (!selectedTrip) return;
    setIndexing(true);
    setSearchError("");
    setError("");
    setStatusMessage("");
    try {
      const res = rebuild
        ? await rebuildTripEmbeddings(token, selectedTrip.id)
        : await indexTripEmbeddings(token, selectedTrip.id);
      setStatusMessage(
        rebuild
          ? `Rebuilt search index with ${res.total_vectors} memory vector(s).`
          : `Indexed ${res.indexed_count} new, updated ${res.updated_count} (${res.total_vectors} searchable memories).`
      );
      await loadEmbeddingStatus();
      if (activeQuery) {
        await runSemanticSearch(activeQuery);
      }
    } catch (err) {
      const msg = err.message || "Failed to index memories for semantic search.";
      if (mode === "search") {
        setSearchError(msg);
      } else {
        setError(msg);
      }
    } finally {
      setIndexing(false);
    }
  }

  async function handleAnalyze(memoryId) {
    setAnalyzingId(memoryId);
    setError("");
    try {
      const res = await analyzeMemory(token, memoryId);
      setAnalyses((prev) => ({ ...prev, [memoryId]: res }));
      loadEmbeddingStatus();
    } catch (err) {
      setError(err.message || "Unable to generate caption and description.");
    } finally {
      setAnalyzingId("");
    }
  }

  async function handleSaveNote(memoryId, noteText) {
    if (!selectedTrip) return;
    setError("");
    try {
      const updated = await updateMemoryNote(token, selectedTrip.id, memoryId, {
        note_text: noteText,
      });
      setMemories((prev) => prev.map((m) => (m.id === memoryId ? updated : m)));
      loadEmbeddingStatus();
    } catch (err) {
      setError(err.message || "Failed to update memory note.");
      throw err;
    }
  }

  async function handleConfirmDelete() {
    if (!selectedTrip || !confirmDeleteMemory) return;
    setDeleting(true);
    setError("");
    setStatusMessage("");
    const target = confirmDeleteMemory;
    const label = target.original_filename || target.title || "memory";
    try {
      await deleteMemory(token, selectedTrip.id, target.id);
      setMemories((prev) => prev.filter((m) => m.id !== target.id));
      setAnalyses((prev) => {
        const next = { ...prev };
        delete next[target.id];
        return next;
      });
      setSearchResponse((prev) => {
        if (!prev) return prev;
        const filtered = prev.results.filter((r) => r.memory_id !== target.id);
        return { ...prev, results: filtered, total_results: filtered.length };
      });
      setConfirmDeleteMemory(null);
      setStatusMessage(`Deleted "${label}".`);
      loadEmbeddingStatus();
    } catch (err) {
      setError(err.message || "Failed to delete memory.");
    } finally {
      setDeleting(false);
    }
  }

  const daySections = useMemo(
    () => groupMemoriesByDay(selectedTrip, memories, Boolean(filterType)),
    [selectedTrip, memories, filterType]
  );

  if (!selectedTrip) {
    return (
      <EmptyState
        title="No trip selected"
        description="Select a trip to browse and search uploaded photos and videos."
        actionLabel="Go to My Trips"
        onAction={() => onNavigate("trips")}
      />
    );
  }

  const diag = searchResponse?.diagnostic_status;
  const needsBackfill =
    embeddingStatus &&
    embeddingStatus.total_memories > 0 &&
    (embeddingStatus.missing_embeddings > 0 || !embeddingStatus.synchronized);

  return (
    <div className="space-y-6 w-full">
      <div className="bg-gradient-to-r from-[#172554] via-[#FF6B6B] to-[#FF8A3D] text-white p-7 sm:p-8 rounded-3xl shadow-lg flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <div className="h-14 w-14 rounded-2xl bg-[#FBBF24] text-[#172554] flex items-center justify-center shadow-md shrink-0">
            <Images className="h-7 w-7" />
          </div>
          <div>
            <h2 className="text-3xl sm:text-4xl font-extrabold">Memory Gallery</h2>
            <p className="text-base font-medium text-white/95 mt-1">
              {memories.length} media item(s) in {selectedTrip.title}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {mode === "browse" && (
            <select
              aria-label="Filter memory type"
              value={filterType}
              onChange={(e) => setFilterType(e.target.value)}
              className="border-2 border-white/40 bg-white text-[#172554] rounded-xl px-4 py-2.5 text-base font-bold"
            >
              <option value="">All Media</option>
              <option value="photo">Photos</option>
              <option value="video">Videos</option>
            </select>
          )}
          <button
            type="button"
            onClick={() => onNavigate("upload")}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-[#172554] text-white text-base font-bold hover:bg-[#0D9488] shadow-md transition-colors cursor-pointer"
          >
            <Plus className="h-5 w-5" />
            Upload
          </button>
        </div>
      </div>

      {/* Prominent Integrated Semantic Search Bar + Mode Switch */}
      <div className="bg-white p-5 sm:p-6 rounded-3xl border-2 border-[#8B5CF6]/20 shadow-md space-y-4">
        <form onSubmit={handleSearchSubmit} className="flex flex-wrap gap-3 items-center">
          <div className="relative flex-1 min-w-[240px]">
            <Search className="h-5 w-5 text-[#8B5CF6] absolute left-4 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              aria-label="Search memories"
              placeholder="Search your memories... e.g. waterfalls, mountains, food, temples"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full border-2 border-slate-200 bg-[#FFF8EE] rounded-2xl pl-12 pr-10 py-3 text-[16px] font-medium text-[#172554] focus:outline-none focus:border-[#8B5CF6]"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={handleClearSearch}
                aria-label="Clear search"
                className="absolute right-3 top-1/2 -translate-y-1/2 p-1 rounded-lg text-slate-400 hover:text-[#172554] hover:bg-white cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
          <button
            type="submit"
            disabled={searching || !searchQuery.trim()}
            className="inline-flex items-center gap-2 px-6 py-3 rounded-2xl bg-[#8B5CF6] hover:bg-[#7C3AED] text-white text-[15px] font-bold disabled:opacity-50 shadow-sm cursor-pointer"
          >
            <Search className="h-4 w-4" />
            {searching ? "Searching..." : "Search"}
          </button>
          {(mode === "search" || activeQuery) && (
            <button
              type="button"
              onClick={handleClearSearch}
              className="px-4 py-3 rounded-2xl border-2 border-slate-200 text-[#172554] text-[15px] font-bold hover:bg-slate-50 cursor-pointer"
            >
              Clear Search
            </button>
          )}
        </form>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <div className="inline-flex rounded-2xl bg-[#FFF8EE] p-1 border border-[#172554]/10" role="tablist" aria-label="Gallery view mode">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "browse"}
              onClick={() => setMode("browse")}
              className={`px-4 py-2 rounded-xl text-[14px] font-bold transition-colors cursor-pointer ${
                mode === "browse"
                  ? "bg-[#172554] text-white shadow-xs"
                  : "text-[#172554]/70 hover:text-[#172554]"
              }`}
            >
              Browse Memories
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "search"}
              onClick={() => setMode("search")}
              className={`px-4 py-2 rounded-xl text-[14px] font-bold transition-colors cursor-pointer ${
                mode === "search"
                  ? "bg-[#8B5CF6] text-white shadow-xs"
                  : "text-[#172554]/70 hover:text-[#172554]"
              }`}
            >
              Search Memories
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {embeddingStatus && (
              <span className="inline-flex items-center gap-1.5 text-[13px] font-bold text-[#172554]/70">
                <Database className="h-4 w-4 text-[#0D9488]" />
                {embeddingStatus.indexed_memories} indexed
                {!embeddingStatus.synchronized && " (out of sync)"}
              </span>
            )}
            {needsBackfill && (
              <button
                type="button"
                disabled={indexing}
                onClick={() => handleIndexMemories(!embeddingStatus.synchronized)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-[#0D9488] text-white text-[13px] font-bold hover:bg-[#0F766E] disabled:opacity-50 cursor-pointer"
              >
                {indexing ? (
                  <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Sparkles className="h-3.5 w-3.5" />
                )}
                {indexing ? "Indexing..." : "Index my existing memories"}
              </button>
            )}
          </div>
        </div>
      </div>

      <ErrorMessage message={error} onDismiss={() => setError("")} />
      {statusMessage && (
        <div className="bg-emerald-100 border-2 border-emerald-500 text-emerald-950 rounded-2xl px-5 py-4 text-base flex items-center gap-2.5 font-bold">
          <CheckCircle2 className="h-6 w-6 text-emerald-700 shrink-0" />
          <span>{statusMessage}</span>
        </div>
      )}

      {lightboxItem && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Media preview"
          className="fixed inset-0 z-50 bg-[#172554]/85 backdrop-blur-xs flex items-center justify-center p-4 sm:p-8"
          onClick={() => setLightboxItem(null)}
        >
          <div
            className="bg-white rounded-3xl max-w-4xl w-full overflow-hidden shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between">
              <h3 className="text-xl font-extrabold text-[#172554] truncate">
                {lightboxItem.memory.original_filename || lightboxItem.memory.title || "Memory Preview"}
              </h3>
              <button
                type="button"
                onClick={() => setLightboxItem(null)}
                className="p-2 rounded-xl hover:bg-slate-100 text-[#172554]"
                aria-label="Close preview"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="p-6 space-y-4 bg-[#FFF8EE]">
              <AuthenticatedThumbnail
                token={token}
                thumbnailUrl={lightboxItem.mediaUrl}
                alt={lightboxItem.memory.caption || lightboxItem.memory.original_filename}
                className="w-full max-h-[65vh] object-contain rounded-2xl bg-slate-900"
              />
              <p className="text-base text-[#172554] font-semibold">
                {lightboxItem.memory.caption ||
                  lightboxItem.memory.note_text ||
                  "Caption not available"}
              </p>
            </div>
          </div>
        </div>
      )}

      {confirmDeleteMemory && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Confirm delete memory"
          className="fixed inset-0 z-50 bg-[#172554]/70 backdrop-blur-xs flex items-center justify-center p-4"
        >
          <div className="bg-white rounded-3xl border-2 border-[#FF6B6B] shadow-2xl max-w-md w-full p-7 space-y-4">
            <h3 className="text-2xl font-extrabold text-[#172554]">Delete Memory</h3>
            <p className="text-base font-medium text-slate-600 leading-relaxed">
              Are you sure you want to delete{" "}
              <span className="font-extrabold text-[#172554]">
                {confirmDeleteMemory.original_filename ||
                  confirmDeleteMemory.title ||
                  "this memory"}
              </span>
              ? This will permanently remove the file and its associated metadata.
            </p>
            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                type="button"
                disabled={deleting}
                onClick={() => setConfirmDeleteMemory(null)}
                className="px-5 py-2.5 rounded-xl border-2 border-slate-300 text-[#172554] text-base font-bold hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={handleConfirmDelete}
                className="px-5 py-2.5 rounded-xl bg-[#FF6B6B] text-white text-base font-bold hover:bg-rose-600 disabled:opacity-50"
              >
                {deleting ? "Deleting..." : "Confirm Delete"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* SEARCH MEMORIES MODE */}
      {mode === "search" ? (
        <div className="space-y-6">
          {searchError && (
            <div className="bg-[#FFF1F2] border-2 border-[#FF6B6B]/40 text-[#BE123C] rounded-2xl px-5 py-4 flex flex-wrap items-center justify-between gap-3 font-bold">
              <div className="flex items-center gap-2.5">
                <AlertTriangle className="h-5 w-5 shrink-0" />
                <span>{searchError}</span>
              </div>
              <button
                type="button"
                disabled={indexing}
                onClick={() => handleIndexMemories(true)}
                className="px-4 py-2 rounded-xl bg-[#BE123C] text-white text-sm font-bold cursor-pointer"
              >
                Rebuild Search Index
              </button>
            </div>
          )}

          {searching ? (
            <LoadingState message={`Searching your memories for "${activeQuery}"...`} />
          ) : !searchResponse && !searchError ? (
            <EmptyState
              title="Search your trip memories"
              description="Enter a natural-language phrase above like 'waterfalls and green nature' or 'traditional temples' to find matching photos and videos."
              actionLabel="Back to Browse Memories"
              onAction={handleClearSearch}
            />
          ) : diag === "no_memories" ? (
            <EmptyState
              title="No memories uploaded yet"
              description="Upload photos or videos with captions to make this trip searchable."
              actionLabel="Upload Memories"
              onAction={() => onNavigate("upload")}
            />
          ) : diag === "missing_embeddings" || diag === "index_out_of_sync" ? (
            <div className="bg-amber-50 border-2 border-amber-300 rounded-3xl p-8 text-center space-y-4">
              <AlertTriangle className="h-10 w-10 text-amber-600 mx-auto" />
              <h3 className="text-2xl font-extrabold text-[#172554]">
                {diag === "index_out_of_sync"
                  ? "Search index needs synchronization"
                  : "Existing memories are not indexed yet"}
              </h3>
              <p className="text-base font-medium text-[#172554]/75 max-w-xl mx-auto">
                Your trip has {searchResponse.total_memories} saved memories, but they need to be indexed with embeddings before semantic search can match them.
              </p>
              <button
                type="button"
                disabled={indexing}
                onClick={() => handleIndexMemories(diag === "index_out_of_sync")}
                className="inline-flex items-center gap-2 px-6 py-3 rounded-2xl bg-[#0D9488] text-white text-[15px] font-bold hover:bg-[#0F766E] disabled:opacity-50 cursor-pointer"
              >
                <Sparkles className="h-4 w-4" />
                {indexing ? "Indexing Memories..." : "Index my existing memories"}
              </button>
            </div>
          ) : diag === "no_relevant_results" || (searchResponse?.results?.length === 0) ? (
            <EmptyState
              title={`No relevant results for "${activeQuery}"`}
              description="Try broader descriptive terms based on your photo captions, notes, or generated descriptions."
              actionLabel="Clear Search"
              onAction={handleClearSearch}
            />
          ) : searchResponse ? (
            <section aria-label="Semantic search results" className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xl font-extrabold text-[#172554]">
                  {searchResponse.results.length} matching{" "}
                  {searchResponse.results.length === 1 ? "memory" : "memories"} for &ldquo;{searchResponse.query}&rdquo;
                </h3>
                <button
                  type="button"
                  disabled={indexing}
                  onClick={() => handleIndexMemories(false)}
                  className="text-[13px] font-bold text-[#0D9488] hover:underline cursor-pointer"
                >
                  Refresh index
                </button>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4 gap-6">
                {searchResponse.results.map((hit) => {
                  const fullMem = memoriesById[hit.memory_id] || {
                    id: hit.memory_id,
                    trip_id: selectedTrip.id,
                    memory_type: hit.memory_type,
                    original_filename: hit.original_filename,
                    title: hit.title,
                    caption: hit.caption,
                    trip_day_number: hit.trip_day_number,
                    trip_day_date: hit.trip_day_date,
                    metadata: {},
                  };
                  return (
                    <div key={hit.memory_id} className="flex flex-col space-y-1.5">
                      <div className="flex items-center justify-between gap-2 px-1 text-[12px] font-bold text-[#172554]/70">
                        <span className="truncate">
                          {hit.trip_day_number
                            ? `Day ${hit.trip_day_number} • ${hit.trip_day_date || hit.capture_date}`
                            : hit.capture_date}
                          {hit.location_name ? ` • ${hit.location_name}` : ""}
                        </span>
                        <span
                          className="shrink-0 px-2 py-0.5 rounded-full bg-[#8B5CF6]/10 text-[#6D28D9]"
                          title="Cosine similarity score"
                        >
                          {hit.score.toFixed(2)}
                        </span>
                      </div>
                      <MemoryCard
                        token={token}
                        tripId={selectedTrip.id}
                        memory={fullMem}
                        analysis={analyses[hit.memory_id]}
                        analyzing={analyzingId === hit.memory_id}
                        onAnalyze={handleAnalyze}
                        onSaveNote={handleSaveNote}
                        onDelete={setConfirmDeleteMemory}
                        onPreview={(memory, mediaUrl) => setLightboxItem({ memory, mediaUrl })}
                      />
                    </div>
                  );
                })}
              </div>
            </section>
          ) : null}
        </div>
      ) : loading ? (
        <LoadingState message="Loading memories..." />
      ) : memories.length === 0 ? (
        <EmptyState
          title="No memories found"
          description="Upload photos or videos to build your trip gallery."
          actionLabel="Upload Memories"
          onAction={() => onNavigate("upload")}
        />
      ) : (
        <div className="space-y-8">
          {daySections.map((section) => (
            <section
              key={section.key}
              aria-label={section.title}
              className="bg-white p-6 sm:p-7 rounded-3xl border-2 border-slate-200/90 shadow-md space-y-5"
            >
              <div className="flex flex-wrap items-center justify-between gap-3 border-b-2 border-slate-100 pb-4">
                <div className="flex items-center gap-3">
                  <div className="p-3 rounded-2xl bg-[#0D9488] text-white shadow-xs">
                    <CalendarDays className="h-5 w-5" />
                  </div>
                  <h3 className="text-2xl sm:text-[26px] font-extrabold text-[#172554]">
                    {section.title}
                  </h3>
                </div>
                <span className="text-sm font-extrabold text-[#172554] bg-[#FBBF24] px-4 py-1.5 rounded-full shadow-2xs">
                  {section.memories.length}{" "}
                  {section.memories.length === 1 ? "memory" : "memories"}
                </span>
              </div>

              {section.memories.length === 0 ? (
                <p className="text-base font-medium text-slate-500 italic">
                  No memories uploaded for this day yet.
                </p>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4 gap-6">
                  {section.memories.map((mem) => (
                    <MemoryCard
                      key={mem.id}
                      token={token}
                      tripId={selectedTrip.id}
                      memory={mem}
                      analysis={analyses[mem.id]}
                      analyzing={analyzingId === mem.id}
                      onAnalyze={handleAnalyze}
                      onSaveNote={handleSaveNote}
                      onDelete={setConfirmDeleteMemory}
                      onPreview={(memory, mediaUrl) => setLightboxItem({ memory, mediaUrl })}
                    />
                  ))}
                </div>
              )}
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
