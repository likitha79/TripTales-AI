import React, { useCallback, useEffect, useState } from "react";
import { Feather, Sparkles } from "lucide-react";
import {
  deleteStoryVersion,
  editStory,
  fetchStories,
  generateDailySummaries,
  generateStory,
  regenerateStory,
  selectStoryVersion,
} from "../api/client.js";
import EmptyState from "../components/EmptyState.jsx";
import ErrorMessage from "../components/ErrorMessage.jsx";
import LoadingState from "../components/LoadingState.jsx";

const STORY_STYLES = [
  { value: "emotional_nostalgic", label: "Emotional & Nostalgic" },
  { value: "adventure_exciting", label: "Adventure & Exciting" },
  { value: "cinematic_descriptive", label: "Cinematic & Descriptive" },
  { value: "simple_personal_diary", label: "Simple Personal Diary" },
  { value: "professional_travel_blog", label: "Professional Travel Blog" },
  { value: "social_media_short", label: "Short Social Media" },
];

export default function Stories({ token, selectedTrip, onNavigate }) {
  const [stories, setStories] = useState([]);
  const [loading, setLoading] = useState(false);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");

  const [style, setStyle] = useState("simple_personal_diary");
  const [instructions, setInstructions] = useState("");

  const [editingId, setEditingId] = useState("");
  const [editTitle, setEditTitle] = useState("");
  const [editContent, setEditContent] = useState("");

  const [dailySummaries, setDailySummaries] = useState([]);

  const loadData = useCallback(async () => {
    if (!token || !selectedTrip) return;
    setLoading(true);
    setError("");
    try {
      const storyList = await fetchStories(token, selectedTrip.id);
      setStories(storyList);
    } catch (err) {
      setError(err.message || "Failed to load stories.");
    } finally {
      setLoading(false);
    }
  }, [token, selectedTrip]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  async function handleGenerate(e) {
    e.preventDefault();
    setWorking(true);
    setError("");
    try {
      await generateStory(token, selectedTrip.id, {
        writing_style: style,
        instructions: instructions || null,
        include_daily_summaries: true,
      });
      setInstructions("");
      await loadData();
    } catch (err) {
      setError(err.message || "Failed to generate story.");
    } finally {
      setWorking(false);
    }
  }

  async function handleRegenerate(storyId) {
    setWorking(true);
    setError("");
    try {
      await regenerateStory(token, selectedTrip.id, storyId, {
        writing_style: style,
        instructions: instructions || null,
        include_daily_summaries: true,
      });
      await loadData();
    } catch (err) {
      setError(err.message || "Failed to regenerate story.");
    } finally {
      setWorking(false);
    }
  }

  async function handleSelectFinal(storyId) {
    setWorking(true);
    setError("");
    try {
      await selectStoryVersion(token, selectedTrip.id, storyId);
      await loadData();
    } catch (err) {
      setError(err.message || "Failed to select story version.");
    } finally {
      setWorking(false);
    }
  }

  async function handleSaveEdit(e) {
    e.preventDefault();
    setWorking(true);
    setError("");
    try {
      await editStory(token, selectedTrip.id, editingId, {
        title: editTitle,
        content: editContent,
      });
      setEditingId("");
      await loadData();
    } catch (err) {
      setError(err.message || "Failed to save story edits.");
    } finally {
      setWorking(false);
    }
  }

  async function handleDelete(storyId) {
    setError("");
    try {
      await deleteStoryVersion(token, selectedTrip.id, storyId);
      await loadData();
    } catch (err) {
      setError(err.message || "Failed to delete story.");
    }
  }

  async function handleDailySummaries() {
    setWorking(true);
    setError("");
    try {
      const res = await generateDailySummaries(token, selectedTrip.id, {
        writing_style: style,
        instructions: instructions || null,
      });
      setDailySummaries(res.daily_summaries || []);
    } catch (err) {
      setError(err.message || "Failed to generate daily summaries.");
    } finally {
      setWorking(false);
    }
  }

  if (!selectedTrip) {
    return (
      <EmptyState
        title="No trip selected"
        description="Select a trip to generate grounded AI travel stories and captions."
        actionLabel="Go to My Trips"
        onAction={() => onNavigate("trips")}
      />
    );
  }

  return (
    <div className="space-y-8 w-full">
      <div className="relative overflow-hidden rounded-3xl bg-gradient-to-r from-[#172554] via-[#8B5CF6] to-[#FF6B6B] p-7 sm:p-9 text-white shadow-xl">
        <div className="flex items-center gap-4">
          <div className="p-3.5 rounded-2xl bg-white/20 backdrop-blur-xs text-white shadow-sm">
            <Feather className="h-7 w-7" />
          </div>
          <div>
            <h2 className="text-4xl sm:text-[42px] font-extrabold tracking-tight leading-tight">
              AI Travel Storytelling
            </h2>
            <p className="text-[17px] font-medium text-white/90 mt-1.5 max-w-2xl">
              Craft magazine-style travel narratives, social media posts, titles, and quotes
            </p>
          </div>
        </div>
      </div>

      <form
        onSubmit={handleGenerate}
        className="bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#172554]/10 shadow-md space-y-6"
      >
        <div className="space-y-3">
          <span className="block text-[14px] font-extrabold uppercase tracking-wider text-[#8B5CF6]">
            Choose Writing Style
          </span>
          <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
            {STORY_STYLES.map((s) => {
              const active = style === s.value;
              return (
                <button
                  key={s.value}
                  type="button"
                  onClick={() => setStyle(s.value)}
                  className={`text-left p-3.5 rounded-2xl border-2 text-[15px] font-bold transition-all ${
                    active
                      ? "bg-[#8B5CF6] text-white border-[#8B5CF6] shadow-md"
                      : "bg-[#FFF8EE] text-[#172554] border-[#172554]/15 hover:border-[#8B5CF6]"
                  }`}
                >
                  {s.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <label className="flex flex-col">
            <span className="text-[14px] font-bold text-[#172554]/80 mb-1.5">Writing Style</span>
            <select
              aria-label="Writing style"
              value={style}
              onChange={(e) => setStyle(e.target.value)}
              className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3.5 py-2.5 text-[16px] font-medium text-[#172554]"
            >
              {STORY_STYLES.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col md:col-span-2">
            <span className="text-[14px] font-bold text-[#172554]/80 mb-1.5">
              Optional Revision / Focus Instructions
            </span>
            <input
              type="text"
              placeholder="e.g., Emphasize quiet morning walks"
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
              className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-4 py-2.5 text-[16px] font-medium text-[#172554]"
            />
          </label>
        </div>

        <div className="flex flex-wrap gap-3">
          <button
            type="submit"
            disabled={working}
            className="inline-flex items-center gap-2 px-6 py-3 rounded-2xl bg-[#0D9488] text-white text-[16px] font-bold hover:bg-[#0F766E] disabled:opacity-50 shadow-md transition-colors"
          >
            <Sparkles className="h-5 w-5" />
            {working ? "Generating..." : "Generate Travel Story"}
          </button>
          <button
            type="button"
            disabled={working}
            onClick={handleDailySummaries}
            className="px-5 py-3 rounded-2xl border-2 border-[#172554]/20 text-[#172554] text-[15px] font-bold hover:bg-[#FFF8EE] disabled:opacity-50 transition-colors"
          >
            Generate Daily Summaries
          </button>
        </div>
      </form>

      <ErrorMessage message={error} onDismiss={() => setError("")} />

      {editingId && (
        <form
          onSubmit={handleSaveEdit}
          className="bg-[#FFF8EE] p-6 sm:p-7 rounded-3xl border-2 border-[#FBBF24] shadow-md space-y-4"
        >
          <h3 className="text-[22px] font-extrabold text-[#172554]">Edit Story into New Revised Version</h3>
          <input
            type="text"
            required
            value={editTitle}
            onChange={(e) => setEditTitle(e.target.value)}
            className="w-full border-2 border-[#172554]/15 bg-white rounded-xl px-4 py-2.5 text-[16px] font-semibold text-[#172554]"
          />
          <textarea
            required
            rows={5}
            value={editContent}
            onChange={(e) => setEditContent(e.target.value)}
            className="w-full border-2 border-[#172554]/15 bg-white rounded-xl px-4 py-2.5 text-[16px] font-medium text-[#172554]"
          />
          <div className="flex gap-3">
            <button
              type="submit"
              disabled={working}
              className="px-5 py-2.5 rounded-xl bg-[#0D9488] text-white text-[15px] font-bold hover:bg-[#0F766E]"
            >
              Save Revised Version
            </button>
            <button
              type="button"
              onClick={() => setEditingId("")}
              className="px-5 py-2.5 rounded-xl border-2 border-[#172554]/20 bg-white text-[#172554] text-[15px] font-bold"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <LoadingState message="Loading generated stories..." />
      ) : stories.length === 0 ? (
        <EmptyState
          title="No stories generated yet"
          description="Choose a writing style above to craft a grounded travel narrative from your memories."
        />
      ) : (
        <div className="space-y-5">
          {stories.map((story) => (
            <div
              key={story.id}
              className={`bg-white p-6 sm:p-8 rounded-3xl border-2 shadow-md space-y-4 ${
                story.is_selected ? "border-[#0D9488] ring-4 ring-[#0D9488]/15" : "border-[#172554]/10"
              }`}
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[13px] font-bold uppercase px-3 py-1 rounded-full bg-[#8B5CF6]/15 text-[#8B5CF6]">
                      v{story.version} • {story.writing_style.replace(/_/g, " ")}
                    </span>
                    {story.is_selected && (
                      <span className="text-[13px] font-bold px-3 py-1 rounded-full bg-[#0D9488] text-white">
                        Selected Final
                      </span>
                    )}
                  </div>
                  <h3 className="text-[24px] font-extrabold text-[#172554] mt-2">{story.title}</h3>
                </div>

                <div className="flex flex-wrap gap-2 text-[14px] font-bold">
                  {!story.is_selected && (
                    <button
                      type="button"
                      onClick={() => handleSelectFinal(story.id)}
                      className="px-4 py-2 rounded-xl bg-[#0D9488] text-white hover:bg-[#0F766E]"
                    >
                      Select Final
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setEditingId(story.id);
                      setEditTitle(story.title);
                      setEditContent(story.content);
                    }}
                    className="px-4 py-2 rounded-xl border-2 border-[#172554]/20 text-[#172554] hover:bg-[#FFF8EE]"
                  >
                    Edit
                  </button>
                  <button
                    type="button"
                    disabled={working}
                    onClick={() => handleRegenerate(story.id)}
                    className="px-4 py-2 rounded-xl border-2 border-[#3B82F6]/40 text-[#3B82F6] hover:bg-[#3B82F6]/10"
                  >
                    Regenerate
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(story.id)}
                    className="px-4 py-2 rounded-xl border-2 border-[#FF6B6B]/40 text-[#FF6B6B] hover:bg-[#FF6B6B]/10"
                  >
                    Delete
                  </button>
                </div>
              </div>

              <p className="text-[16px] sm:text-[17px] font-medium text-[#172554]/90 whitespace-pre-line leading-relaxed">
                {story.content}
              </p>

              {story.daily_summaries?.length > 0 && (
                <div className="pt-4 border-t-2 border-[#FFF8EE] space-y-3">
                  <p className="text-[13px] font-extrabold text-[#0D9488] uppercase tracking-wider">Daily Summaries</p>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {story.daily_summaries.map((d) => (
                      <div key={d.day_number} className="p-4 rounded-2xl bg-[#FFF8EE] border-2 border-[#FBBF24]/30">
                        <p className="text-[15px] font-bold text-[#172554]">
                          Day {d.day_number} ({d.travel_date})
                        </p>
                        <p className="text-[15px] font-medium text-[#172554]/80 mt-1">{d.summary}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {dailySummaries.length > 0 && (
        <div className="bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#0D9488]/20 shadow-md space-y-4">
          <h3 className="text-[24px] font-extrabold text-[#172554]">Standalone Daily Summaries</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {dailySummaries.map((d) => (
              <div key={d.day_number} className="p-4 rounded-2xl bg-[#FFF8EE] border-2 border-[#0D9488]/20">
                <p className="text-[16px] font-bold text-[#172554]">
                  Day {d.day_number} • {d.travel_date}
                </p>
                <p className="text-[15px] font-medium text-[#172554]/80 mt-1.5">{d.summary}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
