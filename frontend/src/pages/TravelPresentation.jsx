import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Download,
  Film,
  Maximize2,
  Music,
  Pause,
  Play,
  Presentation,
  RotateCcw,
  SkipBack,
  SkipForward,
  Volume2,
  VolumeX,
} from "lucide-react";
import {
  downloadPresentationPdf,
  fetchAuthenticatedMediaBlobUrl,
  fetchMemories,
  fetchPresentation,
  updatePresentation,
} from "../api/client.js";
import AuthenticatedThumbnail from "../components/AuthenticatedThumbnail.jsx";
import EmptyState from "../components/EmptyState.jsx";
import ErrorMessage from "../components/ErrorMessage.jsx";
import LoadingState from "../components/LoadingState.jsx";
import {
  ASPECT_RATIOS,
  buildVideoScenes,
  exportPresentationVideo,
  formatTime,
  TRANSITION_STYLES,
} from "../utils/videoRenderer.js";

const PRESENTATION_THEMES = [
  { value: "classic", label: "Classic Heritage", bg: "bg-gradient-to-br from-[#0F172A] via-[#1E1B4B] to-[#172554] text-stone-100", accent: "text-[#FBBF24]" },
  { value: "minimal", label: "Minimal Slate", bg: "bg-gradient-to-br from-[#134E4A] to-[#0F172A] text-white", accent: "text-teal-300" },
  { value: "adventure", label: "Adventure Trail", bg: "bg-gradient-to-br from-[#064E3B] to-[#172554] text-emerald-50", accent: "text-amber-300" },
  { value: "elegant", label: "Elegant Keepsake", bg: "bg-gradient-to-br from-[#312E81] to-[#4C1D95] text-indigo-50", accent: "text-rose-300" },
];

const POSTER_STYLES = [
  { value: "classic_frame", label: "Classic Frame" },
  { value: "editorial_split", label: "Editorial Split" },
  { value: "minimal_polaroid", label: "Minimalist Polaroid" },
];

const TRANSITION_CLASS = {
  ken_burns: "scale-105 transition-transform duration-[4000ms] ease-linear",
  zoom_in: "scale-110 transition-transform duration-[4000ms] ease-out",
  zoom_out: "scale-100 transition-transform duration-[4000ms] ease-out",
  crossfade: "transition-opacity duration-700 ease-in-out",
  fade: "transition-opacity duration-700 ease-in-out",
};

