import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Download,
  Eye,
  FileText,
  Image as ImageIcon,
  Layers,
  MapPin,
  Plus,
  Sparkles,
  Trash2,
} from "lucide-react";
import {
  addJournalPhoto,
  createJournal,
  deleteJournal,
  downloadJournalPdf,
  fetchJournalPreview,
  fetchJournals,
  fetchMemories,
  generateCreativeKit,
  removeJournalPhoto,
  updateJournal,
} from "../api/client.js";
import AuthenticatedThumbnail from "../components/AuthenticatedThumbnail.jsx";
import EmptyState from "../components/EmptyState.jsx";
import ErrorMessage from "../components/ErrorMessage.jsx";
import LoadingState from "../components/LoadingState.jsx";

const STEPS = [
  { id: 1, key: "cover", label: "Cover", icon: ImageIcon },
  { id: 2, key: "intro", label: "Introduction", icon: FileText },
  { id: 3, key: "chapters", label: "Chapters", icon: Layers },
  { id: 4, key: "preview", label: "Preview & Export", icon: Eye },
];

const THEMES = [
  {
    value: "classic",
    label: "Classic",
    desc: "Warm navy & amber serif look",
    bg: "bg-[#FFFDF8]",
    border: "border-[#1E3A5F]",
    accent: "text-[#B45309]",
    titleClass: "font-serif text-[#1E3A5F]",
    swatch: "from-[#1E3A5F] to-[#B45309]",
  },
  {
    value: "minimal",
    label: "Minimal",
    desc: "Clean modern gallery layout",
    bg: "bg-white",
    border: "border-[#111827]",
    accent: "text-[#6B7280]",
    titleClass: "font-sans text-[#111827]",
    swatch: "from-[#111827] to-[#6B7280]",
  },
  {
    value: "adventure",
    label: "Adventure",
    desc: "Rich forest green & sunset gold",
    bg: "bg-[#F6FBF9]",
    border: "border-[#065F46]",
    accent: "text-[#D97706]",
    titleClass: "font-sans text-[#065F46]",
    swatch: "from-[#065F46] to-[#D97706]",
  },
  {
    value: "elegant",
    label: "Elegant",
    desc: "Deep plum & rose editorial",
    bg: "bg-[#FCF9FF]",
    border: "border-[#4C1D95]",
    accent: "text-[#9D174D]",
    titleClass: "font-serif text-[#4C1D95]",
    swatch: "from-[#4C1D95] to-[#9D174D]",
  },
];

const COVER_LAYOUTS = [
  { value: "centered", label: "Centered Classic", desc: "Balanced center-aligned title & photo" },
  { value: "editorial", label: "Editorial Left", desc: "Magazine-style left typography" },
  { value: "framed", label: "Framed Keepsake", desc: "Bordered archival photo-book frame" },
];

