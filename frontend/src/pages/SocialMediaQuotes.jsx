import React, { useCallback, useEffect, useState } from "react";
import {
  Bookmark,
  Camera,
  Check,
  Compass,
  Copy,
  Edit3,
  Heart,
  Image as ImageIcon,
  Layers,
  MapPin,
  MessageCircle,
  RefreshCw,
  Share2,
  Sparkles,
  ThumbsUp,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import {
  deleteSavedSocialPost,
  fetchMemories,
  fetchSavedSocialPosts,
  generatePhotoSocialContent,
  saveSocialPost,
  updateSavedSocialPost,
  uploadPhotos,
} from "../api/client.js";
import AuthenticatedThumbnail from "../components/AuthenticatedThumbnail.jsx";
import EmptyState from "../components/EmptyState.jsx";
import ErrorMessage from "../components/ErrorMessage.jsx";
import LoadingState from "../components/LoadingState.jsx";

const THEMES = [
  { value: "cinematic", label: "Cinematic", desc: "Atmospheric & filmic" },
  { value: "minimal", label: "Minimal", desc: "Clean & understated" },
  { value: "adventure", label: "Adventure", desc: "Bold & exploration-driven" },
  { value: "emotional", label: "Emotional", desc: "Warm & nostalgic" },
  { value: "luxury", label: "Luxury", desc: "Editorial & refined" },
  { value: "fun_casual", label: "Fun & Casual", desc: "Playful & upbeat" },
];

const PLATFORMS = [
  { value: "instagram", label: "Instagram" },
  { value: "facebook", label: "Facebook" },
  { value: "general", label: "General / Any Platform" },
];

function getPhotoDate(photo) {
  if (!photo) return "";
  if (photo.trip_day_date) return String(photo.trip_day_date).slice(0, 10);
  if (photo.metadata?.capture_date) return String(photo.metadata.capture_date).slice(0, 10);
  if (photo.created_at) return String(photo.created_at).slice(0, 10);
  return "";
}

function getPhotoLocation(photo) {
  if (!photo) return "";
  if (photo.metadata?.location_name) return photo.metadata.location_name;
  const gps = photo.metadata?.gps;
  if (gps?.latitude != null && gps?.longitude != null) {
    return `${Number(gps.latitude).toFixed(4)}, ${Number(gps.longitude).toFixed(4)}`;
  }
  return "";
}

export default function SocialMediaQuotes({ token, selectedTrip, onNavigate }) {
  const [galleryPhotos, setGalleryPhotos] = useState([]);
  const [savedPosts, setSavedPosts] = useState([]);
  const [loading, setLoading] = useState(false);

  // Selected photo state
  const [selectedPhoto, setSelectedPhoto] = useState(null);
  const [showGalleryPicker, setShowGalleryPicker] = useState(false);
  const [uploadingPhoto, setUploadingPhoto] = useState(false);

  // Studio controls
  const [theme, setTheme] = useState("cinematic");
  const [platform, setPlatform] = useState("instagram");
  const [previewPlatform, setPreviewPlatform] = useState("instagram");

  // Generated / editable studio content
  const [studioResult, setStudioResult] = useState(null);
  const [activeCaptionIdx, setActiveCaptionIdx] = useState(0);
  const [editingPostId, setEditingPostId] = useState("");
  const [generating, setGenerating] = useState(false);
  const [saving, setSaving] = useState(false);

  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const loadWorkspace = useCallback(async () => {
    if (!token || !selectedTrip) return;
    setLoading(true);
    setError("");
    try {
      const [photoList, postsList] = await Promise.all([
        fetchMemories(token, selectedTrip.id, "photo"),
        fetchSavedSocialPosts(token, selectedTrip.id).catch(() => []),
      ]);
      setGalleryPhotos(Array.isArray(photoList) ? photoList : []);
      setSavedPosts(Array.isArray(postsList) ? postsList : []);
    } catch (err) {
      setError(err.message || "Failed to load Social Media Studio.");
    } finally {
      setLoading(false);
    }
  }, [token, selectedTrip]);

  useEffect(() => {
    setSelectedPhoto(null);
    setStudioResult(null);
    setEditingPostId("");
    setNotice("");
    loadWorkspace();
  }, [loadWorkspace]);

  async function handleUploadDevicePhoto(e) {
    const file = e.target.files?.[0] || null;
    e.target.value = "";
    if (!file || !selectedTrip) return;
    setUploadingPhoto(true);
    setError("");
    setNotice("");
    try {
      const uploaded = await uploadPhotos(
        token,
        selectedTrip.id,
        [file],
        null,
        [`Social Media Studio: ${file.name}`]
      );
      const created = Array.isArray(uploaded) ? uploaded[0] : uploaded;
      if (created) {
        setGalleryPhotos((prev) => [created, ...prev]);
        setSelectedPhoto(created);
        setStudioResult(null);
        setEditingPostId("");
        setNotice(`Uploaded "${created.original_filename || file.name}" and selected for studio.`);
      }
    } catch (err) {
      setError(err.message || "Failed to upload photograph.");
    } finally {
      setUploadingPhoto(false);
    }
  }

  function handleSelectGalleryPhoto(photo) {
    setSelectedPhoto(photo);
    setShowGalleryPicker(false);
    setStudioResult(null);
    setEditingPostId("");
    setNotice("");
    setError("");
  }

  function handleRemoveSelectedPhoto() {
    setSelectedPhoto(null);
    setStudioResult(null);
    setEditingPostId("");
  }

  async function handleGenerateContent() {
    if (!selectedTrip || !selectedPhoto) return;
    setGenerating(true);
    setError("");
    setNotice("");
    try {
      const result = await generatePhotoSocialContent(token, selectedTrip.id, {
        memory_id: selectedPhoto.id,
        theme,
        platform,
      });
      setStudioResult(result);
      setActiveCaptionIdx(0);
      if (platform === "facebook") setPreviewPlatform("facebook");
      else if (platform === "instagram") setPreviewPlatform("instagram");
      setNotice("AI analyzed your photograph and generated fresh social media content.");
    } catch (err) {
      setError(err.message || "Failed to generate social media content.");
    } finally {
      setGenerating(false);
    }
  }

  async function handleSavePost() {
    if (!selectedTrip || !selectedPhoto || !studioResult) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      if (editingPostId) {
        const updated = await updateSavedSocialPost(token, selectedTrip.id, editingPostId, {
          theme,
          platform,
          creative_titles: studioResult.creative_titles || [],
          captions: studioResult.captions || [],
          hashtags: studioResult.hashtags || [],
          quotes: studioResult.quotes || [],
          photo_description: studioResult.photo_description || "",
        });
        setSavedPosts((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
        setNotice("Updated your saved post.");
      } else {
        const saved = await saveSocialPost(token, selectedTrip.id, {
          memory_id: selectedPhoto.id,
          theme,
          platform,
          creative_titles: studioResult.creative_titles || [],
          captions: studioResult.captions || [],
          hashtags: studioResult.hashtags || [],
          quotes: studioResult.quotes || [],
          photo_description: studioResult.photo_description || "",
          photo_filename: studioResult.photo_filename || selectedPhoto.original_filename || null,
          photo_date: studioResult.photo_date || getPhotoDate(selectedPhoto) || null,
          photo_location: studioResult.photo_location || getPhotoLocation(selectedPhoto) || null,
          trip_title: selectedTrip.title,
          model: studioResult.model || "",
        });
        setSavedPosts((prev) => [saved, ...prev]);
        setEditingPostId(saved.id);
        setNotice("Saved post to My Created Posts.");
      }
    } catch (err) {
      setError(err.message || "Failed to save post.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDeleteSavedPost(postId) {
    if (!selectedTrip) return;
    setError("");
    try {
      await deleteSavedSocialPost(token, selectedTrip.id, postId);
      setSavedPosts((prev) => prev.filter((p) => p.id !== postId));
      if (editingPostId === postId) {
        setEditingPostId("");
      }
      setNotice("Deleted saved post.");
    } catch (err) {
      setError(err.message || "Failed to delete saved post.");
    }
  }

  function handleReopenSavedPost(post) {
    const matched = galleryPhotos.find((p) => p.id === post.memory_id) || {
      id: post.memory_id,
      original_filename: post.photo_filename || "Trip Photo",
      trip_day_date: post.photo_date,
      metadata: post.photo_location ? { location_name: post.photo_location } : {},
    };
    setSelectedPhoto(matched);
    setTheme(post.theme || "cinematic");
    setPlatform(post.platform || "instagram");
    setPreviewPlatform(post.platform === "facebook" ? "facebook" : "instagram");
    setEditingPostId(post.id);
    setActiveCaptionIdx(0);
    setStudioResult({
      trip_id: post.trip_id,
      memory_id: post.memory_id,
      theme: post.theme,
      platform: post.platform,
      model: post.model || "",
      creative_titles: post.creative_titles || [],
      captions: post.captions || [],
      hashtags: post.hashtags || [],
      quotes: post.quotes || [],
      photo_description: post.photo_description || "",
      photo_filename: post.photo_filename,
      photo_date: post.photo_date,
      photo_location: post.photo_location,
      trip_title: post.trip_title,
    });
    setNotice("Loaded saved post into studio. Edit, save, or choose a new theme to regenerate.");
  }

  function handleCopyText(text, label = "Copied to clipboard.") {
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(text).catch(() => {});
    }
    setNotice(label);
  }

  function handleCopyAll() {
    if (!studioResult) return;
    const parts = [
      studioResult.creative_titles?.[0] ? `Title: ${studioResult.creative_titles[0]}` : "",
      studioResult.captions?.[activeCaptionIdx] || studioResult.captions?.[0] || "",
      studioResult.quotes?.[0] ? `"${studioResult.quotes[0]}"` : "",
      studioResult.hashtags?.length ? studioResult.hashtags.join(" ") : "",
    ].filter(Boolean);
    handleCopyText(parts.join("\n\n"), "All generated content copied.");
  }

  if (!selectedTrip) {
    return (
      <EmptyState
        title="No trip selected"
        description="Select a trip to turn your travel photographs into shareable social media content."
        actionLabel="Go to My Trips"
        onAction={() => onNavigate("trips")}
      />
    );
  }

  const photoMediaUrl = selectedPhoto
    ? `/api/trips/${selectedTrip.id}/memories/${selectedPhoto.id}/media`
    : null;
  const activeCaption =
    studioResult?.captions?.[activeCaptionIdx] || studioResult?.captions?.[0] || "";
  const hashtagsLine = (studioResult?.hashtags || []).join(" ");

  return (
    <div className="space-y-8 w-full">
      {/* A. Page Heading */}
      <div className="relative overflow-hidden rounded-3xl bg-gradient-to-r from-[#172554] via-[#8B5CF6] to-[#FF6B6B] p-7 sm:p-9 text-white shadow-xl">
        <div className="flex items-center gap-4">
          <div className="p-3.5 rounded-2xl bg-white/20 backdrop-blur-xs text-white shadow-sm">
            <Share2 className="h-7 w-7" />
          </div>
          <div>
            <h2 className="text-4xl sm:text-[42px] font-extrabold tracking-tight leading-tight">
              Social Media Studio
            </h2>
            <p className="text-[17px] font-medium text-white/90 mt-1.5 max-w-2xl">
              Turn your travel photos into beautiful, shareable social media content with AI.
            </p>
          </div>
        </div>
      </div>

      <ErrorMessage message={error} onDismiss={() => setError("")} />
      {notice && (
        <div
          role="status"
          className="bg-[#0D9488]/10 border-2 border-[#0D9488]/40 text-[#172554] rounded-2xl px-5 py-3.5 text-[15px] font-semibold flex items-center gap-2.5"
        >
          <Check className="h-5 w-5 text-[#0D9488] shrink-0" />
          <span>{notice}</span>
        </div>
      )}

      {/* B. Photo Selection */}
      <section className="bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#172554]/10 shadow-md space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h3 className="text-[24px] font-extrabold text-[#172554]">1. Choose a Travel Photo</h3>
            <p className="text-[15px] font-medium text-[#172554]/70 mt-0.5">
              Upload a new photo from your device or pick an existing photo from {selectedTrip.title}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <label className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-[#0D9488] text-white text-[15px] font-bold hover:bg-[#0F766E] cursor-pointer shadow-sm transition-colors">
              <Upload className="h-4 w-4" />
              {uploadingPhoto ? "Uploading..." : "Upload Photo"}
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                aria-label="Upload photo from device"
                disabled={uploadingPhoto}
                onChange={handleUploadDevicePhoto}
                className="hidden"
              />
            </label>
            <button
              type="button"
              onClick={() => setShowGalleryPicker((v) => !v)}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl border-2 border-[#8B5CF6] text-[#8B5CF6] text-[15px] font-bold hover:bg-[#8B5CF6] hover:text-white transition-colors"
            >
              <ImageIcon className="h-4 w-4" />
              Select from Memory Gallery
            </button>
          </div>
        </div>

        {showGalleryPicker && (
          <div className="p-5 rounded-2xl bg-[#FFF8EE] border-2 border-[#8B5CF6]/25 space-y-3">
            <div className="flex items-center justify-between">
              <p className="text-[15px] font-bold text-[#172554]">
                Memory Gallery Photos ({galleryPhotos.length})
              </p>
              <button
                type="button"
                onClick={() => setShowGalleryPicker(false)}
                className="text-sm font-bold text-[#172554]/70 hover:text-[#172554]"
              >
                Close
              </button>
            </div>
            {galleryPhotos.length === 0 ? (
              <p className="text-[15px] text-[#172554]/70">
                No photos uploaded for this trip yet. Upload a photo above to get started.
              </p>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-6 gap-3">
                {galleryPhotos.map((photo) => (
                  <button
                    key={photo.id}
                    type="button"
                    onClick={() => handleSelectGalleryPhoto(photo)}
                    className={`group text-left rounded-2xl overflow-hidden border-2 bg-white p-1.5 transition-all ${
                      selectedPhoto?.id === photo.id
                        ? "border-[#0D9488] ring-2 ring-[#0D9488]/30"
                        : "border-[#172554]/10 hover:border-[#8B5CF6]"
                    }`}
                  >
                    <AuthenticatedThumbnail
                      token={token}
                      thumbnailUrl={`/api/trips/${selectedTrip.id}/memories/${photo.id}/media`}
                      alt={photo.original_filename || "Gallery photo"}
                      className="w-full h-28 object-cover rounded-xl"
                    />
                    <p className="text-xs font-bold text-[#172554] truncate mt-1.5 px-1">
                      {photo.original_filename || "Photo"}
                    </p>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {loading ? (
          <LoadingState message="Loading trip photographs..." />
        ) : selectedPhoto ? (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center bg-[#FFF8EE] p-5 rounded-2xl border-2 border-[#FBBF24]/40">
            <div className="lg:col-span-5">
              <AuthenticatedThumbnail
                token={token}
                thumbnailUrl={photoMediaUrl}
                alt={selectedPhoto.original_filename || "Selected photo"}
                className="w-full h-72 object-contain rounded-2xl bg-[#172554]/5 shadow-sm"
              />
            </div>
            <div className="lg:col-span-7 space-y-3">
              <span className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider px-3 py-1 rounded-full bg-[#0D9488] text-white">
                <Camera className="h-3.5 w-3.5" /> Selected Photo
              </span>
              <h4 className="text-[22px] font-extrabold text-[#172554] break-all">
                {selectedPhoto.original_filename || selectedPhoto.title || "Trip Photograph"}
              </h4>
              <div className="flex flex-wrap gap-3 text-[14px] font-semibold text-[#172554]/80">
                <span>Trip: {selectedTrip.title}</span>
                {getPhotoDate(selectedPhoto) && (
                  <span>• Date: {getPhotoDate(selectedPhoto)}</span>
                )}
                {(studioResult?.photo_location || getPhotoLocation(selectedPhoto)) && (
                  <span className="inline-flex items-center gap-1 text-[#0D9488]">
                    • <MapPin className="h-4 w-4" />
                    {studioResult?.photo_location || getPhotoLocation(selectedPhoto)}
                  </span>
                )}
              </div>
              <div className="flex flex-wrap gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setShowGalleryPicker(true)}
                  className="px-4 py-2 rounded-xl border-2 border-[#172554]/20 bg-white text-[#172554] text-sm font-bold hover:bg-slate-50"
                >
                  Replace Photo
                </button>
                <button
                  type="button"
                  onClick={handleRemoveSelectedPhoto}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border-2 border-[#FF6B6B]/40 text-[#FF6B6B] text-sm font-bold hover:bg-[#FF6B6B]/10"
                >
                  <X className="h-4 w-4" /> Remove Photo
                </button>
              </div>
            </div>
          </div>
        ) : (
          <EmptyState
            title="No photograph selected"
            description="Upload a photo from your device or choose one from your Memory Gallery to start creating social content."
          />
        )}
      </section>

      {/* C. Theme, D. Platform & E. Generate Content */}
      <section className="bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#8B5CF6]/20 shadow-md space-y-6">
        <div className="space-y-3">
          <h3 className="text-[24px] font-extrabold text-[#172554]">2. Choose a Theme</h3>
          <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
            {THEMES.map((t) => {
              const active = theme === t.value;
              return (
                <button
                  key={t.value}
                  type="button"
                  onClick={() => setTheme(t.value)}
                  className={`text-left p-4 rounded-2xl border-2 transition-all ${
                    active
                      ? "bg-[#8B5CF6] text-white border-[#8B5CF6] shadow-md"
                      : "bg-[#FFF8EE] text-[#172554] border-[#172554]/15 hover:border-[#8B5CF6]"
                  }`}
                >
                  <p className="text-[16px] font-extrabold">{t.label}</p>
                  <p className={`text-xs font-medium mt-0.5 ${active ? "text-white/85" : "text-[#172554]/65"}`}>
                    {t.desc}
                  </p>
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex flex-wrap items-end justify-between gap-4 pt-2 border-t-2 border-[#FFF8EE]">
          <div className="space-y-2">
            <h3 className="text-[20px] font-extrabold text-[#172554]">3. Choose Social Media Platform</h3>
            <div className="flex flex-wrap gap-2.5">
              {PLATFORMS.map((p) => {
                const active = platform === p.value;
                return (
                  <button
                    key={p.value}
                    type="button"
                    onClick={() => setPlatform(p.value)}
                    className={`px-4 py-2.5 rounded-xl border-2 text-[15px] font-bold transition-colors ${
                      active
                        ? "bg-[#172554] text-white border-[#172554]"
                        : "bg-[#FFF8EE] text-[#172554] border-[#172554]/15 hover:border-[#172554]"
                    }`}
                  >
                    {p.label}
                  </button>
                );
              })}
            </div>
          </div>

          <button
            type="button"
            disabled={!selectedPhoto || generating}
            onClick={handleGenerateContent}
            className="inline-flex items-center gap-2.5 px-7 py-3.5 rounded-2xl bg-gradient-to-r from-[#0D9488] via-[#3B82F6] to-[#8B5CF6] text-white text-[16px] font-extrabold shadow-lg hover:brightness-105 disabled:opacity-50 transition-all"
          >
            <Sparkles className="h-5 w-5" />
            {generating ? "Analyzing Photo & Generating..." : "Generate Content"}
          </button>
        </div>
      </section>

      {/* F. Editable Generated Results + G. Social Media Preview */}
      {studioResult && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
          {/* Editable Cards */}
          <div className="xl:col-span-7 space-y-5">
            <div className="bg-white p-6 rounded-3xl border-2 border-[#172554]/10 shadow-md flex flex-wrap items-center justify-between gap-3">
              <h3 className="text-[22px] font-extrabold text-[#172554]">Generated Content</h3>
              <div className="flex flex-wrap gap-2.5">
                <button
                  type="button"
                  disabled={generating}
                  onClick={handleGenerateContent}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border-2 border-[#8B5CF6] text-[#8B5CF6] text-sm font-bold hover:bg-[#8B5CF6] hover:text-white disabled:opacity-50"
                >
                  <RefreshCw className="h-4 w-4" /> Regenerate
                </button>
                <button
                  type="button"
                  onClick={handleCopyAll}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border-2 border-[#172554]/20 text-[#172554] text-sm font-bold hover:bg-[#FFF8EE]"
                >
                  <Copy className="h-4 w-4" /> Copy All
                </button>
                <button
                  type="button"
                  disabled={saving}
                  onClick={handleSavePost}
                  className="inline-flex items-center gap-1.5 px-5 py-2 rounded-xl bg-[#FF8A3D] text-white text-sm font-bold hover:bg-[#F97316] disabled:opacity-50 shadow-sm"
                >
                  <Bookmark className="h-4 w-4" />
                  {saving ? "Saving..." : editingPostId ? "Update Saved Post" : "Save Post"}
                </button>
              </div>
            </div>

            {/* 1. Creative Titles */}
            <div className="bg-white p-6 rounded-3xl border-2 border-[#8B5CF6]/20 shadow-sm space-y-3">
              <h4 className="text-[14px] font-extrabold uppercase tracking-wider text-[#8B5CF6]">
                Creative Titles
              </h4>
              {(studioResult.creative_titles || []).map((title, idx) => (
                <div key={`title-${idx}`} className="flex gap-2">
                  <input
                    type="text"
                    value={title}
                    onChange={(e) => {
                      const next = [...studioResult.creative_titles];
                      next[idx] = e.target.value;
                      setStudioResult({ ...studioResult, creative_titles: next });
                    }}
                    className="flex-1 border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3.5 py-2 text-[15px] font-semibold text-[#172554]"
                  />
                  <button
                    type="button"
                    onClick={() => handleCopyText(title, "Title copied.")}
                    className="px-3.5 py-2 rounded-xl border-2 border-[#172554]/20 text-[#172554] text-sm font-bold hover:bg-[#FFF8EE]"
                  >
                    Copy
                  </button>
                </div>
              ))}
            </div>

            {/* 2. Social Media Captions */}
            <div className="bg-white p-6 rounded-3xl border-2 border-[#FF6B6B]/25 shadow-sm space-y-3">
              <h4 className="text-[14px] font-extrabold uppercase tracking-wider text-[#FF6B6B]">
                Social Media Captions
              </h4>
              {(studioResult.captions || []).map((cap, idx) => (
                <div
                  key={`cap-${idx}`}
                  className={`p-3.5 rounded-2xl border-2 space-y-2 ${
                    idx === activeCaptionIdx
                      ? "bg-[#FFF8EE] border-[#0D9488]"
                      : "bg-[#FFF8EE] border-[#172554]/10"
                  }`}
                >
                  <div className="flex items-center justify-between text-xs font-bold text-[#172554]/70">
                    <button
                      type="button"
                      onClick={() => setActiveCaptionIdx(idx)}
                      className="text-[#0D9488] hover:underline"
                    >
                      {idx === activeCaptionIdx ? "Active in Preview" : "Use in Preview"}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleCopyText(cap, "Caption copied.")}
                      className="text-[#172554] hover:underline"
                    >
                      Copy
                    </button>
                  </div>
                  <textarea
                    rows={3}
                    value={cap}
                    onChange={(e) => {
                      const next = studioResult.captions.map((item, i) =>
                        i === idx ? e.target.value : item
                      );
                      setStudioResult({ ...studioResult, captions: next });
                    }}
                    className="w-full border-2 border-[#172554]/15 bg-white rounded-xl px-3.5 py-2 text-[15px] font-medium text-[#172554]"
                  />
                </div>
              ))}
            </div>

            {/* 3. Hashtags */}
            <div className="bg-white p-6 rounded-3xl border-2 border-[#0D9488]/20 shadow-sm space-y-3">
              <div className="flex items-center justify-between">
                <h4 className="text-[14px] font-extrabold uppercase tracking-wider text-[#0D9488]">
                  Hashtags
                </h4>
                <button
                  type="button"
                  onClick={() => handleCopyText(hashtagsLine, "Hashtags copied.")}
                  className="px-3.5 py-1.5 rounded-xl border-2 border-[#172554]/20 text-[#172554] text-sm font-bold hover:bg-[#FFF8EE]"
                >
                  Copy
                </button>
              </div>
              <input
                type="text"
                aria-label="Editable hashtags"
                value={hashtagsLine}
                onChange={(e) => {
                  const tags = e.target.value
                    .split(/\s+/)
                    .map((t) => t.trim())
                    .filter(Boolean);
                  setStudioResult({ ...studioResult, hashtags: tags });
                }}
                className="w-full border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3.5 py-2.5 text-[15px] font-bold text-[#0D9488]"
              />
            </div>

            {/* 4. Quotations */}
            <div className="bg-white p-6 rounded-3xl border-2 border-[#FBBF24]/50 shadow-sm space-y-3">
              <h4 className="text-[14px] font-extrabold uppercase tracking-wider text-[#FF8A3D]">
                Quotations
              </h4>
              {(studioResult.quotes || []).map((q, idx) => (
                <div key={`quote-${idx}`} className="flex gap-2">
                  <input
                    type="text"
                    value={q}
                    onChange={(e) => {
                      const next = [...studioResult.quotes];
                      next[idx] = e.target.value;
                      setStudioResult({ ...studioResult, quotes: next });
                    }}
                    className="flex-1 border-2 border-[#FBBF24]/50 bg-[#FFF8EE] rounded-xl px-3.5 py-2 text-[15px] font-medium text-[#172554]"
                  />
                  <button
                    type="button"
                    onClick={() => handleCopyText(q, "Quote copied.")}
                    className="px-3.5 py-2 rounded-xl border-2 border-[#172554]/20 text-[#172554] text-sm font-bold hover:bg-[#FFF8EE]"
                  >
                    Copy
                  </button>
                </div>
              ))}
            </div>

            {/* 5. Photo Description */}
            <div className="bg-white p-6 rounded-3xl border-2 border-[#3B82F6]/20 shadow-sm space-y-3">
              <div className="flex items-center justify-between">
                <h4 className="text-[14px] font-extrabold uppercase tracking-wider text-[#3B82F6]">
                  Photo Description
                </h4>
                <button
                  type="button"
                  onClick={() =>
                    handleCopyText(studioResult.photo_description || "", "Description copied.")
                  }
                  className="px-3.5 py-1.5 rounded-xl border-2 border-[#172554]/20 text-[#172554] text-sm font-bold hover:bg-[#FFF8EE]"
                >
                  Copy
                </button>
              </div>
              <textarea
                rows={3}
                aria-label="Photo description"
                value={studioResult.photo_description || ""}
                onChange={(e) =>
                  setStudioResult({ ...studioResult, photo_description: e.target.value })
                }
                className="w-full border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3.5 py-2.5 text-[15px] font-medium text-[#172554]"
              />
            </div>
          </div>

          {/* G. Social Media Post Preview */}
          <div className="xl:col-span-5 bg-white p-6 rounded-3xl border-2 border-[#172554]/10 shadow-md space-y-4 sticky top-28">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[20px] font-extrabold text-[#172554]">Social Media Preview</h3>
              <div className="inline-flex rounded-xl bg-[#FFF8EE] p-1 border border-[#172554]/15">
                <button
                  type="button"
                  onClick={() => setPreviewPlatform("instagram")}
                  className={`px-3 py-1.5 rounded-lg text-xs font-bold ${
                    previewPlatform === "instagram"
                      ? "bg-[#8B5CF6] text-white"
                      : "text-[#172554]"
                  }`}
                >
                  Instagram Preview
                </button>
                <button
                  type="button"
                  onClick={() => setPreviewPlatform("facebook")}
                  className={`px-3 py-1.5 rounded-lg text-xs font-bold ${
                    previewPlatform === "facebook"
                      ? "bg-[#3B82F6] text-white"
                      : "text-[#172554]"
                  }`}
                >
                  Facebook Preview
                </button>
              </div>
            </div>

            <div className="rounded-2xl border-2 border-slate-200 overflow-hidden bg-white shadow-sm">
              <div className="px-4 py-3 flex items-center gap-3 border-b border-slate-100">
                <div className="h-9 w-9 rounded-full bg-gradient-to-br from-[#0D9488] to-[#8B5CF6] text-white flex items-center justify-center">
                  <Compass className="h-5 w-5" />
                </div>
                <div className="min-w-0">
                  <p className="text-sm font-extrabold text-[#172554] truncate">
                    {selectedTrip.title}
                  </p>
                  <p className="text-xs font-medium text-slate-500 truncate">
                    {studioResult.photo_location || selectedTrip.destination}
                  </p>
                </div>
              </div>

              {previewPlatform === "facebook" && (
                <div className="px-4 pt-3 pb-2 space-y-1.5">
                  <p className="text-sm font-medium text-[#172554] whitespace-pre-line">
                    {activeCaption}
                  </p>
                  {hashtagsLine && (
                    <p className="text-xs font-bold text-[#3B82F6]">{hashtagsLine}</p>
                  )}
                </div>
              )}

              <AuthenticatedThumbnail
                token={token}
                thumbnailUrl={photoMediaUrl}
                alt="Social preview"
                className="w-full h-72 object-cover"
              />

              {previewPlatform === "instagram" ? (
                <div className="p-4 space-y-2">
                  <div className="flex items-center gap-4 text-[#172554]">
                    <Heart className="h-5 w-5" />
                    <MessageCircle className="h-5 w-5" />
                    <Share2 className="h-5 w-5" />
                  </div>
                  <p className="text-sm font-medium text-[#172554] whitespace-pre-line">
                    {activeCaption}
                  </p>
                  {hashtagsLine && (
                    <p className="text-xs font-bold text-[#0D9488]">{hashtagsLine}</p>
                  )}
                </div>
              ) : (
                <div className="px-4 py-2.5 border-t border-slate-100 flex items-center justify-around text-xs font-bold text-slate-600">
                  <span className="inline-flex items-center gap-1.5">
                    <ThumbsUp className="h-4 w-4" /> Like
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <MessageCircle className="h-4 w-4" /> Comment
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <Share2 className="h-4 w-4" /> Share
                  </span>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* H. My Created Posts */}
      <section className="bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#172554]/10 shadow-md space-y-5">
        <div className="flex items-center gap-3">
          <div className="p-3 rounded-2xl bg-[#172554] text-white">
            <Layers className="h-5 w-5" />
          </div>
          <div>
            <h3 className="text-[24px] font-extrabold text-[#172554]">
              My Created Posts ({savedPosts.length})
            </h3>
            <p className="text-[15px] font-medium text-[#172554]/70">
              View, edit, reopen with another theme, or delete your saved social posts
            </p>
          </div>
        </div>

        {savedPosts.length === 0 ? (
          <EmptyState
            title="No saved posts yet"
            description="Generate content for a photograph and click Save Post to store it here."
          />
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
            {savedPosts.map((post) => (
              <div
                key={post.id}
                className="rounded-3xl bg-[#FFF8EE] border-2 border-[#172554]/10 overflow-hidden shadow-sm flex flex-col"
              >
                <AuthenticatedThumbnail
                  token={token}
                  thumbnailUrl={`/api/trips/${selectedTrip.id}/memories/${post.memory_id}/media`}
                  alt={post.photo_filename || "Saved post photo"}
                  className="w-full h-48 object-cover"
                />
                <div className="p-4 flex-1 flex flex-col justify-between space-y-3 bg-white">
                  <div className="space-y-1.5">
                    <div className="flex flex-wrap gap-1.5">
                      <span className="text-xs font-extrabold uppercase px-2.5 py-0.5 rounded-full bg-[#8B5CF6]/15 text-[#8B5CF6]">
                        {post.theme.replace(/_/g, " ")}
                      </span>
                      <span className="text-xs font-extrabold uppercase px-2.5 py-0.5 rounded-full bg-[#0D9488]/15 text-[#0D9488]">
                        {post.platform}
                      </span>
                    </div>
                    <p className="text-[16px] font-bold text-[#172554] line-clamp-1">
                      {post.creative_titles?.[0] || post.photo_filename || "Saved Post"}
                    </p>
                    <p className="text-sm font-medium text-[#172554]/80 line-clamp-2">
                      {post.captions?.[0] || post.photo_description}
                    </p>
                  </div>

                  <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-100">
                    <button
                      type="button"
                      onClick={() => handleReopenSavedPost(post)}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-[#0D9488] text-white text-xs font-bold hover:bg-[#0F766E]"
                    >
                      <Edit3 className="h-3.5 w-3.5" /> Reopen &amp; Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteSavedPost(post.id)}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-[#FF6B6B]/40 text-[#FF6B6B] text-xs font-bold hover:bg-[#FF6B6B]/10 ml-auto"
                    >
                      <Trash2 className="h-3.5 w-3.5" /> Delete
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
