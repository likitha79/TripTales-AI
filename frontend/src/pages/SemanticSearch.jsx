import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Database, MapPin, RefreshCw, Search, Sparkles } from "lucide-react";
import {
  fetchEmbeddingStatus,
  indexTripEmbeddings,
  rebuildTripEmbeddings,
  searchTripMemories,
} from "../api/client.js";
import AuthenticatedThumbnail from "../components/AuthenticatedThumbnail.jsx";
import EmptyState from "../components/EmptyState.jsx";
import ErrorMessage from "../components/ErrorMessage.jsx";
import LoadingState from "../components/LoadingState.jsx";

const SUGGESTIONS = [
  "sunset over the beach",
  "historic temple or fort",
  "morning walk and local food",
  "scenic mountain viewpoint",
];

export default function SemanticSearch({ token, selectedTrip, onNavigate }) {
  const [status, setStatus] = useState(null);
  const [query, setQuery] = useState("");
  const [topK, setTopK] = useState(5);
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [indexing, setIndexing] = useState(false);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadStatus = useCallback(async () => {
    if (!token || !selectedTrip) return;
    setLoading(true);
    setError("");
    try {
      const data = await fetchEmbeddingStatus(token, selectedTrip.id);
      setStatus(data);
    } catch (err) {
      setError(err.message || "Failed to load semantic index status.");
    } finally {
      setLoading(false);
    }
  }, [token, selectedTrip]);

  useEffect(() => {
    setResults(null);
    loadStatus();
  }, [loadStatus]);

  async function handleIndex() {
    if (!selectedTrip) return;
    setIndexing(true);
    setError("");
    setNotice("");
    try {
      const res = await indexTripEmbeddings(token, selectedTrip.id);
      setNotice(
        `Indexed ${res.indexed_count} new, updated ${res.updated_count}, skipped ${res.skipped_count} (total ${res.total_vectors} vectors).`
      );
      await loadStatus();
    } catch (err) {
      setError(err.message || "Failed to index trip memories.");
    } finally {
      setIndexing(false);
    }
  }

  async function handleRebuild() {
    if (!selectedTrip) return;
    setIndexing(true);
    setError("");
    setNotice("");
    try {
      const res = await rebuildTripEmbeddings(token, selectedTrip.id);
      setNotice(`Rebuilt FAISS index with ${res.total_vectors} vector(s).`);
      await loadStatus();
    } catch (err) {
      setError(err.message || "Failed to rebuild FAISS index.");
    } finally {
      setIndexing(false);
    }
  }

  async function handleSearch(e) {
    e.preventDefault();
    if (!selectedTrip || !query.trim()) return;
    setSearching(true);
    setError("");
    try {
      const res = await searchTripMemories(token, selectedTrip.id, query.trim(), Number(topK));
      setResults(res);
    } catch (err) {
      setError(err.message || "Semantic search failed.");
    } finally {
      setSearching(false);
    }
  }

  if (!selectedTrip) {
    return (
      <EmptyState
        title="No trip selected"
        description="Select a trip to index and search its memories semantically."
        actionLabel="Go to My Trips"
        onAction={() => onNavigate("trips")}
      />
    );
  }

  return (
    <div className="space-y-6 w-full">
      <div className="bg-gradient-to-r from-[#172554] via-[#8B5CF6] to-[#3B82F6] text-white p-7 sm:p-8 rounded-3xl shadow-lg flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <div className="h-14 w-14 rounded-2xl bg-[#FBBF24] text-[#172554] flex items-center justify-center shadow-md shrink-0">
            <Search className="h-7 w-7" />
          </div>
          <div>
            <h2 className="text-3xl sm:text-4xl font-extrabold">Semantic Memory Search</h2>
            <p className="text-sm sm:text-base font-medium text-white/90 mt-1 inline-flex items-center gap-2">
              <Database className="h-4 w-4 text-[#FBBF24]" />
              HuggingFace Sentence Transformers + FAISS cosine similarity search
              {status ? ` • ${status.indexed_memories} indexed (${status.model_name})` : ""}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            disabled={indexing}
            onClick={handleIndex}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-[#0D9488] text-white text-sm font-bold hover:bg-teal-700 disabled:opacity-50 shadow-sm"
          >
            <Sparkles className="h-4 w-4" />
            {indexing ? "Working..." : "Index Memories"}
          </button>
          <button
            type="button"
            disabled={indexing}
            onClick={handleRebuild}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-white text-[#172554] text-sm font-bold hover:bg-[#FBBF24] disabled:opacity-50 shadow-sm"
          >
            <RefreshCw className="h-4 w-4" />
            Rebuild Index
          </button>
        </div>
      </div>

      <ErrorMessage message={error} onDismiss={() => setError("")} />
      {notice && (
        <div className="bg-emerald-100 border-2 border-emerald-500 text-emerald-950 rounded-2xl px-5 py-4 text-base flex items-center gap-2.5 font-bold">
          <CheckCircle2 className="h-6 w-6 text-emerald-700 shrink-0" />
          <span>{notice}</span>
        </div>
      )}

      <form
        onSubmit={handleSearch}
        className="bg-white p-6 sm:p-7 rounded-3xl border-2 border-slate-200 shadow-md space-y-4"
      >
        <div className="flex flex-wrap gap-3 items-end">
          <label className="flex-1 min-w-[240px] flex flex-col">
            <span className="text-sm font-bold text-[#172554] mb-1.5">
              Natural-language query
            </span>
            <div className="relative">
              <Search className="h-5 w-5 text-[#8B5CF6] absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                required
                placeholder="e.g., peaceful temple with autumn leaves or tea by the river"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                className="w-full border-2 border-slate-300 bg-[#FFF8EE] rounded-xl pl-11 pr-4 py-3 text-base font-medium focus:outline-none focus:border-[#8B5CF6]"
              />
            </div>
          </label>
          <label className="flex flex-col w-28">
            <span className="text-sm font-bold text-[#172554] mb-1.5">Top K</span>
            <select
              aria-label="Top K results"
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="border-2 border-slate-300 bg-[#FFF8EE] rounded-xl px-3 py-3 text-base font-bold"
            >
              <option value={3}>3</option>
              <option value={5}>5</option>
              <option value={10}>10</option>
            </select>
          </label>
          <button
            type="submit"
            disabled={searching}
            className="px-7 py-3 rounded-xl bg-gradient-to-r from-[#FF8A3D] to-[#FF6B6B] text-white text-base font-bold hover:opacity-95 disabled:opacity-50 shadow-md"
          >
            {searching ? "Searching..." : "Search"}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-1">
          <span className="text-sm font-bold text-slate-600">Try:</span>
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setQuery(s)}
              className="text-sm font-semibold px-3.5 py-1.5 rounded-full bg-[#8B5CF6]/10 text-[#172554] hover:bg-[#8B5CF6] hover:text-white transition-colors"
            >
              {s}
            </button>
          ))}
        </div>
      </form>

      {loading || searching ? (
        <LoadingState message={searching ? "Searching FAISS index..." : "Checking index status..."} />
      ) : results && results.results.length === 0 ? (
        <EmptyState
          title="No matching memories found"
          description="Index your trip memories first or try a broader search query."
          actionLabel="Index Memories"
          onAction={handleIndex}
        />
      ) : results ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4 gap-6">
          {results.results.map((hit) => (
            <div
              key={hit.memory_id}
              className="bg-white rounded-3xl border-2 border-slate-200 overflow-hidden shadow-md hover:shadow-xl hover:border-[#8B5CF6] transition-all flex flex-col"
            >
              {hit.thumbnail_url && (
                <AuthenticatedThumbnail
                  token={token}
                  thumbnailUrl={hit.thumbnail_url}
                  alt={hit.caption || hit.title || hit.original_filename}
                  className="w-full h-56 object-cover"
                  placeholderClassName="w-full h-56 bg-slate-100 flex items-center justify-center text-sm text-slate-400"
                />
              )}
              <div className="p-5 space-y-2.5 flex-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="px-3 py-1 rounded-full bg-[#0D9488] text-white font-extrabold">
                    Score: {hit.score.toFixed(3)}
                  </span>
                  <span className="text-slate-600 font-bold">{hit.capture_date}</span>
                </div>
                <h3 className="text-[20px] font-bold text-[#172554]">
                  {hit.title || hit.original_filename || hit.memory_type}
                </h3>
                {hit.caption && <p className="text-base font-medium text-slate-700">{hit.caption}</p>}
                {hit.location_name && (
                  <p className="inline-flex items-center gap-1.5 text-sm font-bold text-[#FF8A3D]">
                    <MapPin className="h-4 w-4 shrink-0" />
                    <span>Location: {hit.location_name}</span>
                  </p>
                )}
                <p className="text-sm font-medium text-slate-500 line-clamp-2 leading-relaxed">
                  {hit.matched_text}
                </p>
              </div>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