export default function Journal({ token, selectedTrip, onNavigate }) {
  const [journals, setJournals] = useState([]);
  const [photos, setPhotos] = useState([]);
  const [activeJournal, setActiveJournal] = useState(null);
  const [step, setStep] = useState(1);

  const [theme, setTheme] = useState("classic");
  const [coverLayout, setCoverLayout] = useState("centered");
  const [coverTitle, setCoverTitle] = useState("");
  const [coverSubtitle, setCoverSubtitle] = useState("");
  const [coverPhotoId, setCoverPhotoId] = useState("");
  const [introduction, setIntroduction] = useState("");
  const [chapters, setChapters] = useState([]);

  const [expandedChapterIds, setExpandedChapterIds] = useState({});
  const [chapterAddPhotoIds, setChapterAddPhotoIds] = useState({});
  const [previewPageIndex, setPreviewPageIndex] = useState(0);

  const [loading, setLoading] = useState(false);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const syncFromJournal = useCallback(
    (journal) => {
      if (!journal) {
        setTheme("classic");
        setCoverLayout("centered");
        setCoverTitle(selectedTrip?.title || "");
        setCoverSubtitle("");
        setCoverPhotoId("");
        setIntroduction(selectedTrip?.description || "");
        setChapters([]);
        return;
      }
      setTheme(journal.theme || "classic");
      setCoverLayout(journal.cover_layout || "centered");
      setCoverTitle(journal.cover_title || selectedTrip?.title || "");
      setCoverSubtitle(journal.cover_subtitle || "");
      setCoverPhotoId(journal.cover_photo_memory_id || "");
      setIntroduction(journal.introduction || "");
      const chList = Array.isArray(journal.chapters) ? journal.chapters : [];
      setChapters(chList);
      if (chList.length > 0) {
        setExpandedChapterIds((prev) =>
          Object.keys(prev).length > 0 ? prev : { [chList[0].chapter_id]: true }
        );
      }
    },
    [selectedTrip]
  );

  const loadJournals = useCallback(async () => {
    if (!token || !selectedTrip) return;
    setLoading(true);
    setError("");
    try {
      const [jList, pList] = await Promise.all([
        fetchJournals(token, selectedTrip.id),
        fetchMemories(token, selectedTrip.id, "photo"),
      ]);
      setJournals(jList);
      setPhotos(pList);
      setActiveJournal((prev) => {
        const next = prev ? jList.find((j) => j.id === prev.id) || jList[0] || null : jList[0] || null;
        syncFromJournal(next);
        return next;
      });
    } catch (err) {
      setError(err.message || "Failed to load journals.");
    } finally {
      setLoading(false);
    }
  }, [token, selectedTrip, syncFromJournal]);

  useEffect(() => {
    loadJournals();
  }, [loadJournals]);

  const activeTheme = useMemo(
    () => THEMES.find((t) => t.value === theme) || THEMES[0],
    [theme]
  );

  const photosById = useMemo(() => {
    const map = {};
    for (const p of photos) {
      map[p.id] = p;
    }
    return map;
  }, [photos]);

  const bookPages = useMemo(() => {
    if (!activeJournal) return [];
    const pages = [{ type: "cover", id: "page-cover" }, { type: "intro", id: "page-intro" }];
    for (const ch of chapters) {
      pages.push({ type: "chapter", id: `page-${ch.chapter_id}`, chapter: ch });
    }
    return pages;
  }, [activeJournal, chapters]);

  useEffect(() => {
    if (previewPageIndex >= bookPages.length && bookPages.length > 0) {
      setPreviewPageIndex(bookPages.length - 1);
    }
  }, [bookPages.length, previewPageIndex]);

  async function handleSuggestCoverTitle() {
    if (!selectedTrip) return;
    setWorking(true);
    setError("");
    setMessage("");
    try {
      const kit = await generateCreativeKit(token, selectedTrip.id, {
        writing_style: "simple_personal_diary",
        post_length: "short",
      });
      if (kit.creative_titles?.length > 0) {
        setCoverTitle(kit.creative_titles[0]);
        setMessage("Suggested cover title applied.");
      }
      if (!coverSubtitle && kit.quotes?.length > 0) {
        setCoverSubtitle(kit.quotes[0].text);
      }
    } catch (err) {
      setError(err.message || "Failed to suggest cover title.");
    } finally {
      setWorking(false);
    }
  }

  async function handleSuggestIntroduction() {
    if (!selectedTrip) return;
    setWorking(true);
    setError("");
    setMessage("");
    try {
      const kit = await generateCreativeKit(token, selectedTrip.id, {
        writing_style: "emotional_nostalgic",
        post_length: "medium",
      });
      const candidate =
        kit.closing_messages?.[0] ||
        kit.instagram_posts?.[0]?.text ||
        kit.facebook_posts?.[0]?.text ||
        "";
      if (candidate) {
        setIntroduction(candidate);
        setMessage("AI introduction suggestion added. Feel free to edit it.");
      } else {
        setError("Not enough trip memories yet to suggest an introduction.");
      }
    } catch (err) {
      setError(err.message || "Failed to suggest introduction.");
    } finally {
      setWorking(false);
    }
  }

  async function handleCreateJournal() {
    if (!selectedTrip) return;
    setWorking(true);
    setError("");
    setMessage("");
    try {
      const created = await createJournal(token, selectedTrip.id, {
        theme,
        cover_layout: coverLayout,
        cover_title: coverTitle || selectedTrip.title || null,
        cover_subtitle: coverSubtitle || null,
        cover_photo_memory_id: coverPhotoId || null,
        introduction: introduction || null,
        exclude_cover_from_chapters: true,
      });
      setActiveJournal(created);
      syncFromJournal(created);
      setStep(2);
      setMessage("Digital journal created.");
      await loadJournals();
    } catch (err) {
      setError(err.message || "Failed to create journal.");
    } finally {
      setWorking(false);
    }
  }

  async function persistJournalUpdates(nextStep = null) {
    if (!activeJournal) return;
    setWorking(true);
    setError("");
    setMessage("");
    try {
      const updated = await updateJournal(token, selectedTrip.id, activeJournal.id, {
        cover_title: coverTitle || selectedTrip.title,
        cover_subtitle: coverSubtitle || null,
        cover_layout: coverLayout,
        cover_photo_memory_id: coverPhotoId || null,
        introduction: introduction || null,
        theme,
        chapters: chapters.map((ch) => ({
          chapter_id: ch.chapter_id,
          title: ch.title,
          story_text: ch.story_text,
          photos: ch.photos,
        })),
      });
      setActiveJournal(updated);
      syncFromJournal(updated);
      setMessage("Journal saved.");
      if (nextStep !== null) {
        setStep(nextStep);
      }
    } catch (err) {
      setError(err.message || "Failed to save journal.");
    } finally {
      setWorking(false);
    }
  }

  async function handleSelectCoverPhoto(memoryId) {
    setCoverPhotoId(memoryId);
    if (!activeJournal) return;
    setWorking(true);
    setError("");
    setMessage("");
    try {
      const cleanedChapters = chapters.map((ch) => ({
        chapter_id: ch.chapter_id,
        title: ch.title,
        story_text: ch.story_text,
        photos: (ch.photos || []).filter((p) => p.memory_id !== memoryId),
      }));
      const updated = await updateJournal(token, selectedTrip.id, activeJournal.id, {
        cover_photo_memory_id: memoryId,
        chapters: cleanedChapters,
      });
      setActiveJournal(updated);
      syncFromJournal(updated);
      setMessage("Cover photo updated.");
    } catch (err) {
      setError(err.message || "Failed to update cover photo.");
    } finally {
      setWorking(false);
    }
  }

  async function handleMoveChapter(index, direction) {
    if (!activeJournal) return;
    const nextIndex = index + direction;
    if (nextIndex < 0 || nextIndex >= chapters.length) return;
    const reordered = [...chapters];
    const [moved] = reordered.splice(index, 1);
    reordered.splice(nextIndex, 0, moved);

    setWorking(true);
    setError("");
    try {
      const updated = await updateJournal(token, selectedTrip.id, activeJournal.id, {
        chapter_order: reordered.map((c) => c.chapter_id),
      });
      setActiveJournal(updated);
      syncFromJournal(updated);
    } catch (err) {
      setError(err.message || "Failed to reorder chapters.");
    } finally {
      setWorking(false);
    }
  }

  async function handleAddPhotoToChapter(chapterId) {
    const memoryId = chapterAddPhotoIds[chapterId];
    if (!activeJournal || !memoryId) return;
    setWorking(true);
    setError("");
    setMessage("");
    try {
      const updated = await addJournalPhoto(token, selectedTrip.id, activeJournal.id, {
        memory_id: memoryId,
        chapter_id: chapterId,
      });
      setActiveJournal(updated);
      syncFromJournal(updated);
      setChapterAddPhotoIds((prev) => ({ ...prev, [chapterId]: "" }));
      setMessage("Photo added to chapter.");
    } catch (err) {
      setError(err.message || "Failed to add photo.");
    } finally {
      setWorking(false);
    }
  }

  async function handleRemovePhoto(memoryId) {
    if (!activeJournal) return;
    setWorking(true);
    setError("");
    setMessage("");
    try {
      const updated = await removeJournalPhoto(
        token,
        selectedTrip.id,
        activeJournal.id,
        memoryId
      );
      setActiveJournal(updated);
      syncFromJournal(updated);
      setMessage("Photo removed from chapter.");
    } catch (err) {
      setError(err.message || "Failed to remove photo.");
    } finally {
      setWorking(false);
    }
  }

  async function handleOpenPreviewStep() {
    if (!activeJournal) return;
    setWorking(true);
    setError("");
    try {
      await persistJournalUpdates(4);
      const preview = await fetchJournalPreview(token, selectedTrip.id, activeJournal.id);
      setActiveJournal(preview);
      syncFromJournal(preview);
      setPreviewPageIndex(0);
    } catch (err) {
      setError(err.message || "Failed to load journal preview.");
    } finally {
      setWorking(false);
    }
  }

  async function handleExportPdf() {
    if (!activeJournal) return;
    setWorking(true);
    setError("");
    try {
      await downloadJournalPdf(
        token,
        selectedTrip.id,
        activeJournal.id,
        `${coverTitle || activeJournal.cover_title || "journal"}.pdf`
      );
      setMessage("PDF download started.");
    } catch (err) {
      setError(err.message || "Failed to export PDF.");
    } finally {
      setWorking(false);
    }
  }

  async function handleDeleteJournal(journalId) {
    setError("");
    setMessage("");
    try {
      await deleteJournal(token, selectedTrip.id, journalId);
      setActiveJournal(null);
      setStep(1);
      await loadJournals();
    } catch (err) {
      setError(err.message || "Failed to delete journal.");
    }
  }

  function updateLocalChapter(chapterId, patch) {
    setChapters((prev) =>
      prev.map((ch) => (ch.chapter_id === chapterId ? { ...ch, ...patch } : ch))
    );
  }

  if (!selectedTrip) {
    return (
      <EmptyState
        title="No trip selected"
        description="Select a trip to create, customize, preview, and export a Digital Travel Journal."
        actionLabel="Go to My Trips"
        onAction={() => onNavigate("trips")}
      />
    );
  }

  const currentPage = bookPages[previewPageIndex] || bookPages[0];

  return (
    <div className="space-y-8 w-full">
      <div className="relative overflow-hidden rounded-3xl bg-gradient-to-r from-[#172554] via-[#FF8A3D] to-[#FF6B6B] p-7 sm:p-9 text-white shadow-xl">
        <div className="flex flex-wrap items-center justify-between gap-5">
          <div className="flex items-center gap-4">
            <div className="p-3.5 rounded-2xl bg-white/20 backdrop-blur-xs text-white shadow-sm">
              <BookOpen className="h-7 w-7" />
            </div>
            <div>
              <h2 className="text-4xl sm:text-[42px] font-extrabold tracking-tight leading-tight">
                Digital Travel Journal &amp; PDF Export
              </h2>
              <p className="text-[17px] font-medium text-white/90 mt-1.5">
                Create a guided travel photo book: design your cover, craft your story, and export a printable PDF
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {journals.length > 0 && (
              <select
                aria-label="Select journal"
                value={activeJournal?.id || ""}
                onChange={(e) => {
                  const found = journals.find((j) => j.id === e.target.value) || null;
                  setActiveJournal(found);
                  syncFromJournal(found);
                  setStep(1);
                }}
                className="border-2 border-white/40 bg-white text-[#172554] rounded-2xl px-4 py-3 text-[15px] font-bold"
              >
                {journals.map((j) => (
                  <option key={j.id} value={j.id}>
                    {j.cover_title} ({j.theme})
                  </option>
                ))}
              </select>
            )}
            {activeJournal && (
              <button
                type="button"
                disabled={working}
                onClick={handleExportPdf}
                className="inline-flex items-center gap-2 px-5 py-3 rounded-2xl bg-[#0D9488] hover:bg-[#0F766E] text-white text-[15px] font-bold disabled:opacity-50 shadow-lg transition-all cursor-pointer"
              >
                <Download className="h-4 w-4" />
                Download PDF
              </button>
            )}
            <button
              type="button"
              disabled={working}
              onClick={handleCreateJournal}
              className="inline-flex items-center gap-2 px-5 py-3 rounded-2xl bg-[#172554] hover:bg-[#0F172A] text-white text-[15px] font-bold disabled:opacity-50 shadow-lg transition-all cursor-pointer"
            >
              <Plus className="h-4 w-4" />
              New Journal
            </button>
          </div>
        </div>
      </div>

      <ErrorMessage message={error} onDismiss={() => setError("")} />
      {message && (
        <div className="bg-[#ECFDF5] border-2 border-[#0D9488]/35 text-[#172554] rounded-2xl px-5 py-4 text-[15px] font-bold">
          {message}
        </div>
      )}

      {loading ? (
        <LoadingState message="Loading your digital travel journal..." />
      ) : (
        <div className="space-y-6">
          {/* Guided Step Indicator */}
          <nav
            aria-label="Journal creation steps"
            className="bg-white rounded-3xl border-2 border-[#172554]/10 p-4 sm:p-5 shadow-sm"
          >
            <ol className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              {STEPS.map((s) => {
                const Icon = s.icon;
                const isCurrent = step === s.id;
                const isCompleted = activeJournal && step > s.id;
                const isDisabled = !activeJournal && s.id > 1;
                return (
                  <li key={s.id}>
                    <button
                      type="button"
                      disabled={isDisabled}
                      onClick={() => {
                        if (s.id === 4 && activeJournal) {
                          handleOpenPreviewStep();
                        } else {
                          setStep(s.id);
                        }
                      }}
                      className={`w-full flex items-center gap-3 px-4 py-3 rounded-2xl text-left border-2 transition-all cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
                        isCurrent
                          ? "bg-[#172554] text-white border-[#172554] shadow-md"
                          : isCompleted
                            ? "bg-[#ECFDF5] text-[#172554] border-[#0D9488]/35 hover:border-[#0D9488]"
                            : "bg-[#FFF8EE]/60 text-[#172554] border-[#172554]/10 hover:border-[#172554]/30"
                      }`}
                    >
                      <span
                        className={`h-8 w-8 rounded-xl flex items-center justify-center text-[13px] font-extrabold shrink-0 ${
                          isCurrent
                            ? "bg-white/20 text-white"
                            : isCompleted
                              ? "bg-[#0D9488] text-white"
                              : "bg-white text-[#172554]"
                        }`}
                      >
                        {isCompleted ? <Check className="h-4 w-4" /> : s.id}
                      </span>
                      <div className="min-w-0">
                        <p className="text-[11px] uppercase tracking-wider font-bold opacity-75">
                          Step {s.id}
                        </p>
                        <p className="text-[15px] font-extrabold truncate flex items-center gap-1.5">
                          <Icon className="h-4 w-4 shrink-0" />
                          {s.label}
                        </p>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ol>
          </nav>

          {/* STEP 1: DESIGN YOUR COVER */}
          {step === 1 && (
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-8 items-start">
              <div className="xl:col-span-7 bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#172554]/10 shadow-md space-y-6">
                <div>
                  <h3 className="text-[26px] font-extrabold text-[#172554]">
                    Step 1 — Design Your Cover
                  </h3>
                  <p className="text-[15px] font-medium text-[#172554]/70 mt-1">
                    Choose a title, visual theme, layout, and cover photograph for your travel book.
                  </p>
                </div>

                <div className="space-y-4">
                  <label className="block">
                    <span className="text-[14px] font-bold text-[#172554]/85 block mb-1.5">
                      Journal Title
                    </span>
                    <div className="flex flex-wrap gap-2.5">
                      <input
                        type="text"
                        value={coverTitle}
                        onChange={(e) => setCoverTitle(e.target.value)}
                        placeholder={selectedTrip.title}
                        className="flex-1 min-w-[200px] border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-4 py-3 text-[16px] font-semibold text-[#172554]"
                      />
                      <button
                        type="button"
                        disabled={working}
                        onClick={handleSuggestCoverTitle}
                        className="inline-flex items-center gap-1.5 px-4 py-3 rounded-xl border-2 border-[#8B5CF6] text-[#8B5CF6] text-[14px] font-bold hover:bg-[#8B5CF6] hover:text-white disabled:opacity-50 transition-colors cursor-pointer"
                      >
                        <Sparkles className="h-4 w-4" />
                        Suggest Title
                      </button>
                    </div>
                  </label>

                  <label className="block">
                    <span className="text-[14px] font-bold text-[#172554]/85 block mb-1.5">
                      Subtitle (Optional)
                    </span>
                    <input
                      type="text"
                      value={coverSubtitle}
                      onChange={(e) => setCoverSubtitle(e.target.value)}
                      placeholder="e.g., Sunsets, temples, and coastal walks"
                      className="w-full border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-4 py-3 text-[16px] font-medium text-[#172554]"
                    />
                  </label>
                </div>

                <div className="space-y-2.5">
                  <span className="text-[14px] font-bold text-[#172554]/85 block">
                    Book Theme
                  </span>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                    {THEMES.map((t) => {
                      const selected = theme === t.value;
                      return (
                        <button
                          key={t.value}
                          type="button"
                          onClick={() => setTheme(t.value)}
                          className={`p-3.5 rounded-2xl border-2 text-left transition-all cursor-pointer ${
                            selected
                              ? "border-[#0D9488] bg-[#ECFDF5] shadow-sm"
                              : "border-[#172554]/12 bg-[#FFF8EE]/50 hover:border-[#172554]/30"
                          }`}
                        >
                          <div className={`h-3 w-full rounded-full bg-gradient-to-r ${t.swatch} mb-2.5`} />
                          <p className="text-[15px] font-extrabold text-[#172554]">{t.label}</p>
                          <p className="text-[12px] font-medium text-[#172554]/65 mt-0.5">{t.desc}</p>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="space-y-2.5">
                  <span className="text-[14px] font-bold text-[#172554]/85 block">
                    Cover Layout
                  </span>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    {COVER_LAYOUTS.map((l) => {
                      const selected = coverLayout === l.value;
                      return (
                        <button
                          key={l.value}
                          type="button"
                          onClick={() => setCoverLayout(l.value)}
                          className={`p-3.5 rounded-2xl border-2 text-left transition-all cursor-pointer ${
                            selected
                              ? "border-[#0D9488] bg-[#ECFDF5] shadow-sm"
                              : "border-[#172554]/12 bg-[#FFF8EE]/50 hover:border-[#172554]/30"
                          }`}
                        >
                          <p className="text-[15px] font-extrabold text-[#172554]">{l.label}</p>
                          <p className="text-[12px] font-medium text-[#172554]/65 mt-0.5">{l.desc}</p>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[14px] font-bold text-[#172554]/85">
                      Select Cover Photograph
                    </span>
                    <span className="text-[12px] font-semibold text-[#0D9488]">
                      Dedicated to Cover Page (not duplicated in chapters)
                    </span>
                  </div>
                  {photos.length === 0 ? (
                    <p className="text-[14px] font-medium text-[#172554]/65 bg-[#FFF8EE] p-4 rounded-2xl">
                      No uploaded trip photos yet. You can still design your cover and add photos later.
                    </p>
                  ) : (
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 max-h-72 overflow-y-auto pr-1">
                      {photos.map((p) => {
                        const isCover = coverPhotoId === p.id;
                        return (
                          <button
                            key={p.id}
                            type="button"
                            onClick={() => handleSelectCoverPhoto(p.id)}
                            className={`relative rounded-2xl overflow-hidden border-3 transition-all text-left cursor-pointer ${
                              isCover
                                ? "border-[#0D9488] ring-2 ring-[#0D9488]/30"
                                : "border-[#172554]/10 hover:border-[#0D9488]/50"
                            }`}
                          >
                            <AuthenticatedThumbnail
                              token={token}
                              thumbnailUrl={`/api/trips/${selectedTrip.id}/memories/${p.id}/media`}
                              alt={p.caption || p.original_filename || "Trip photo"}
                              className="w-full h-28 object-cover"
                            />
                            {isCover && (
                              <span className="absolute top-2 left-2 px-2 py-0.5 rounded-full bg-[#0D9488] text-white text-[11px] font-extrabold shadow-xs">
                                Cover Photo
                              </span>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 pt-4 border-t border-[#172554]/10">
                  {activeJournal && (
                    <button
                      type="button"
                      onClick={() => handleDeleteJournal(activeJournal.id)}
                      className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl border-2 border-[#FF6B6B]/40 text-[#BE123C] text-[14px] font-bold hover:bg-[#FFF1F2] cursor-pointer"
                    >
                      <Trash2 className="h-4 w-4" />
                      Delete Journal
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={working}
                    onClick={() =>
                      activeJournal ? persistJournalUpdates(2) : handleCreateJournal()
                    }
                    className="ml-auto inline-flex items-center gap-2 px-6 py-3 rounded-2xl bg-[#0D9488] text-white text-[15px] font-extrabold hover:bg-[#0F766E] disabled:opacity-50 shadow-md cursor-pointer"
                  >
                    {activeJournal ? "Save & Continue" : "Create Journal & Continue"}
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </div>
              </div>

              {/* Live Cover Preview */}
              <div className="xl:col-span-5 bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#172554]/10 shadow-md space-y-4">
                <p className="text-[13px] font-extrabold uppercase tracking-wider text-[#0D9488]">
                  Live Cover Preview (Page 1)
                </p>
                <div
                  className={`rounded-3xl p-7 sm:p-9 min-h-[460px] flex flex-col justify-between shadow-inner ${activeTheme.bg} ${
                    coverLayout === "framed"
                      ? `border-4 ${activeTheme.border}`
                      : `border-2 border-[#172554]/15`
                  } ${coverLayout === "editorial" ? "text-left" : "text-center"}`}
                >
                  <div className="space-y-2.5">
                    <span className={`inline-block text-[11px] font-extrabold uppercase tracking-widest ${activeTheme.accent}`}>
                      {activeTheme.label} Edition
                    </span>
                    <h4 className={`text-3xl sm:text-4xl font-extrabold leading-tight ${activeTheme.titleClass}`}>
                      {coverTitle || selectedTrip.title}
                    </h4>
                    {coverSubtitle && (
                      <p className={`text-[16px] italic font-medium ${activeTheme.accent}`}>
                        {coverSubtitle}
                      </p>
                    )}
                    <p className="text-[13px] font-bold text-[#172554]/70">
                      {selectedTrip.destination} • {selectedTrip.start_date} to {selectedTrip.end_date}
                    </p>
                  </div>

                  {coverPhotoId ? (
                    <div className="my-5">
                      <AuthenticatedThumbnail
                        token={token}
                        thumbnailUrl={`/api/trips/${selectedTrip.id}/memories/${coverPhotoId}/media`}
                        alt={coverTitle || selectedTrip.title}
                        className="w-full h-60 object-cover rounded-2xl shadow-lg"
                      />
                    </div>
                  ) : (
                    <div className="my-6 h-52 rounded-2xl border-2 border-dashed border-[#172554]/20 flex items-center justify-center text-[14px] font-semibold text-[#172554]/50">
                      Select a cover photo to preview here
                    </div>
                  )}

                  <p className="text-[12px] font-bold uppercase tracking-widest text-[#172554]/50">
                    TripTales AI Keepsake Book
                  </p>
                </div>
              </div>
            </div>
          )}

          {/* STEP 2: INTRODUCTION */}
          {step === 2 && activeJournal && (
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-8 items-start">
              <div className="xl:col-span-7 bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#172554]/10 shadow-md space-y-6">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h3 className="text-[26px] font-extrabold text-[#172554]">
                      Step 2 — Introduction
                    </h3>
                    <p className="text-[15px] font-medium text-[#172554]/70 mt-1">
                      Set the tone for Page 2 of your travel photo book.
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={working}
                    onClick={handleSuggestIntroduction}
                    className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl border-2 border-[#8B5CF6] text-[#8B5CF6] text-[14px] font-bold hover:bg-[#8B5CF6] hover:text-white disabled:opacity-50 transition-colors cursor-pointer"
                  >
                    <Sparkles className="h-4 w-4" />
                    AI Suggest Introduction
                  </button>
                </div>

                <textarea
                  rows={8}
                  value={introduction}
                  onChange={(e) => setIntroduction(e.target.value)}
                  placeholder="Write a personal opening note for your journey, or use AI Suggest Introduction..."
                  className="w-full border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-2xl p-4 text-[16px] font-medium text-[#172554] leading-relaxed"
                />

                <div className="flex items-center justify-between pt-4 border-t border-[#172554]/10">
                  <button
                    type="button"
                    onClick={() => setStep(1)}
                    className="inline-flex items-center gap-2 px-5 py-3 rounded-2xl border-2 border-[#172554]/20 text-[#172554] text-[15px] font-bold hover:bg-[#FFF8EE] cursor-pointer"
                  >
                    <ArrowLeft className="h-4 w-4" />
                    Back
                  </button>
                  <button
                    type="button"
                    disabled={working}
                    onClick={() => persistJournalUpdates(3)}
                    className="inline-flex items-center gap-2 px-6 py-3 rounded-2xl bg-[#0D9488] text-white text-[15px] font-extrabold hover:bg-[#0F766E] disabled:opacity-50 shadow-md cursor-pointer"
                  >
                    Save &amp; Continue
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </div>
              </div>

              {/* Introduction Page Preview */}
              <div className="xl:col-span-5 bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#172554]/10 shadow-md space-y-4">
                <p className="text-[13px] font-extrabold uppercase tracking-wider text-[#0D9488]">
                  Introduction Page Preview (Page 2)
                </p>
                <div className={`rounded-3xl p-8 min-h-[380px] border-2 border-[#172554]/15 ${activeTheme.bg} space-y-4`}>
                  <h4 className={`text-2xl font-extrabold ${activeTheme.titleClass}`}>
                    Introduction
                  </h4>
                  <div className="h-0.5 w-20 bg-[#FF8A3D] rounded-full" />
                  <p className="text-[16px] font-medium text-[#172554]/85 whitespace-pre-line leading-relaxed">
                    {introduction.trim() ||
                      "Your introduction will appear here on Page 2 of the travel photo book."}
                  </p>
                </div>
              </div>
            </div>
          )}

          {/* STEP 3: DAILY CHAPTERS */}
          {step === 3 && activeJournal && (
            <div className="bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#172554]/10 shadow-md space-y-6">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <h3 className="text-[26px] font-extrabold text-[#172554]">
                    Step 3 — Daily Chapters ({chapters.length})
                  </h3>
                  <p className="text-[15px] font-medium text-[#172554]/70 mt-1">
                    Chapters are ordered chronologically from your trip start date. Edit titles, daily summaries, and photo captions.
                  </p>
                </div>
                <button
                  type="button"
                  disabled={working}
                  onClick={() => persistJournalUpdates(null)}
                  className="px-5 py-2.5 rounded-xl border-2 border-[#0D9488] text-[#0D9488] text-[14px] font-bold hover:bg-[#0D9488] hover:text-white disabled:opacity-50 transition-colors cursor-pointer"
                >
                  {working ? "Saving..." : "Save Chapters"}
                </button>
              </div>

              {chapters.length === 0 ? (
                <div className="p-8 rounded-2xl bg-[#FFF8EE] border-2 border-[#FBBF24]/40 text-center space-y-2">
                  <p className="text-[17px] font-bold text-[#172554]">
                    No trip memories recorded for these dates yet.
                  </p>
                  <p className="text-[15px] font-medium text-[#172554]/70">
                    Upload photos in Upload Memories or organize collections in Albums to populate daily chapters automatically.
                  </p>
                </div>
              ) : (
                <div className="space-y-4">
                  {chapters.map((ch, idx) => {
                    const isExpanded = !!expandedChapterIds[ch.chapter_id];
                    const chapterPhotoIds = new Set((ch.photos || []).map((p) => p.memory_id));
                    const availableToAdd = photos.filter((p) => !chapterPhotoIds.has(p.id));
                    const hasContent = Boolean(ch.story_text?.trim()) || (ch.photos?.length || 0) > 0;

                    return (
                      <div
                        key={ch.chapter_id}
                        className="rounded-3xl border-2 border-[#172554]/12 bg-[#FFF8EE]/55 overflow-hidden"
                      >
                        <div className="px-5 py-4 flex flex-wrap items-center justify-between gap-3 bg-white border-b border-[#172554]/10">
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedChapterIds((prev) => ({
                                ...prev,
                                [ch.chapter_id]: !prev[ch.chapter_id],
                              }))
                            }
                            className="flex items-center gap-3 text-left flex-1 min-w-0 cursor-pointer"
                          >
                            {isExpanded ? (
                              <ChevronUp className="h-5 w-5 text-[#0D9488] shrink-0" />
                            ) : (
                              <ChevronDown className="h-5 w-5 text-[#172554]/60 shrink-0" />
                            )}
                            <div className="min-w-0">
                              <p className="text-[18px] font-extrabold text-[#172554] truncate">
                                {ch.title}
                              </p>
                              <p className="text-[13px] font-semibold text-[#172554]/65">
                                Day {ch.day_number} • {ch.travel_date || "Date unavailable"} •{" "}
                                {ch.photos?.length || 0} photos
                              </p>
                            </div>
                          </button>

                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              disabled={idx === 0 || working}
                              onClick={() => handleMoveChapter(idx, -1)}
                              aria-label={`Move ${ch.title} up`}
                              className="px-3 py-1.5 rounded-xl border-2 border-[#172554]/15 bg-white font-bold text-[#172554] disabled:opacity-40 cursor-pointer"
                            >
                              ↑
                            </button>
                            <button
                              type="button"
                              disabled={idx === chapters.length - 1 || working}
                              onClick={() => handleMoveChapter(idx, 1)}
                              aria-label={`Move ${ch.title} down`}
                              className="px-3 py-1.5 rounded-xl border-2 border-[#172554]/15 bg-white font-bold text-[#172554] disabled:opacity-40 cursor-pointer"
                            >
                              ↓
                            </button>
                          </div>
                        </div>

                        {isExpanded && (
                          <div className="p-5 sm:p-6 space-y-5">
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                              <label className="block">
                                <span className="text-[13px] font-bold text-[#172554]/80 block mb-1">
                                  Chapter Title
                                </span>
                                <input
                                  type="text"
                                  value={ch.title}
                                  onChange={(e) =>
                                    updateLocalChapter(ch.chapter_id, { title: e.target.value })
                                  }
                                  className="w-full border-2 border-[#172554]/15 bg-white rounded-xl px-4 py-2.5 text-[16px] font-bold text-[#172554]"
                                />
                              </label>
                              {ch.location_names?.length > 0 && (
                                <div className="flex items-end pb-1">
                                  <p className="inline-flex items-center gap-1.5 text-[14px] font-bold text-[#0D9488] bg-white px-4 py-2.5 rounded-xl border border-[#0D9488]/25">
                                    <MapPin className="h-4 w-4" />
                                    {ch.location_names.join(" • ")}
                                  </p>
                                </div>
                              )}
                            </div>

                            <label className="block">
                              <span className="text-[13px] font-bold text-[#172554]/80 block mb-1">
                                Daily Summary
                              </span>
                              <textarea
                                rows={3}
                                value={ch.story_text || ""}
                                onChange={(e) =>
                                  updateLocalChapter(ch.chapter_id, { story_text: e.target.value })
                                }
                                placeholder="Write what happened on this day..."
                                className="w-full border-2 border-[#172554]/15 bg-white rounded-xl px-4 py-2.5 text-[15px] font-medium text-[#172554]"
                              />
                            </label>

                            {!hasContent && (
                              <p className="text-[14px] font-medium text-[#B45309] bg-[#FEF3C7] px-4 py-2.5 rounded-xl">
                                Not enough memory details recorded for this day yet. Add a summary or photos below.
                              </p>
                            )}

                            {ch.photos?.length > 0 && (
                              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                                {ch.photos.map((p, pIdx) => (
                                  <div
                                    key={p.memory_id}
                                    className="p-3.5 rounded-2xl bg-white border-2 border-[#172554]/10 space-y-2.5"
                                  >
                                    <AuthenticatedThumbnail
                                      token={token}
                                      thumbnailUrl={p.thumbnail_url}
                                      alt={p.caption || photosById[p.memory_id]?.original_filename || p.memory_id}
                                      className="w-full h-48 object-cover rounded-xl"
                                    />
                                    <input
                                      type="text"
                                      value={p.caption || ""}
                                      placeholder="Photo caption..."
                                      onChange={(e) => {
                                        const nextPhotos = ch.photos.map((item, i) =>
                                          i === pIdx ? { ...item, caption: e.target.value } : item
                                        );
                                        updateLocalChapter(ch.chapter_id, { photos: nextPhotos });
                                      }}
                                      className="w-full border-2 border-[#172554]/15 rounded-xl px-3 py-2 text-[14px] font-medium text-[#172554]"
                                    />
                                    <div className="flex justify-end">
                                      <button
                                        type="button"
                                        onClick={() => handleRemovePhoto(p.memory_id)}
                                        className="text-[13px] font-bold text-[#BE123C] hover:underline cursor-pointer"
                                      >
                                        Remove Photo
                                      </button>
                                    </div>
                                  </div>
                                ))}
                              </div>
                            )}

                            {availableToAdd.length > 0 && (
                              <div className="flex flex-wrap items-center gap-3 pt-2">
                                <select
                                  aria-label={`Add photo to ${ch.title}`}
                                  value={chapterAddPhotoIds[ch.chapter_id] || ""}
                                  onChange={(e) =>
                                    setChapterAddPhotoIds((prev) => ({
                                      ...prev,
                                      [ch.chapter_id]: e.target.value,
                                    }))
                                  }
                                  className="border-2 border-[#172554]/15 bg-white rounded-xl px-3.5 py-2 text-[14px] font-medium text-[#172554]"
                                >
                                  <option value="">Add photo to this chapter...</option>
                                  {availableToAdd.map((p) => (
                                    <option key={p.id} value={p.id}>
                                      {p.caption || p.original_filename || p.id.slice(-6)}
                                      {p.id === coverPhotoId ? " (Cover Photo)" : ""}
                                    </option>
                                  ))}
                                </select>
                                <button
                                  type="button"
                                  disabled={!chapterAddPhotoIds[ch.chapter_id] || working}
                                  onClick={() => handleAddPhotoToChapter(ch.chapter_id)}
                                  className="px-4 py-2 rounded-xl border-2 border-[#0D9488] text-[#0D9488] text-[14px] font-bold hover:bg-[#0D9488] hover:text-white disabled:opacity-50 cursor-pointer"
                                >
                                  Add Photo
                                </button>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              <div className="flex items-center justify-between pt-4 border-t border-[#172554]/10">
                <button
                  type="button"
                  onClick={() => setStep(2)}
                  className="inline-flex items-center gap-2 px-5 py-3 rounded-2xl border-2 border-[#172554]/20 text-[#172554] text-[15px] font-bold hover:bg-[#FFF8EE] cursor-pointer"
                >
                  <ArrowLeft className="h-4 w-4" />
                  Back
                </button>
                <button
                  type="button"
                  disabled={working}
                  onClick={handleOpenPreviewStep}
                  className="inline-flex items-center gap-2 px-6 py-3 rounded-2xl bg-[#0D9488] text-white text-[15px] font-extrabold hover:bg-[#0F766E] disabled:opacity-50 shadow-md cursor-pointer"
                >
                  <Eye className="h-4 w-4" />
                  Preview Journal
                </button>
              </div>
            </div>
          )}

          {/* STEP 4: PREVIEW AND EXPORT */}
          {step === 4 && activeJournal && (
            <div className="space-y-6">
              <div className="bg-white p-5 sm:p-6 rounded-3xl border-2 border-[#172554]/10 shadow-sm flex flex-wrap items-center justify-between gap-4">
                <div className="flex items-center gap-3">
                  <button
                    type="button"
                    disabled={previewPageIndex === 0}
                    onClick={() => setPreviewPageIndex((p) => Math.max(0, p - 1))}
                    className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl border-2 border-[#172554]/15 text-[#172554] text-[14px] font-bold hover:bg-[#FFF8EE] disabled:opacity-40 cursor-pointer"
                  >
                    <ChevronLeft className="h-4 w-4" />
                    Previous Page
                  </button>
                  <span className="text-[15px] font-extrabold text-[#172554] px-2">
                    Page {previewPageIndex + 1} of {bookPages.length}
                  </span>
                  <button
                    type="button"
                    disabled={previewPageIndex >= bookPages.length - 1}
                    onClick={() => setPreviewPageIndex((p) => Math.min(bookPages.length - 1, p + 1))}
                    className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl border-2 border-[#172554]/15 text-[#172554] text-[14px] font-bold hover:bg-[#FFF8EE] disabled:opacity-40 cursor-pointer"
                  >
                    Next Page
                    <ChevronRight className="h-4 w-4" />
                  </button>
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <button
                    type="button"
                    onClick={() => setStep(3)}
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl border-2 border-[#172554]/20 text-[#172554] text-[14px] font-bold hover:bg-[#FFF8EE] cursor-pointer"
                  >
                    <ArrowLeft className="h-4 w-4" />
                    Back to Chapters
                  </button>
                  <button
                    type="button"
                    disabled={working}
                    onClick={handleExportPdf}
                    className="inline-flex items-center gap-2 px-6 py-3 rounded-2xl bg-[#0D9488] text-white text-[15px] font-extrabold hover:bg-[#0F766E] disabled:opacity-50 shadow-md cursor-pointer"
                  >
                    <Download className="h-4 w-4" />
                    {working ? "Preparing PDF..." : "Download PDF"}
                  </button>
                </div>
              </div>

              {/* Realistic Page-by-Page Photo Book Preview */}
              {currentPage?.type === "cover" && (
                <div
                  className={`mx-auto max-w-4xl rounded-3xl p-8 sm:p-14 shadow-2xl min-h-[560px] flex flex-col justify-between ${activeTheme.bg} ${
                    coverLayout === "framed"
                      ? `border-4 ${activeTheme.border}`
                      : "border-2 border-[#172554]/15"
                  } ${coverLayout === "editorial" ? "text-left" : "text-center"}`}
                >
                  <div className="space-y-3">
                    <span className={`inline-block text-[12px] font-extrabold uppercase tracking-widest ${activeTheme.accent}`}>
                      {activeTheme.label} Edition • Page 1
                    </span>
                    <h3 className={`text-4xl sm:text-5xl font-extrabold leading-tight ${activeTheme.titleClass}`}>
                      {coverTitle || activeJournal.cover_title}
                    </h3>
                    {coverSubtitle && (
                      <p className={`text-[20px] italic font-medium ${activeTheme.accent}`}>
                        {coverSubtitle}
                      </p>
                    )}
                    <p className="text-[16px] font-bold text-[#0D9488]">
                      {activeJournal.destination} • {activeJournal.start_date} to {activeJournal.end_date}
                    </p>
                  </div>

                  {coverPhotoId && (
                    <div className="my-6 max-w-2xl mx-auto w-full">
                      <AuthenticatedThumbnail
                        token={token}
                        thumbnailUrl={`/api/trips/${selectedTrip.id}/memories/${coverPhotoId}/media`}
                        alt={coverTitle || activeJournal.cover_title}
                        className="w-full h-96 object-cover rounded-3xl shadow-xl"
                      />
                    </div>
                  )}

                  <p className="text-[12px] font-bold uppercase tracking-widest text-[#172554]/50">
                    TripTales AI Digital Travel Journal
                  </p>
                </div>
              )}

              {currentPage?.type === "intro" && (
                <div className={`mx-auto max-w-4xl rounded-3xl p-8 sm:p-14 shadow-2xl min-h-[500px] border-2 border-[#172554]/15 ${activeTheme.bg} space-y-6`}>
                  <div className="flex items-center justify-between border-b border-[#172554]/15 pb-4">
                    <h3 className={`text-3xl font-extrabold ${activeTheme.titleClass}`}>
                      Introduction
                    </h3>
                    <span className="text-[13px] font-bold text-[#172554]/55">Page 2</span>
                  </div>
                  <p className="text-[18px] font-medium text-[#172554]/85 whitespace-pre-line leading-relaxed">
                    {introduction.trim() || "No introduction added for this journal."}
                  </p>
                  {activeJournal.narrative_text && (
                    <div className="pt-4 border-t border-[#172554]/10 space-y-2">
                      <h4 className={`text-xl font-extrabold ${activeTheme.titleClass}`}>
                        Trip Story
                      </h4>
                      <p className="text-[16px] font-medium text-[#172554]/80 whitespace-pre-line leading-relaxed">
                        {activeJournal.narrative_text}
                      </p>
                    </div>
                  )}
                </div>
              )}

              {currentPage?.type === "chapter" && (
                <div className={`mx-auto max-w-4xl rounded-3xl p-8 sm:p-14 shadow-2xl min-h-[540px] border-2 border-[#172554]/15 ${activeTheme.bg} space-y-6`}>
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#172554]/15 pb-4">
                    <div>
                      <h3 className={`text-3xl font-extrabold ${activeTheme.titleClass}`}>
                        {currentPage.chapter.title}
                      </h3>
                      {currentPage.chapter.location_names?.length > 0 && (
                        <p className="text-[14px] font-bold text-[#0D9488] mt-1">
                          {currentPage.chapter.location_names.join(" • ")}
                        </p>
                      )}
                    </div>
                    <span className="text-[13px] font-bold text-[#172554]/55">
                      Page {previewPageIndex + 1}
                    </span>
                  </div>

                  {currentPage.chapter.story_text ? (
                    <p className="text-[17px] font-medium text-[#172554]/85 whitespace-pre-line leading-relaxed">
                      {currentPage.chapter.story_text}
                    </p>
                  ) : (
                    <p className="text-[15px] italic text-[#172554]/60">
                      No daily summary recorded for this chapter.
                    </p>
                  )}

                  {currentPage.chapter.photos?.length > 0 && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 pt-2">
                      {currentPage.chapter.photos.map((p) => (
                        <div key={p.memory_id} className="space-y-2">
                          <AuthenticatedThumbnail
                            token={token}
                            thumbnailUrl={p.thumbnail_url}
                            alt={p.caption || p.memory_id}
                            className="w-full h-64 object-cover rounded-2xl border-2 border-[#172554]/10 shadow-md"
                          />
                          {p.caption && (
                            <p className="text-[14px] font-medium text-[#172554]/75 italic text-center">
                              {p.caption}
                            </p>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
