import React, { useEffect, useMemo, useState } from "react";
import { ArrowRight, CalendarDays, Camera, CheckCircle2, Film, Trash2, UploadCloud } from "lucide-react";
import { uploadPhotos, uploadVideo } from "../api/client.js";
import EmptyState from "../components/EmptyState.jsx";
import ErrorMessage from "../components/ErrorMessage.jsx";
import UploadDropzone from "../components/UploadDropzone.jsx";

const TRIP_DAY_FORMATTER = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});

export function buildTripDays(startDateStr, endDateStr) {
  if (!startDateStr || !endDateStr) return [];
  const startParts = startDateStr.split("-").map(Number);
  const endParts = endDateStr.split("-").map(Number);
  if (startParts.length !== 3 || endParts.length !== 3) return [];
  const startMs = Date.UTC(startParts[0], startParts[1] - 1, startParts[2]);
  const endMs = Date.UTC(endParts[0], endParts[1] - 1, endParts[2]);
  if (Number.isNaN(startMs) || Number.isNaN(endMs) || endMs < startMs) return [];

  const totalDays = Math.floor((endMs - startMs) / 86400000) + 1;
  const days = [];
  for (let i = 0; i < totalDays; i += 1) {
    const dt = new Date(startMs + i * 86400000);
    const isoDate = dt.toISOString().slice(0, 10);
    const formatted = TRIP_DAY_FORMATTER.format(dt);
    days.push({
      dayNumber: i + 1,
      date: isoDate,
      label: `Day ${i + 1} – ${formatted}`,
    });
  }
  return days;
}

