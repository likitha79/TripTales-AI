import React, { useEffect, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Calendar,
  Camera,
  MapPin,
  Presentation,
  Sparkles,
  UploadCloud,
  Wand2,
} from "lucide-react";
import { fetchHighlights, fetchJournals, fetchMemories, fetchStories } from "../api/client.js";
import AuthenticatedThumbnail from "../components/AuthenticatedThumbnail.jsx";
import EmptyState from "../components/EmptyState.jsx";
import ErrorMessage from "../components/ErrorMessage.jsx";
import LoadingState from "../components/LoadingState.jsx";

export default function Dashboard({ token, trips, selectedTrip, onNavigate }) {
  const [stats, setStats] = useState(null);
  const [recentMedia, setRecentMedia] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!token || !selectedTrip) {
      setStats(null);
      setRecentMedia([]);
      return;
    }
    let active = true;
    setLoading(true);
    setError("");

    Promise.all([
      fetchMemories(token, selectedTrip.id),
      fetchHighlights(token, selectedTrip.id).catch(() => ({
        total_accepted: 0,
        total_recommended: 0,
      })),
      fetchStories(token, selectedTrip.id).catch(() => []),
      fetchJournals(token, selectedTrip.id).catch(() => []),
    ])
      .then(([memories, highlights, stories, journals]) => {
        if (!active) return;
        const photos = memories.filter((m) => m.memory_type === "photo");
        const videos = memories.filter((m) => m.memory_type === "video");
        const notes = memories.filter((m) => m.memory_type === "note");
        setStats({
          photos: photos.length,
          videos: videos.length,
          notes: notes.length,
          acceptedHighlights: highlights.total_accepted || 0,
          recommendedHighlights: highlights.total_recommended || 0,
          storiesCount: Array.isArray(stories) ? stories.length : 0,
          journalsCount: Array.isArray(journals) ? journals.length : 0,
        });
        setRecentMedia([...photos, ...videos].slice(0, 4));
      })
      .catch((err) => {
        if (!active) return;
        setError(err.message || "Failed to load dashboard summary.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [token, selectedTrip]);

  if (trips.length === 0) {
    return (
      <EmptyState
        title="Welcome to TripTales AI"
        description="Create your first trip to start uploading memories, mapping locations, and crafting AI travel journals."
        actionLabel="Create Your First Trip"
        onAction={() => onNavigate("trips")}
      />
    );
  }

  return (
    <div className="space-y-8 w-full">
      <div className="relative overflow-hidden rounded-3xl bg-gradient-to-r from-[#172554] via-[#0D9488] to-[#3B82F6] text-white p-8 sm:p-10 shadow-xl">
        <div className="relative z-10 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-6">
          <div className="space-y-3 max-w-3xl">
            <span className="inline-flex items-center gap-2 text-xs uppercase tracking-widest text-[#172554] font-extrabold bg-[#FBBF24] px-4 py-1.5 rounded-full shadow-sm">
              <Sparkles className="h-4 w-4" />
              Active Journey
            </span>
            <h2 className="text-3xl sm:text-4xl lg:text-[42px] font-extrabold leading-tight">
              {selectedTrip?.title}
            </h2>
            <div className="flex flex-wrap items-center gap-5 text-base font-semibold text-white/95">
              <span className="inline-flex items-center gap-2">
                <MapPin className="h-5 w-5 text-[#FBBF24]" />
                {selectedTrip?.destination}
              </span>
              <span className="inline-flex items-center gap-2">
                <Calendar className="h-5 w-5 text-[#FBBF24]" />
                {selectedTrip?.start_date} to {selectedTrip?.end_date}
              </span>
            </div>
            {selectedTrip?.description && (
              <p className="text-base sm:text-lg font-medium text-white/90 pt-1 leading-relaxed">
                {selectedTrip.description}
              </p>
            )}
          </div>

          <div className="flex flex-wrap gap-3.5 shrink-0">
            <button
              type="button"
              onClick={() => onNavigate("upload")}
              className="inline-flex items-center gap-2 px-6 py-3.5 rounded-2xl bg-[#FF8A3D] text-white text-base font-bold hover:bg-[#FF6B6B] shadow-lg transition-colors"
            >
              <UploadCloud className="h-5 w-5" />
              Upload Memories
            </button>
            <button
              type="button"
              onClick={() => onNavigate("presentation")}
              className="inline-flex items-center gap-2 px-6 py-3.5 rounded-2xl bg-white text-[#172554] text-base font-bold hover:bg-[#FBBF24] shadow-lg transition-colors"
            >
              <Presentation className="h-5 w-5" />
              View Presentation
            </button>
          </div>
        </div>
      </div>

      <ErrorMessage message={error} onDismiss={() => setError("")} />

      {loading ? (
        <LoadingState message="Loading trip overview..." />
      ) : (
        stats && (
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-6">
            <div className="bg-gradient-to-br from-[#0D9488] to-teal-700 text-white p-6 rounded-3xl shadow-lg flex items-start justify-between">
              <div>
                <p className="text-xs font-extrabold uppercase tracking-wider text-teal-100">
                  Memories
                </p>
                <p className="text-4xl font-extrabold mt-2">
                  {stats.photos + stats.videos + stats.notes}
                </p>
                <p className="text-sm font-medium text-teal-50 mt-2">
                  {stats.photos} photos • {stats.videos} videos
                </p>
              </div>
              <div className="p-3.5 rounded-2xl bg-white/20 text-white">
                <Camera className="h-7 w-7" />
              </div>
            </div>

            <div className="bg-gradient-to-br from-[#FF6B6B] to-[#FF8A3D] text-white p-6 rounded-3xl shadow-lg flex items-start justify-between">
              <div>
                <p className="text-xs font-extrabold uppercase tracking-wider text-orange-100">
                  Smart Highlights
                </p>
                <p className="text-4xl font-extrabold mt-2">{stats.acceptedHighlights}</p>
                <p className="text-sm font-medium text-orange-50 mt-2">
                  {stats.recommendedHighlights} recommended
                </p>
              </div>
              <div className="p-3.5 rounded-2xl bg-white/20 text-white">
                <Sparkles className="h-7 w-7" />
              </div>
            </div>

            <div className="bg-gradient-to-br from-[#8B5CF6] to-indigo-700 text-white p-6 rounded-3xl shadow-lg flex items-start justify-between">
              <div>
                <p className="text-xs font-extrabold uppercase tracking-wider text-purple-100">
                  AI Stories
                </p>
                <p className="text-4xl font-extrabold mt-2">{stats.storiesCount}</p>
                <p className="text-sm font-medium text-purple-100 mt-2">
                  Generated &amp; revised versions
                </p>
              </div>
              <div className="p-3.5 rounded-2xl bg-white/20 text-white">
                <Wand2 className="h-7 w-7" />
              </div>
            </div>

            <div className="bg-gradient-to-br from-[#3B82F6] to-[#172554] text-white p-6 rounded-3xl shadow-lg flex items-start justify-between">
              <div>
                <p className="text-xs font-extrabold uppercase tracking-wider text-blue-100">
                  Digital Journals
                </p>
                <p className="text-4xl font-extrabold mt-2">{stats.journalsCount}</p>
                <p className="text-sm font-medium text-blue-100 mt-2">Ready for PDF export</p>
              </div>
              <div className="p-3.5 rounded-2xl bg-white/20 text-white">
                <BookOpen className="h-7 w-7" />
              </div>
            </div>
          </div>
        )
      )}

      {recentMedia.length > 0 && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-2xl sm:text-[28px] font-extrabold text-[#172554]">
              Recent Travel Moments
            </h3>
            <button
              type="button"
              onClick={() => onNavigate("gallery")}
              className="inline-flex items-center gap-1.5 text-base font-bold text-[#0D9488] hover:text-[#172554]"
            >
              Open Full Gallery
              <ArrowRight className="h-5 w-5" />
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-6">
            {recentMedia.map((m) => (
              <div
                key={m.id}
                className="bg-white rounded-3xl border-2 border-slate-200 overflow-hidden shadow-md hover:shadow-xl transition-all"
              >
                <AuthenticatedThumbnail
                  token={token}
                  thumbnailUrl={`/api/trips/${selectedTrip.id}/memories/${m.id}/media`}
                  alt={m.caption || m.original_filename}
                  className="w-full h-52 object-cover"
                  placeholderClassName="w-full h-52 bg-slate-100 flex items-center justify-center text-sm text-slate-400"
                />
                <div className="p-4">
                  <p className="text-[19px] font-bold text-[#172554] truncate">
                    {m.original_filename || m.title || "Memory"}
                  </p>
                  <p className="text-base font-medium text-slate-600 mt-1 line-clamp-1">
                    {m.caption || m.note_text || "Caption not available"}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        <button
          type="button"
          onClick={() => onNavigate("upload")}
          className="group text-left bg-white p-7 rounded-3xl border-2 border-[#0D9488]/30 hover:border-[#0D9488] transition-all shadow-md hover:shadow-xl"
        >
          <div className="h-13 w-13 rounded-2xl bg-[#0D9488] text-white flex items-center justify-center mb-4 shadow-sm">
            <UploadCloud className="h-6 w-6" />
          </div>
          <h3 className="text-[21px] font-bold text-[#172554]">1. Upload &amp; Analyze</h3>
          <p className="text-base font-medium text-slate-600 mt-2 leading-relaxed">
            Add photos and videos, then generate AI captions and descriptions.
          </p>
        </button>

        <button
          type="button"
          onClick={() => onNavigate("highlights")}
          className="group text-left bg-white p-7 rounded-3xl border-2 border-[#FF8A3D]/30 hover:border-[#FF8A3D] transition-all shadow-md hover:shadow-xl"
        >
          <div className="h-13 w-13 rounded-2xl bg-[#FF8A3D] text-white flex items-center justify-center mb-4 shadow-sm">
            <Sparkles className="h-6 w-6" />
          </div>
          <h3 className="text-[21px] font-bold text-[#172554]">2. Curate Highlights &amp; Map</h3>
          <p className="text-base font-medium text-slate-600 mt-2 leading-relaxed">
            Review top moments per day and pin locations on the Travel Map.
          </p>
        </button>

        <button
          type="button"
          onClick={() => onNavigate("journal")}
          className="group text-left bg-white p-7 rounded-3xl border-2 border-[#8B5CF6]/30 hover:border-[#8B5CF6] transition-all shadow-md hover:shadow-xl"
        >
          <div className="h-13 w-13 rounded-2xl bg-[#8B5CF6] text-white flex items-center justify-center mb-4 shadow-sm">
            <BookOpen className="h-6 w-6" />
          </div>
          <h3 className="text-[21px] font-bold text-[#172554]">3. Story &amp; PDF Journal</h3>
          <p className="text-base font-medium text-slate-600 mt-2 leading-relaxed">
            Generate AI travel stories and export a themed keepsake PDF.
          </p>
        </button>
      </div>
    </div>
  );
}