export default function TravelPresentation({ token, selectedTrip, onNavigate }) {
  const [presentation, setPresentation] = useState(null);
  const [photos, setPhotos] = useState([]);
  const [slideIndex, setSlideIndex] = useState(0);
  const [activePhotoIdx, setActivePhotoIdx] = useState(0);
  const [theme, setTheme] = useState("classic");
  const [closingQuote, setClosingQuote] = useState("");
  const [poster, setPoster] = useState({
    title: "",
    subtitle: "",
    travel_dates: "",
    style: "classic_frame",
    photo_memory_id: "",
  });

  // Video customization & playback state
  const [videoTitle, setVideoTitle] = useState("");
  const [transition, setTransition] = useState("ken_burns");
  const [slideDuration, setSlideDuration] = useState(4);
  const [aspectRatio, setAspectRatio] = useState("16:9");
  const [isPlaying, setIsPlaying] = useState(false);
  const [hasEnded, setHasEnded] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [audioFile, setAudioFile] = useState(null);
  const [audioUrl, setAudioUrl] = useState("");
  const [muted, setMuted] = useState(false);
  const [volume, setVolume] = useState(0.7);

  // Video export state
  const [exportingVideo, setExportingVideo] = useState(false);
  const [exportProgress, setExportProgress] = useState(0);
  const [exportStatusText, setExportStatusText] = useState("");
  const [exportedVideo, setExportedVideo] = useState(null); // { url, filename, label }

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const playerRef = useRef(null);
  const audioRef = useRef(null);

  const loadPresentation = useCallback(async () => {
    if (!token || !selectedTrip) return;
    setLoading(true);
    setError("");
    try {
      const [pres, photoList] = await Promise.all([
        fetchPresentation(token, selectedTrip.id),
        fetchMemories(token, selectedTrip.id, "photo"),
      ]);
      setPresentation(pres);
      setPhotos(photoList);
      setSlideIndex(0);
      setElapsedSec(0);
      setIsPlaying(false);
      setHasEnded(false);
      setTheme(pres.theme || "classic");
      setClosingQuote(pres.closing_quote || "");
      setVideoTitle(pres.trip_title || selectedTrip.title || "Travel Memories");
      setPoster({
        title: pres.poster?.title || pres.trip_title,
        subtitle: pres.poster?.subtitle || pres.destination,
        travel_dates: pres.poster?.travel_dates || `${pres.start_date} to ${pres.end_date}`,
        style: pres.poster?.style || "classic_frame",
        photo_memory_id: pres.poster?.photo_memory_id || (photoList[0]?.id || ""),
      });
    } catch (err) {
      setError(err.message || "Failed to load travel presentation.");
    } finally {
      setLoading(false);
    }
  }, [token, selectedTrip]);

  useEffect(() => {
    setNotice("");
    loadPresentation();
  }, [loadPresentation]);

  // Clean up object URLs on unmount/replacement
  useEffect(() => {
    return () => {
      if (audioUrl) URL.revokeObjectURL(audioUrl);
    };
  }, [audioUrl]);

  useEffect(() => {
    return () => {
      if (exportedVideo?.url) URL.revokeObjectURL(exportedVideo.url);
    };
  }, [exportedVideo]);

  const slides = presentation?.slides || [];
  const totalDurationSec = Math.max(0, slides.length * slideDuration);

  // Sync audio element with playback state
  useEffect(() => {
    const audioEl = audioRef.current;
    if (!audioEl) return;
    audioEl.volume = muted ? 0 : volume;
    audioEl.muted = muted;
    if (isPlaying && audioUrl) {
      audioEl.play().catch(() => {});
    } else {
      audioEl.pause();
    }
  }, [isPlaying, audioUrl, muted, volume]);

  // Auto-advance timer for live slideshow playback
  useEffect(() => {
    if (!isPlaying || slides.length === 0) return undefined;
    const stepMs = 100;
    const timer = setInterval(() => {
      setElapsedSec((prev) => {
        const next = prev + stepMs / 1000;
        if (next >= totalDurationSec) {
          setIsPlaying(false);
          setHasEnded(true);
          setSlideIndex(slides.length - 1);
          return totalDurationSec;
        }
        const computedIndex = Math.min(slides.length - 1, Math.floor(next / slideDuration));
        setSlideIndex(computedIndex);
        return next;
      });
    }, stepMs);
    return () => clearInterval(timer);
  }, [isPlaying, slides.length, slideDuration, totalDurationSec]);

  const scenes = useMemo(
    () => buildVideoScenes(presentation, { videoTitle, closingQuote }),
    [presentation, videoTitle, closingQuote]
  );

  function jumpToSlide(idx) {
    if (slides.length === 0) return;
    const clamped = Math.max(0, Math.min(slides.length - 1, idx));
    setSlideIndex(clamped);
    setActivePhotoIdx(0);
    setElapsedSec(clamped * slideDuration);
    setHasEnded(false);
  }

  function handleTogglePlay() {
    if (slides.length === 0) return;
    if (hasEnded) {
      setSlideIndex(0);
      setElapsedSec(0);
      setHasEnded(false);
      if (audioRef.current) audioRef.current.currentTime = 0;
      setIsPlaying(true);
      return;
    }
    setIsPlaying((prev) => !prev);
  }

  function handleReplay() {
    setSlideIndex(0);
    setElapsedSec(0);
    setHasEnded(false);
    if (audioRef.current) audioRef.current.currentTime = 0;
    setIsPlaying(true);
  }

  function handleScrub(e) {
    const val = Number(e.target.value);
    if (!Number.isFinite(val) || slides.length === 0) return;
    setElapsedSec(val);
    const idx = Math.min(slides.length - 1, Math.floor(val / slideDuration));
    setSlideIndex(idx);
    setHasEnded(val >= totalDurationSec);
  }

  function handleFullscreen() {
    const node = playerRef.current;
    if (!node) return;
    if (document.fullscreenElement) {
      document.exitFullscreen?.().catch(() => {});
    } else {
      node.requestFullscreen?.().catch(() => {});
    }
  }

  function handleAudioUpload(e) {
    const file = e.target.files?.[0] || null;
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    if (!file) {
      setAudioFile(null);
      setAudioUrl("");
      return;
    }
    setAudioFile(file);
    setAudioUrl(URL.createObjectURL(file));
    setNotice(`Background music attached: ${file.name}`);
  }

  async function handleExportVideo() {
    if (!selectedTrip || !presentation || scenes.length === 0) return;
    setExportingVideo(true);
    setExportProgress(0);
    setExportStatusText("Starting video export...");
    setError("");
    setNotice("");
    if (exportedVideo?.url) {
      URL.revokeObjectURL(exportedVideo.url);
      setExportedVideo(null);
    }
    try {
      const result = await exportPresentationVideo({
        scenes,
        fetchImageBlobUrl: (url) => fetchAuthenticatedMediaBlobUrl(token, url),
        theme,
        transition,
        slideDurationSec: slideDuration,
        aspectRatio,
        audioFile,
        audioVolume: volume,
        muted,
        onProgress: (pct, text) => {
          setExportProgress(pct);
          setExportStatusText(text);
        },
      });
      const url = URL.createObjectURL(result.blob);
      const safeTitle = (videoTitle || presentation.trip_title || "travel_video")
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "_")
        .replace(/^_|_$/g, "");
      const filename = `${safeTitle || "travel_video"}.${result.extension}`;
      setExportedVideo({ url, filename, label: result.label, extension: result.extension });
      setNotice(`Travel video exported as ${result.label}. Click Download to save it.`);
    } catch (err) {
      setError(err.message || "Failed to export travel video.");
    } finally {
      setExportingVideo(false);
    }
  }

  async function handleSaveSettings(e) {
    e.preventDefault();
    if (!selectedTrip) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const updated = await updatePresentation(token, selectedTrip.id, {
        theme,
        closing_quote: closingQuote.trim() || null,
        poster: {
          title: poster.title,
          subtitle: poster.subtitle,
          travel_dates: poster.travel_dates,
          style: poster.style,
          photo_memory_id: poster.photo_memory_id || null,
        },
      });
      setPresentation(updated);
      setNotice("Presentation and poster settings saved.");
    } catch (err) {
      setError(err.message || "Failed to save presentation settings.");
    } finally {
      setSaving(false);
    }
  }

  async function handleExportPdf() {
    if (!selectedTrip || !presentation) return;
    setExporting(true);
    setError("");
    try {
      await downloadPresentationPdf(
        token,
        selectedTrip.id,
        `${presentation.trip_title || "presentation"}.pdf`
      );
      setNotice("Presentation PDF downloaded.");
    } catch (err) {
      setError(err.message || "Failed to export presentation PDF.");
    } finally {
      setExporting(false);
    }
  }

  async function handleDownloadPosterPng() {
    if (!selectedTrip) return;
    setError("");
    try {
      const canvas = document.createElement("canvas");
      canvas.width = 900;
      canvas.height = 1200;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      const bgColor =
        poster.style === "editorial_split"
          ? "#0f172a"
          : poster.style === "minimal_polaroid"
            ? "#fafaf9"
            : "#1c1917";
      const fgColor = poster.style === "minimal_polaroid" ? "#1c1917" : "#fafaf9";
      const accentColor = "#d97706";

      ctx.fillStyle = bgColor;
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      if (poster.photo_memory_id) {
        const blobUrl = await fetchAuthenticatedMediaBlobUrl(
          token,
          `/api/trips/${selectedTrip.id}/memories/${poster.photo_memory_id}/media`
        );
        if (blobUrl) {
          await new Promise((resolve) => {
            const img = new Image();
            img.onload = () => {
              ctx.drawImage(img, 75, 110, 750, 750);
              URL.revokeObjectURL(blobUrl);
              resolve();
            };
            img.onerror = () => {
              URL.revokeObjectURL(blobUrl);
              resolve();
            };
            img.src = blobUrl;
          });
        }
      }

      ctx.fillStyle = accentColor;
      ctx.font = "bold 24px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText((poster.subtitle || "").toUpperCase(), 450, 945);

      ctx.fillStyle = fgColor;
      ctx.font = "bold 46px serif";
      ctx.fillText((poster.title || "Travel Memories").slice(0, 34), 450, 1015);

      ctx.fillStyle = accentColor;
      ctx.font = "22px sans-serif";
      ctx.fillText(poster.travel_dates || "", 450, 1075);

      const pngUrl = canvas.toDataURL("image/png");
      const link = document.createElement("a");
      link.href = pngUrl;
      link.download = `${(poster.title || "travel_poster").toLowerCase().replace(/\s+/g, "_")}.png`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setNotice("Travel poster PNG downloaded.");
    } catch {
      setError("Failed to export poster image.");
    }
  }

  if (!selectedTrip) {
    return (
      <EmptyState
        title="No trip selected"
        description="Select a trip to preview and export your Travel Memory Presentation, Video, and Poster."
        actionLabel="Go to My Trips"
        onAction={() => onNavigate("trips")}
      />
    );
  }

  const currentSlide = slides[slideIndex] || null;
  const activeThemeObj =
    PRESENTATION_THEMES.find((t) => t.value === theme) || PRESENTATION_THEMES[0];
  const posterPhotoUrl = poster.photo_memory_id
    ? `/api/trips/${selectedTrip.id}/memories/${poster.photo_memory_id}/media`
    : null;
  const stageAspectClass =
    aspectRatio === "9:16"
      ? "max-w-[300px] sm:max-w-[320px] mx-auto aspect-[9/16] max-h-[520px]"
      : aspectRatio === "1:1"
        ? "max-w-[500px] mx-auto aspect-square max-h-[520px]"
        : "w-full max-w-[924px] mx-auto aspect-video max-h-[520px]";

  const slideMedia = Array.isArray(currentSlide?.media) ? currentSlide.media : [];
  const featuredMedia =
    slideMedia.length > 0 ? slideMedia[Math.min(activePhotoIdx, slideMedia.length - 1)] : null;

  return (
    <div className="space-y-8 w-full">
      {audioUrl && <audio ref={audioRef} src={audioUrl} loop />}

      <div className="relative overflow-hidden rounded-3xl bg-gradient-to-r from-[#172554] via-[#3B82F6] to-[#8B5CF6] p-7 sm:p-9 text-white shadow-xl">
        <div className="flex flex-wrap items-center justify-between gap-5">
          <div className="flex items-center gap-4">
            <div className="p-3.5 rounded-2xl bg-white/20 backdrop-blur-xs text-white shadow-sm">
              <Presentation className="h-7 w-7" />
            </div>
            <div>
              <h2 className="text-4xl sm:text-[42px] font-extrabold tracking-tight leading-tight">
                Travel Presentation &amp; Poster
              </h2>
              <p className="text-[17px] font-medium text-white/90 mt-1.5">
                Cinematic video slideshow, MP4 export, PDF presentation, and travel poster studio
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <select
              aria-label="Presentation theme"
              value={theme}
              onChange={(e) => setTheme(e.target.value)}
              className="border-2 border-white/40 bg-white text-[#172554] rounded-2xl px-4 py-3 text-[15px] font-bold"
            >
              {PRESENTATION_THEMES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={exportingVideo || !presentation || slides.length === 0}
              onClick={handleExportVideo}
              className="inline-flex items-center gap-2 px-6 py-3 rounded-2xl bg-[#0D9488] hover:bg-[#0F766E] text-white text-[16px] font-bold disabled:opacity-50 shadow-lg transition-all"
            >
              <Film className="h-5 w-5" />
              {exportingVideo ? `Exporting (${exportProgress}%)` : "Export MP4"}
            </button>
            <button
              type="button"
              disabled={exporting || !presentation}
              onClick={handleExportPdf}
              className="inline-flex items-center gap-2 px-6 py-3 rounded-2xl bg-[#FF8A3D] hover:bg-[#F97316] text-white text-[16px] font-bold disabled:opacity-50 shadow-lg transition-all"
            >
              <Download className="h-5 w-5" />
              {exporting ? "Exporting..." : "Export Presentation PDF"}
            </button>
          </div>
        </div>
      </div>

      <ErrorMessage message={error} onDismiss={() => setError("")} />
      {notice && (
        <div className="bg-[#0D9488]/10 border-2 border-[#0D9488]/40 text-[#172554] rounded-2xl px-5 py-4 text-[16px] font-semibold">
          {notice}
        </div>
      )}

      {/* Video export progress / download banner */}
      {(exportingVideo || exportedVideo) && (
        <div className="bg-white p-5 rounded-3xl border-2 border-[#0D9488]/30 shadow-md space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-[16px] font-extrabold text-[#172554]">
                {exportingVideo ? exportStatusText : `Video Ready (${exportedVideo.label})`}
              </p>
              {exportedVideo && (
                <p className="text-[14px] font-medium text-[#172554]/70">
                  File: {exportedVideo.filename}
                </p>
              )}
            </div>
            {exportedVideo && (
              <a
                href={exportedVideo.url}
                download={exportedVideo.filename}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-[#0D9488] text-white text-[15px] font-bold hover:bg-[#0F766E] shadow-sm"
              >
                <Download className="h-4 w-4" />
                Download {exportedVideo.extension.toUpperCase()}
              </a>
            )}
          </div>
          {exportingVideo && (
            <div className="w-full h-3 rounded-full bg-[#172554]/10 overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-[#0D9488] via-[#3B82F6] to-[#8B5CF6] transition-all duration-150"
                style={{ width: `${exportProgress}%` }}
              />
            </div>
          )}
        </div>
      )}

      {loading ? (
        <LoadingState message="Assembling travel presentation..." />
      ) : !presentation || slides.length === 0 ? (
        <EmptyState
          title="No presentation slides available"
          description="Upload photos or videos to build your travel presentation."
          actionLabel="Upload Memories"
          onAction={() => onNavigate("upload")}
        />
      ) : (
        <>
          {/* Cinematic Video Preview Player */}
          <div className="bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#172554]/10 shadow-md space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-[15px] font-extrabold uppercase tracking-wider text-[#8B5CF6]">
                Slide {slideIndex + 1} of {slides.length}
              </span>
              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  disabled={slideIndex === 0}
                  onClick={() => jumpToSlide(slideIndex - 1)}
                  className="px-4 py-2.5 rounded-xl border-2 border-[#172554]/20 text-[#172554] text-[15px] font-bold hover:bg-[#FFF8EE] disabled:opacity-40"
                >
                  ← Previous Slide
                </button>
                <button
                  type="button"
                  disabled={slideIndex >= slides.length - 1}
                  onClick={() => jumpToSlide(slideIndex + 1)}
                  className="px-4 py-2.5 rounded-xl border-2 border-[#172554]/20 text-[#172554] text-[15px] font-bold hover:bg-[#FFF8EE] disabled:opacity-40"
                >
                  Next Slide →
                </button>
              </div>
            </div>

            {/* Stage — balanced medium 16:9 frame with full-focus photograph */}
            <div
              ref={playerRef}
              className={`rounded-3xl overflow-hidden shadow-2xl relative flex flex-col justify-between p-4 sm:p-6 ${stageAspectClass} ${activeThemeObj.bg}`}
            >
              {/* Soft blurred ambient backdrop for day slides with photos */}
              {currentSlide?.slide_type === "day" && featuredMedia?.thumbnail_url && (
                <div className="pointer-events-none absolute inset-0 overflow-hidden z-0">
                  <AuthenticatedThumbnail
                    token={token}
                    thumbnailUrl={featuredMedia.thumbnail_url}
                    alt=""
                    className="w-full h-full object-cover blur-2xl scale-110 opacity-45"
                    placeholderClassName="w-full h-full bg-transparent"
                  />
                  <div className="absolute inset-0 bg-[#0F172A]/45" />
                </div>
              )}

              {currentSlide && currentSlide.slide_type === "title" && (
                <div className="relative z-10 flex-1 flex flex-col items-center justify-center text-center space-y-3 px-4">
                  <p className={`text-xs sm:text-sm font-extrabold uppercase tracking-widest ${activeThemeObj.accent}`}>
                    Title Slide
                  </p>
                  <h3 className="text-3xl sm:text-4xl lg:text-[42px] font-extrabold leading-tight max-w-2xl">
                    {videoTitle || currentSlide.title}
                  </h3>
                  {currentSlide.subtitle && (
                    <p className="text-base sm:text-lg font-medium opacity-90">{currentSlide.subtitle}</p>
                  )}
                </div>
              )}

              {currentSlide && currentSlide.slide_type === "day" && (
                <div className="relative z-10 flex flex-col h-full min-h-0 gap-3">
                  {/* Compact top header: Day label, bold title, location */}
                  <div className="flex flex-wrap items-center justify-between gap-2 shrink-0">
                    <div className="flex flex-wrap items-center gap-2.5 min-w-0">
                      <span
                        className={`text-xs font-extrabold uppercase tracking-widest px-3 py-1 rounded-full bg-white/15 ${activeThemeObj.accent}`}
                      >
                        Day {currentSlide.day_number}
                      </span>
                      <h3 className="text-lg sm:text-xl font-extrabold truncate">
                        {currentSlide.title}
                      </h3>
                    </div>
                    {currentSlide.locations?.length > 0 && (
                      <p className={`text-xs sm:text-sm font-bold shrink-0 ${activeThemeObj.accent}`}>
                        {currentSlide.locations.join(" • ")}
                      </p>
                    )}
                  </div>

                  {/* Main central photograph (full original proportions, never cropped) */}
                  {featuredMedia ? (
                    <div className="relative flex-1 min-h-0 w-full flex items-center justify-center rounded-2xl overflow-hidden bg-black/25">
                      <div
                        className={`w-full h-full flex items-center justify-center ${
                          isPlaying ? TRANSITION_CLASS[transition] || "" : ""
                        }`}
                      >
                        <AuthenticatedThumbnail
                          token={token}
                          thumbnailUrl={featuredMedia.thumbnail_url}
                          alt={featuredMedia.caption || featuredMedia.filename || "Slide photo"}
                          className="max-w-full max-h-full w-auto h-auto object-contain rounded-xl shadow-2xl"
                          placeholderClassName="w-full h-full flex items-center justify-center text-sm text-white/70"
                        />
                      </div>

                      {slideMedia.length > 1 && (
                        <div className="absolute bottom-2.5 right-2.5 flex items-center gap-1.5 bg-black/50 backdrop-blur-xs px-2.5 py-1.5 rounded-full">
                          {slideMedia.map((m, mIdx) => (
                            <button
                              key={m.memory_id || mIdx}
                              type="button"
                              onClick={() => setActivePhotoIdx(mIdx)}
                              aria-label={`View photo ${mIdx + 1}`}
                              className={`h-2.5 rounded-full transition-all ${
                                mIdx === activePhotoIdx ? "w-6 bg-[#FBBF24]" : "w-2.5 bg-white/50 hover:bg-white"
                              }`}
                            />
                          ))}
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="flex-1 min-h-0 flex items-center justify-center text-center px-6">
                      <p className="text-base sm:text-lg font-medium opacity-90 max-w-2xl leading-relaxed">
                        {currentSlide.summary || "No photographs available for this day."}
                      </p>
                    </div>
                  )}

                  {/* Compact bottom caption / summary strip */}
                  {(featuredMedia?.caption || featuredMedia?.ai_description || currentSlide.summary) && (
                    <div className="shrink-0 rounded-xl bg-black/45 backdrop-blur-xs px-4 py-2 text-center space-y-0.5">
                      {(featuredMedia?.caption || featuredMedia?.ai_description) && (
                        <p className="text-sm sm:text-[15px] font-bold text-white line-clamp-1">
                          {featuredMedia?.caption || featuredMedia?.ai_description}
                        </p>
                      )}
                      {currentSlide.summary && (
                        <p className="text-xs sm:text-[13px] font-medium text-white/85 line-clamp-2 leading-snug">
                          {currentSlide.summary}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              )}

              {currentSlide && currentSlide.slide_type === "closing" && (
                <div className="relative z-10 flex-1 flex flex-col items-center justify-center text-center space-y-4 px-4 min-h-0">
                  <p className={`text-xs sm:text-sm font-extrabold uppercase tracking-widest ${activeThemeObj.accent}`}>
                    Closing Highlights
                  </p>
                  <h3 className="text-2xl sm:text-3xl font-extrabold leading-tight">
                    {currentSlide.title}
                  </h3>
                  {(closingQuote || currentSlide.quotation) && (
                    <blockquote className="text-lg sm:text-xl italic font-medium border-l-4 border-[#FBBF24] pl-4 max-w-2xl text-left">
                      &ldquo;{closingQuote || currentSlide.quotation}&rdquo;
                    </blockquote>
                  )}
                  {currentSlide.highlights?.length > 0 && (
                    <div className="grid grid-cols-3 gap-3 w-full max-w-2xl pt-1">
                      {currentSlide.highlights.slice(0, 3).map((hl) => (
                        <div key={hl.memory_id} className="bg-black/25 rounded-2xl p-2 space-y-1">
                          <AuthenticatedThumbnail
                            token={token}
                            thumbnailUrl={hl.thumbnail_url}
                            alt={hl.caption || hl.filename}
                            className="w-full h-28 object-contain rounded-xl bg-black/20"
                          />
                          <p className="text-xs font-medium truncate">{hl.caption || hl.filename}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Playback controls bar */}
            <div className="rounded-2xl bg-[#172554] text-white p-4 space-y-3">
              <div className="flex items-center gap-3">
                <span className="text-xs font-bold tabular-nums w-11 text-right">
                  {formatTime(elapsedSec)}
                </span>
                <input
                  type="range"
                  aria-label="Video progress"
                  min={0}
                  max={Math.max(1, totalDurationSec)}
                  step={0.1}
                  value={Math.min(elapsedSec, totalDurationSec)}
                  onChange={handleScrub}
                  className="flex-1 accent-[#FBBF24] cursor-pointer"
                />
                <span className="text-xs font-bold tabular-nums w-11">
                  {formatTime(totalDurationSec)}
                </span>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => jumpToSlide(slideIndex - 1)}
                    aria-label="Skip back"
                    className="p-2 rounded-xl bg-white/10 hover:bg-white/20"
                  >
                    <SkipBack className="h-5 w-5" />
                  </button>
                  <button
                    type="button"
                    onClick={handleTogglePlay}
                    aria-label={isPlaying ? "Pause video" : hasEnded ? "Replay video" : "Play video"}
                    className="inline-flex items-center gap-2 px-5 py-2 rounded-xl bg-gradient-to-r from-[#0D9488] to-[#3B82F6] font-bold text-sm hover:brightness-110"
                  >
                    {isPlaying ? (
                      <>
                        <Pause className="h-4 w-4" /> Pause
                      </>
                    ) : hasEnded ? (
                      <>
                        <RotateCcw className="h-4 w-4" /> Replay
                      </>
                    ) : (
                      <>
                        <Play className="h-4 w-4" /> Play
                      </>
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={() => jumpToSlide(slideIndex + 1)}
                    aria-label="Skip forward"
                    className="p-2 rounded-xl bg-white/10 hover:bg-white/20"
                  >
                    <SkipForward className="h-5 w-5" />
                  </button>
                </div>

                <div className="flex items-center gap-3">
                  <button
                    type="button"
                    onClick={() => setMuted((m) => !m)}
                    aria-label={muted ? "Unmute audio" : "Mute audio"}
                    className="p-2 rounded-xl bg-white/10 hover:bg-white/20"
                  >
                    {muted ? <VolumeX className="h-5 w-5" /> : <Volume2 className="h-5 w-5" />}
                  </button>
                  <input
                    type="range"
                    aria-label="Audio volume"
                    min={0}
                    max={1}
                    step={0.05}
                    value={muted ? 0 : volume}
                    onChange={(e) => {
                      setVolume(Number(e.target.value));
                      setMuted(false);
                    }}
                    className="w-24 accent-[#0D9488] cursor-pointer"
                  />
                  <button
                    type="button"
                    onClick={handleFullscreen}
                    aria-label="Toggle fullscreen"
                    className="p-2 rounded-xl bg-white/10 hover:bg-white/20"
                  >
                    <Maximize2 className="h-5 w-5" />
                  </button>
                </div>
              </div>
            </div>

            {/* Thumbnail Slide Timeline */}
            <div className="flex gap-3 overflow-x-auto pb-2">
              {slides.map((s, idx) => (
                <button
                  key={s.slide_id || idx}
                  type="button"
                  onClick={() => jumpToSlide(idx)}
                  className={`shrink-0 w-40 text-left rounded-2xl p-3 border-2 transition-all ${
                    idx === slideIndex
                      ? "border-[#0D9488] bg-[#0D9488]/10 shadow-sm"
                      : "border-[#172554]/10 bg-[#FFF8EE] hover:border-[#3B82F6]"
                  }`}
                >
                  <p className="text-[11px] font-extrabold uppercase text-[#8B5CF6]">
                    {s.slide_type === "title"
                      ? "Intro"
                      : s.slide_type === "closing"
                        ? "Closing"
                        : `Day ${s.day_number}`}
                  </p>
                  <p className="text-[13px] font-bold text-[#172554] truncate mt-0.5">{s.title}</p>
                  <p className="text-[11px] font-semibold text-[#172554]/60 mt-0.5">
                    {formatTime(idx * slideDuration)}
                  </p>
                </button>
              ))}
            </div>

            {/* Video Customization Toolbar */}
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-5 gap-4 pt-3 border-t-2 border-[#FFF8EE]">
              <label className="flex flex-col">
                <span className="text-[13px] font-bold text-[#172554]/80 mb-1">Video Title</span>
                <input
                  type="text"
                  aria-label="Video title"
                  value={videoTitle}
                  onChange={(e) => setVideoTitle(e.target.value)}
                  className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3.5 py-2 text-[15px] font-semibold text-[#172554]"
                />
              </label>
              <label className="flex flex-col">
                <span className="text-[13px] font-bold text-[#172554]/80 mb-1">Transition Style</span>
                <select
                  aria-label="Transition style"
                  value={transition}
                  onChange={(e) => setTransition(e.target.value)}
                  className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3 py-2 text-[15px] font-semibold text-[#172554]"
                >
                  {TRANSITION_STYLES.map((t) => (
                    <option key={t.value} value={t.value}>
                      {t.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col">
                <span className="text-[13px] font-bold text-[#172554]/80 mb-1">Aspect Ratio</span>
                <select
                  aria-label="Video aspect ratio"
                  value={aspectRatio}
                  onChange={(e) => setAspectRatio(e.target.value)}
                  className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3 py-2 text-[15px] font-semibold text-[#172554]"
                >
                  {ASPECT_RATIOS.map((r) => (
                    <option key={r.value} value={r.value}>
                      {r.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col">
                <span className="text-[13px] font-bold text-[#172554]/80 mb-1">
                  Slide Duration ({slideDuration}s)
                </span>
                <input
                  type="range"
                  aria-label="Slide duration"
                  min={2}
                  max={8}
                  step={1}
                  value={slideDuration}
                  onChange={(e) => setSlideDuration(Number(e.target.value))}
                  className="mt-3 accent-[#0D9488] cursor-pointer"
                />
              </label>
              <label className="flex flex-col">
                <span className="text-[13px] font-bold text-[#172554]/80 mb-1 inline-flex items-center gap-1.5">
                  <Music className="h-4 w-4 text-[#8B5CF6]" /> Background Music
                </span>
                <input
                  type="file"
                  accept="audio/*"
                  aria-label="Upload background music"
                  onChange={handleAudioUpload}
                  className="text-[13px] font-semibold text-[#172554] file:mr-2 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-[#8B5CF6] file:text-white file:font-bold hover:file:bg-[#7C3AED] cursor-pointer"
                />
              </label>
            </div>
          </div>

          {/* Travel Poster Studio (preserved below video workspace) */}
          <form
            onSubmit={handleSaveSettings}
            className="bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#172554]/10 shadow-md space-y-6"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-[26px] font-extrabold text-[#172554]">Travel Poster Studio</h3>
                <p className="text-[16px] font-medium text-[#172554]/70 mt-0.5">
                  Template-based poster using your uploaded trip photograph (no fabricated scenery)
                </p>
              </div>
              <div className="flex flex-wrap gap-3">
                <button
                  type="submit"
                  disabled={saving}
                  className="px-5 py-2.5 rounded-xl border-2 border-[#0D9488] text-[#0D9488] text-[15px] font-bold hover:bg-[#0D9488] hover:text-white disabled:opacity-50 transition-colors"
                >
                  {saving ? "Saving..." : "Save Settings"}
                </button>
                <button
                  type="button"
                  onClick={handleDownloadPosterPng}
                  className="px-5 py-2.5 rounded-xl bg-[#0D9488] text-white text-[15px] font-bold hover:bg-[#0F766E] shadow-sm"
                >
                  Download Poster PNG
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
              <div className="space-y-4">
                <label className="flex flex-col">
                  <span className="text-[14px] font-bold text-[#172554]/80 mb-1.5">Poster Title</span>
                  <input
                    type="text"
                    value={poster.title}
                    onChange={(e) => setPoster({ ...poster, title: e.target.value })}
                    className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-4 py-2.5 text-[16px] font-medium text-[#172554]"
                  />
                </label>
                <label className="flex flex-col">
                  <span className="text-[14px] font-bold text-[#172554]/80 mb-1.5">Poster Subtitle / Destination</span>
                  <input
                    type="text"
                    value={poster.subtitle}
                    onChange={(e) => setPoster({ ...poster, subtitle: e.target.value })}
                    className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-4 py-2.5 text-[16px] font-medium text-[#172554]"
                  />
                </label>
                <label className="flex flex-col">
                  <span className="text-[14px] font-bold text-[#172554]/80 mb-1.5">Travel Dates</span>
                  <input
                    type="text"
                    value={poster.travel_dates}
                    onChange={(e) => setPoster({ ...poster, travel_dates: e.target.value })}
                    className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-4 py-2.5 text-[16px] font-medium text-[#172554]"
                  />
                </label>
                <div className="grid grid-cols-2 gap-3.5">
                  <label className="flex flex-col">
                    <span className="text-[14px] font-bold text-[#172554]/80 mb-1.5">Poster Style</span>
                    <select
                      aria-label="Poster style"
                      value={poster.style}
                      onChange={(e) => setPoster({ ...poster, style: e.target.value })}
                      className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3.5 py-2.5 text-[16px] font-medium text-[#172554]"
                    >
                      {POSTER_STYLES.map((s) => (
                        <option key={s.value} value={s.value}>
                          {s.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="flex flex-col">
                    <span className="text-[14px] font-bold text-[#172554]/80 mb-1.5">Trip Photograph</span>
                    <select
                      aria-label="Poster photograph"
                      value={poster.photo_memory_id}
                      onChange={(e) => setPoster({ ...poster, photo_memory_id: e.target.value })}
                      className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3.5 py-2.5 text-[16px] font-medium text-[#172554]"
                    >
                      <option value="">No photo selected</option>
                      {photos.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.original_filename || p.id.slice(-6)}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <label className="flex flex-col">
                  <span className="text-[14px] font-bold text-[#172554]/80 mb-1.5">Closing Slide Quotation</span>
                  <input
                    type="text"
                    placeholder="Optional memorable quote for closing slide"
                    value={closingQuote}
                    onChange={(e) => setClosingQuote(e.target.value)}
                    className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-4 py-2.5 text-[16px] font-medium text-[#172554]"
                  />
                </label>
              </div>

              <div
                aria-label="Poster preview"
                className={`rounded-3xl p-7 text-center space-y-4 shadow-lg ${
                  poster.style === "editorial_split"
                    ? "bg-[#172554] text-white border-4 border-[#3B82F6]/40"
                    : poster.style === "minimal_polaroid"
                      ? "bg-[#FFF8EE] text-[#172554] border-4 border-white shadow-xl"
                      : "bg-[#172554] text-white border-4 border-[#FBBF24]"
                }`}
              >
                {posterPhotoUrl && (
                  <AuthenticatedThumbnail
                    token={token}
                    thumbnailUrl={posterPhotoUrl}
                    alt={poster.title || "Poster photo"}
                  />
                )}
                <p className="text-[13px] uppercase tracking-widest text-[#FBBF24] font-extrabold">
                  {poster.subtitle}
                </p>
                <h4 className="text-[28px] font-extrabold">{poster.title}</h4>
                <p className="text-[15px] font-semibold opacity-85">{poster.travel_dates}</p>
              </div>
            </div>
          </form>
        </>
      )}
    </div>
  );
}