export default function UploadMemories({ token, selectedTrip, onNavigate }) {
  const tripDays = useMemo(
    () => buildTripDays(selectedTrip?.start_date, selectedTrip?.end_date),
    [selectedTrip?.start_date, selectedTrip?.end_date]
  );
  const [selectedDayNumber, setSelectedDayNumber] = useState(() =>
    tripDays.length > 0 ? String(tripDays[0].dayNumber) : ""
  );
  const [pendingPhotos, setPendingPhotos] = useState([]);
  const [pendingVideo, setPendingVideo] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [statusMessage, setStatusMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    setSelectedDayNumber(tripDays.length > 0 ? String(tripDays[0].dayNumber) : "");
    setPendingPhotos([]);
    setPendingVideo(null);
  }, [selectedTrip?.id, selectedTrip?.start_date, selectedTrip?.end_date, tripDays]);

  const selectedDay = useMemo(
    () => tripDays.find((d) => String(d.dayNumber) === String(selectedDayNumber)) || null,
    [tripDays, selectedDayNumber]
  );

  if (!selectedTrip) {
    return (
      <EmptyState
        title="No trip selected"
        description="Select or create a trip before uploading photos or videos."
        actionLabel="Go to My Trips"
        onAction={() => onNavigate("trips")}
      />
    );
  }

  function handleSelectPhotos(files) {
    setError("");
    setStatusMessage("");
    setPendingPhotos((prev) => [
      ...prev,
      ...files.map((file) => ({ file, caption: "" })),
    ]);
  }

  function handlePhotoCaptionChange(index, value) {
    setPendingPhotos((prev) =>
      prev.map((item, idx) => (idx === index ? { ...item, caption: value } : item))
    );
  }

  function handleRemovePhoto(index) {
    setPendingPhotos((prev) => prev.filter((_, idx) => idx !== index));
  }

  const allPhotosHaveCaptions =
    pendingPhotos.length > 0 && pendingPhotos.every((item) => item.caption.trim().length > 0);

  async function handleUploadPhotos(e) {
    e.preventDefault();
    if (!selectedDay || !allPhotosHaveCaptions) {
      setError("Please select a trip day and enter a caption for every photo.");
      return;
    }
    setUploading(true);
    setError("");
    setStatusMessage("");
    try {
      const files = pendingPhotos.map((item) => item.file);
      const captions = pendingPhotos.map((item) => item.caption.trim());
      const created = await uploadPhotos(token, selectedTrip.id, files, selectedDay, captions);
      setPendingPhotos([]);
      setStatusMessage(
        `Uploaded ${created.length} photo(s) for ${selectedDay.label} with EXIF metadata extraction.`
      );
    } catch (err) {
      setError(err.message || "Failed to upload photos.");
    } finally {
      setUploading(false);
    }
  }

  function handleSelectVideo(files) {
    if (!files.length) return;
    setError("");
    setStatusMessage("");
    setPendingVideo({ file: files[0], caption: "" });
  }

  const videoHasCaption = Boolean(pendingVideo && pendingVideo.caption.trim().length > 0);

  async function handleUploadVideo(e) {
    e.preventDefault();
    if (!selectedDay || !pendingVideo || !videoHasCaption) {
      setError("Please select a trip day and enter a caption for the video.");
      return;
    }
    setUploading(true);
    setError("");
    setStatusMessage("");
    try {
      const created = await uploadVideo(
        token,
        selectedTrip.id,
        pendingVideo.file,
        selectedDay,
        pendingVideo.caption.trim()
      );
      setPendingVideo(null);
      setStatusMessage(
        `Uploaded video "${created.original_filename || "video"}" for ${selectedDay.label} and extracted frames.`
      );
    } catch (err) {
      setError(err.message || "Failed to upload video.");
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="space-y-6 w-full">
      <div className="bg-gradient-to-r from-[#172554] via-[#0D9488] to-[#FF8A3D] text-white p-7 sm:p-8 rounded-3xl shadow-lg flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <div className="h-14 w-14 rounded-2xl bg-[#FBBF24] text-[#172554] flex items-center justify-center shadow-md shrink-0">
            <UploadCloud className="h-7 w-7" />
          </div>
          <div>
            <h2 className="text-3xl sm:text-4xl font-extrabold">Upload Memories</h2>
            <p className="text-base font-medium text-white/90 mt-1">
              Adding memories to <span className="font-extrabold text-[#FBBF24]">{selectedTrip.title}</span>
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => onNavigate("gallery")}
          className="inline-flex items-center gap-2 px-5 py-3 rounded-2xl bg-white text-[#172554] text-base font-bold hover:bg-[#FBBF24] shadow-md transition-colors"
        >
          View Memory Gallery
          <ArrowRight className="h-5 w-5" />
        </button>
      </div>

      <ErrorMessage message={error} onDismiss={() => setError("")} />
      {statusMessage && (
        <div className="bg-emerald-100 border-2 border-emerald-500 text-emerald-950 rounded-2xl px-5 py-4 text-base flex items-center gap-2.5 font-bold">
          <CheckCircle2 className="h-6 w-6 text-emerald-700 shrink-0" />
          <span>{statusMessage}</span>
        </div>
      )}

      {tripDays.length > 0 && (
        <div className="bg-white p-6 rounded-3xl border-2 border-[#FF8A3D]/40 shadow-md flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <div className="p-3.5 rounded-2xl bg-[#FF8A3D] text-white shadow-sm">
              <CalendarDays className="h-6 w-6" />
            </div>
            <div>
              <label
                htmlFor="trip-day-select"
                className="block text-xl font-extrabold text-[#172554]"
              >
                Select Trip Day
              </label>
              <p className="text-sm font-medium text-slate-600 mt-0.5">
                Applies to all photos and videos uploaded below
              </p>
            </div>
          </div>
          <select
            id="trip-day-select"
            aria-label="Select Trip Day"
            value={selectedDayNumber}
            onChange={(e) => setSelectedDayNumber(e.target.value)}
            className="border-2 border-[#0D9488] bg-[#FFF8EE] rounded-xl px-4 py-3 text-base font-bold text-[#172554] min-w-[270px]"
          >
            {tripDays.map((day) => (
              <option key={day.dayNumber} value={String(day.dayNumber)}>
                {day.label}
              </option>
            ))}
          </select>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <form
          onSubmit={handleUploadPhotos}
          className="bg-white p-7 rounded-3xl border-2 border-slate-200 shadow-md space-y-5"
        >
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-[#0D9488] text-white">
              <Camera className="h-5 w-5" />
            </div>
            <h3 className="text-2xl font-extrabold text-[#172554]">Upload Photos</h3>
          </div>
          <UploadDropzone
            label={uploading ? "Uploading..." : "Drop photos here or click to browse"}
            accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"
            multiple
            helperText="Supports JPEG, PNG, WEBP (up to 10 photos per upload)"
            onFilesSelected={handleSelectPhotos}
          />

          {pendingPhotos.length > 0 && (
            <div className="space-y-3 pt-3 border-t border-slate-100">
              {pendingPhotos.map((item, idx) => (
                <div
                  key={`${item.file.name}-${idx}`}
                  className="p-4 rounded-2xl bg-[#FFF8EE] border-2 border-slate-200 space-y-2.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-base font-bold text-[#172554] truncate">
                      {item.file.name}
                    </span>
                    <button
                      type="button"
                      onClick={() => handleRemovePhoto(idx)}
                      className="inline-flex items-center gap-1 text-sm font-bold text-rose-600 hover:underline"
                    >
                      <Trash2 className="h-4 w-4" />
                      Remove
                    </button>
                  </div>
                  <textarea
                    required
                    rows={2}
                    aria-label={`Caption for ${item.file.name}`}
                    placeholder={`Required caption for ${item.file.name}...`}
                    value={item.caption}
                    onChange={(e) => handlePhotoCaptionChange(idx, e.target.value)}
                    className="w-full border-2 border-slate-300 bg-white rounded-xl px-3.5 py-2.5 text-base font-medium focus:outline-none focus:border-[#0D9488]"
                  />
                </div>
              ))}
              <button
                type="submit"
                disabled={uploading || !allPhotosHaveCaptions}
                className="w-full py-3.5 px-5 rounded-xl bg-gradient-to-r from-[#0D9488] to-[#3B82F6] text-white text-base font-bold hover:opacity-95 disabled:opacity-50 shadow-md transition-all"
              >
                {uploading ? "Uploading..." : `Upload ${pendingPhotos.length} Photo(s)`}
              </button>
            </div>
          )}
        </form>

        <form
          onSubmit={handleUploadVideo}
          className="bg-white p-7 rounded-3xl border-2 border-slate-200 shadow-md space-y-5"
        >
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-[#FF8A3D] text-white">
              <Film className="h-5 w-5" />
            </div>
            <h3 className="text-2xl font-extrabold text-[#172554]">Upload Video</h3>
          </div>
          <UploadDropzone
            label={uploading ? "Uploading..." : "Drop a video here or click to browse"}
            accept="video/mp4,video/quicktime,.mp4,.mov"
            multiple={false}
            helperText="Supports MP4 / MOV; extracts metadata and representative frames"
            onFilesSelected={handleSelectVideo}
          />

          {pendingVideo && (
            <div className="space-y-3 pt-3 border-t border-slate-100">
              <div className="p-4 rounded-2xl bg-[#FFF8EE] border-2 border-slate-200 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-base font-bold text-[#172554] truncate">
                    {pendingVideo.file.name}
                  </span>
                  <button
                    type="button"
                    onClick={() => setPendingVideo(null)}
                    className="inline-flex items-center gap-1 text-sm font-bold text-rose-600 hover:underline"
                  >
                    <Trash2 className="h-4 w-4" />
                    Remove
                  </button>
                </div>
                <textarea
                  required
                  rows={2}
                  aria-label={`Caption for ${pendingVideo.file.name}`}
                  placeholder={`Required caption for ${pendingVideo.file.name}...`}
                  value={pendingVideo.caption}
                  onChange={(e) =>
                    setPendingVideo((prev) => (prev ? { ...prev, caption: e.target.value } : null))
                  }
                  className="w-full border-2 border-slate-300 bg-white rounded-xl px-3.5 py-2.5 text-base font-medium focus:outline-none focus:border-[#FF8A3D]"
                />
              </div>
              <button
                type="submit"
                disabled={uploading || !videoHasCaption}
                className="w-full py-3.5 px-5 rounded-xl bg-gradient-to-r from-[#FF8A3D] to-[#FF6B6B] text-white text-base font-bold hover:opacity-95 disabled:opacity-50 shadow-md transition-all"
              >
                {uploading ? "Uploading..." : "Upload Video"}
              </button>
            </div>
          )}
        </form>
      </div>
    </div>
  );
}
