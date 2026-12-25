import React, { useEffect, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  Edit3,
  Expand,
  Film,
  MapPin,
  RefreshCw,
  Sparkles,
  Trash2,
} from "lucide-react";
import AuthenticatedThumbnail from "./AuthenticatedThumbnail.jsx";

export default function MemoryCard({
  token,
  tripId,
  memory,
  analysis,
  analyzing,
  onAnalyze,
  onSaveNote,
  onDelete,
  onPreview,
}) {
  const isPhoto = memory.memory_type === "photo";
  const isVideo = memory.memory_type === "video";
  const isMedia = isPhoto || isVideo;
  const hasMedia =
    isPhoto || (isVideo && Array.isArray(memory.metadata?.frames) && memory.metadata.frames.length > 0);
  const mediaUrl = hasMedia ? `/api/trips/${tripId}/memories/${memory.id}/media` : null;

  const result = analysis?.status === "completed" ? analysis.result : null;

  const [editingNote, setEditingNote] = useState(false);
  const [noteDraft, setNoteDraft] = useState(memory.caption || memory.note_text || "");
  const [savingNote, setSavingNote] = useState(false);
  const [showFullDescription, setShowFullDescription] = useState(false);

  useEffect(() => {
    setNoteDraft(memory.caption || memory.note_text || "");
  }, [memory.caption, memory.note_text]);

  async function handleNoteSubmit(e) {
    e.preventDefault();
    if (!onSaveNote) return;
    setSavingNote(true);
    try {
      await onSaveNote(memory.id, noteDraft.trim() || null);
      setEditingNote(false);
    } finally {
      setSavingNote(false);
    }
  }

  return (
    <div className="bg-white rounded-3xl border-2 border-slate-200/80 overflow-hidden shadow-md hover:shadow-xl hover:border-[#0D9488] transition-all duration-200 flex flex-col">
      {mediaUrl ? (
        <div className="relative group overflow-hidden bg-slate-100">
          <AuthenticatedThumbnail
            token={token}
            thumbnailUrl={mediaUrl}
            alt={memory.title || memory.original_filename || "Memory preview"}
            className="w-full h-64 object-cover transition-transform duration-300 group-hover:scale-[1.03]"
            placeholderClassName="w-full h-64 bg-slate-100 flex flex-col items-center justify-center gap-1.5 text-sm font-medium text-slate-400"
          />
          <div className="absolute top-3 left-3 flex items-center gap-2">
            <span className="inline-flex items-center gap-1 text-xs font-extrabold uppercase tracking-wider px-3 py-1 rounded-full bg-[#172554]/90 text-white shadow-sm">
              {isVideo && <Film className="h-3.5 w-3.5" />}
              {memory.memory_type}
            </span>
            {memory.metadata?.gps?.latitude != null && (
              <span className="inline-flex items-center gap-1 text-xs font-extrabold text-[#172554] bg-[#FBBF24] px-3 py-1 rounded-full shadow-sm">
                <MapPin className="h-3.5 w-3.5" />
                GPS
              </span>
            )}
          </div>
          {onPreview && (
            <button
              type="button"
              onClick={() => onPreview(memory, mediaUrl)}
              aria-label={`Preview ${memory.original_filename || "memory"}`}
              className="absolute top-3 right-3 p-2.5 rounded-full bg-white text-[#172554] shadow-md hover:bg-[#FBBF24] transition-colors"
            >
              <Expand className="h-4 w-4" />
            </button>
          )}
        </div>
      ) : (
        <div className="h-36 bg-[#FBBF24]/20 border-b border-[#FBBF24]/40 p-5 flex items-center justify-center text-center">
          <p className="text-base font-semibold text-[#172554] line-clamp-3">
            {memory.note_text || memory.title || "Travel note"}
          </p>
        </div>
      )}

      <div className="p-5 flex-1 flex flex-col justify-between space-y-4">
        <div>
          <h4 className="text-[20px] font-bold text-[#172554] truncate">
            {memory.title || memory.original_filename || "Untitled Memory"}
          </h4>

          {isMedia && !editingNote && (
            <p
              className={`text-base mt-2.5 rounded-2xl px-4 py-3 leading-relaxed ${
                memory.caption || memory.note_text
                  ? "font-medium text-[#172554] bg-[#FFF8EE] border border-[#FF8A3D]/30"
                  : "font-medium text-slate-400 italic bg-slate-50 border border-slate-200"
              }`}
            >
              {memory.caption || memory.note_text || "Caption not available"}
            </p>
          )}

          {memory.memory_type === "note" && memory.note_text && (
            <p className="text-base font-medium text-slate-700 mt-1.5 line-clamp-3">
              {memory.note_text}
            </p>
          )}

          {isMedia && editingNote && (
            <form onSubmit={handleNoteSubmit} className="mt-3 space-y-2.5">
              <textarea
                rows={2}
                aria-label="Memory note text"
                placeholder="Write a personal note for this photo or video..."
                value={noteDraft}
                onChange={(e) => setNoteDraft(e.target.value)}
                className="w-full border-2 border-slate-300 rounded-xl px-3.5 py-2.5 text-base font-medium focus:outline-none focus:border-[#0D9488]"
              />
              <div className="flex items-center gap-2">
                <button
                  type="submit"
                  disabled={savingNote}
                  className="px-4 py-2 rounded-xl bg-[#0D9488] text-white text-sm font-bold hover:bg-teal-700 disabled:opacity-50"
                >
                  {savingNote ? "Saving..." : "Save Note"}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setNoteDraft(memory.caption || memory.note_text || "");
                    setEditingNote(false);
                  }}
                  className="px-4 py-2 rounded-xl border-2 border-slate-300 text-[#172554] text-sm font-bold hover:bg-slate-50"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          {result && (
            <div className="mt-3 p-4 rounded-2xl bg-[#0D9488]/10 border-2 border-[#0D9488]/30 space-y-2">
              <div>
                <p className="text-xs font-extrabold uppercase tracking-wider text-[#0D9488]">
                  AI Caption
                </p>
                <p className="text-base font-semibold text-[#172554] mt-1 leading-relaxed">
                  {result.caption}
                </p>
              </div>

              {showFullDescription && (
                <div className="pt-3 border-t border-[#0D9488]/25 space-y-2 text-sm font-medium text-[#172554]">
                  <p className="font-extrabold text-[#172554]">Full Description</p>
                  {result.scene_description && (
                    <p className="leading-relaxed">{result.scene_description}</p>
                  )}
                  {Array.isArray(result.buildings_and_landmarks) &&
                    result.buildings_and_landmarks.length > 0 && (
                      <p>
                        <span className="font-bold">Landmarks &amp; Buildings:</span>{" "}
                        {result.buildings_and_landmarks.join(", ")}
                      </p>
                    )}
                  {Array.isArray(result.natural_elements) &&
                    result.natural_elements.length > 0 && (
                      <p>
                        <span className="font-bold">Natural Elements:</span>{" "}
                        {result.natural_elements.join(", ")}
                      </p>
                    )}
                  {Array.isArray(result.objects_detected) &&
                    result.objects_detected.length > 0 && (
                      <p>
                        <span className="font-bold">Objects:</span>{" "}
                        {result.objects_detected.join(", ")}
                      </p>
                    )}
                  {Array.isArray(result.activities) && result.activities.length > 0 && (
                    <p>
                      <span className="font-bold">Activities:</span>{" "}
                      {result.activities.join(", ")}
                    </p>
                  )}
                  {result.possible_location && (
                    <p className="text-[#FF8A3D] font-bold">
                      <span>Possible Location:</span> {result.possible_location}
                      {result.confidence ? ` (${result.confidence} confidence)` : ""}
                    </p>
                  )}
                </div>
              )}
            </div>
          )}
          {analysis?.status === "failed" && (
            <p className="text-sm text-rose-700 mt-2 font-bold">
              Unable to generate caption and description right now. Please try again.
            </p>
          )}
        </div>

        <div className="space-y-2.5 pt-1">
          {isPhoto && !result && (
            <button
              type="button"
              disabled={analyzing}
              onClick={() => onAnalyze(memory.id)}
              className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-gradient-to-r from-[#0D9488] to-[#3B82F6] text-white text-[15px] font-bold hover:opacity-95 disabled:opacity-50 transition-all shadow-sm"
            >
              <Sparkles className="h-4 w-4" />
              {analyzing ? "Generating..." : "Generate Captions & Descriptions"}
            </button>
          )}
          {isPhoto && result && (
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setShowFullDescription((prev) => !prev)}
                className="flex-1 inline-flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-xl border-2 border-[#0D9488] text-[#0D9488] text-sm font-bold hover:bg-[#0D9488]/10 transition-colors"
              >
                {showFullDescription ? (
                  <>
                    <ChevronUp className="h-4 w-4" />
                    Hide Full Description
                  </>
                ) : (
                  <>
                    <ChevronDown className="h-4 w-4" />
                    View Full Description
                  </>
                )}
              </button>
              <button
                type="button"
                disabled={analyzing}
                onClick={() => onAnalyze(memory.id)}
                className="inline-flex items-center gap-1.5 py-2.5 px-3.5 rounded-xl border-2 border-slate-300 text-[#172554] text-sm font-bold hover:bg-slate-50 disabled:opacity-50 transition-colors"
              >
                <RefreshCw className="h-4 w-4" />
                {analyzing ? "Generating..." : "Regenerate"}
              </button>
            </div>
          )}

          <div className="flex gap-2">
            {isMedia && onSaveNote && !editingNote && (
              <button
                type="button"
                onClick={() => setEditingNote(true)}
                className="flex-1 inline-flex items-center justify-center gap-1.5 py-2.5 px-3 rounded-xl border-2 border-slate-300 text-[#172554] text-[15px] font-bold hover:border-[#3B82F6] transition-colors"
              >
                <Edit3 className="h-4 w-4" />
                {memory.caption || memory.note_text ? "Edit Note" : "Add Note"}
              </button>
            )}
            {isMedia && onDelete && (
              <button
                type="button"
                onClick={() => onDelete(memory)}
                className="inline-flex items-center justify-center gap-1.5 py-2.5 px-4 rounded-xl bg-[#FF6B6B]/15 text-rose-700 text-[15px] font-bold hover:bg-[#FF6B6B] hover:text-white transition-colors"
              >
                <Trash2 className="h-4 w-4" />
                Delete
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
