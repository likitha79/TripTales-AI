/**
 * Cinematic Travel Video Renderer (HTML5 Canvas + MediaRecorder + Web Audio).
 * Generates genuine playable video files directly from authenticated trip photos
 * without blocking the backend or storing temporary files on the server.
 */

export const ASPECT_RATIOS = [
  { value: "16:9", label: "16:9 Full HD (1920×1080)", width: 1920, height: 1080 },
  { value: "9:16", label: "9:16 Vertical (1080×1920)", width: 1080, height: 1920 },
  { value: "1:1", label: "1:1 Square (1080×1080)", width: 1080, height: 1080 },
];

export const TRANSITION_STYLES = [
  { value: "ken_burns", label: "Ken Burns Pan & Zoom" },
  { value: "crossfade", label: "Smooth Crossfade" },
  { value: "zoom_in", label: "Cinematic Zoom In" },
  { value: "zoom_out", label: "Cinematic Zoom Out" },
  { value: "fade", label: "Elegant Fade" },
];

export const THEME_PALETTES = {
  classic: {
    bgTop: "#0F172A",
    bgBottom: "#1E1B4B",
    accent: "#FBBF24",
    accent2: "#FF8A3D",
    text: "#FFFFFF",
    subtext: "rgba(255,255,255,0.85)",
    badgeBg: "rgba(251,191,36,0.22)",
  },
  minimal: {
    bgTop: "#134E4A",
    bgBottom: "#0F172A",
    accent: "#2DD4BF",
    accent2: "#38BDF8",
    text: "#FFFFFF",
    subtext: "rgba(255,255,255,0.88)",
    badgeBg: "rgba(45,212,191,0.22)",
  },
  adventure: {
    bgTop: "#064E3B",
    bgBottom: "#172554",
    accent: "#F59E0B",
    accent2: "#10B981",
    text: "#ECFDF5",
    subtext: "rgba(236,253,245,0.86)",
    badgeBg: "rgba(245,158,11,0.25)",
  },
  elegant: {
    bgTop: "#312E81",
    bgBottom: "#4C1D95",
    accent: "#FB7185",
    accent2: "#C4B5FD",
    text: "#FFFFFF",
    subtext: "rgba(255,255,255,0.88)",
    badgeBg: "rgba(251,113,133,0.24)",
  },
};

export function getAspectDimensions(ratioValue = "16:9") {
  return ASPECT_RATIOS.find((r) => r.value === ratioValue) || ASPECT_RATIOS[0];
}

export function formatTime(seconds) {
  const safe = Math.max(0, Math.floor(Number.isFinite(seconds) ? seconds : 0));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

/**
 * Flatten backend presentation slides into chronological video scenes.
 * Every photo in each day gets its own cinematic frame with its caption, summary, and locations.
 */
export function buildVideoScenes(presentation, { videoTitle, closingQuote } = {}) {
  if (!presentation || !Array.isArray(presentation.slides)) return [];
  const scenes = [];
  const resolvedTitle = (videoTitle || presentation.trip_title || "Travel Memories").trim();

  for (const slide of presentation.slides) {
    if (slide.slide_type === "title") {
      scenes.push({
        id: slide.slide_id || "scene-title",
        slideType: "title",
        badge: "Travel Film",
        title: resolvedTitle,
        subtitle: slide.subtitle || `${presentation.destination} • ${presentation.start_date} to ${presentation.end_date}`,
        locations: [],
        caption: "",
        summary: "",
        thumbnailUrl: null,
        highlights: [],
      });
    } else if (slide.slide_type === "day") {
      const mediaList = Array.isArray(slide.media) ? slide.media : [];
      const dayLabel = slide.day_number != null ? `Day ${slide.day_number}` : "Travel Day";
      if (mediaList.length === 0) {
        scenes.push({
          id: slide.slide_id || `scene-day-${slide.day_number}`,
          slideType: "day",
          badge: dayLabel,
          title: slide.title || dayLabel,
          subtitle: slide.travel_date || "",
          locations: Array.isArray(slide.locations) ? slide.locations : [],
          caption: "",
          summary: slide.summary || "",
          thumbnailUrl: null,
          highlights: [],
        });
      } else {
        mediaList.forEach((m, idx) => {
          scenes.push({
            id: `${slide.slide_id || `day-${slide.day_number}`}-${m.memory_id || idx}`,
            slideType: "photo",
            badge: `${dayLabel}${slide.travel_date ? ` • ${slide.travel_date}` : ""}`,
            title: slide.title || dayLabel,
            subtitle: m.filename || "",
            locations: Array.isArray(slide.locations) ? slide.locations : [],
            caption: m.caption || m.ai_description || "",
            summary: idx === 0 ? slide.summary || "" : "",
            thumbnailUrl: m.thumbnail_url || null,
            highlights: [],
          });
        });
      }
    } else if (slide.slide_type === "closing") {
      const hlList = Array.isArray(slide.highlights) ? slide.highlights : [];
      scenes.push({
        id: slide.slide_id || "scene-closing",
        slideType: "closing",
        badge: "Highlights & Closing",
        title: slide.title || `Memories of ${presentation.destination || "the Journey"}`,
        subtitle: slide.subtitle || `${presentation.start_date} to ${presentation.end_date}`,
        locations: [],
        caption: "",
        summary: (closingQuote || slide.quotation || "").trim(),
        thumbnailUrl: hlList[0]?.thumbnail_url || null,
        highlights: hlList.slice(0, 3),
      });
    }
  }
  return scenes;
}

/**
 * Pick the best genuine browser-supported video MIME type.
 * Prefers MP4 (H.264), falling back transparently to WebM if the browser lacks MP4 recording.
 */
export function selectSupportedVideoFormat() {
  if (typeof MediaRecorder === "undefined" || typeof MediaRecorder.isTypeSupported !== "function") {
    return null;
  }
  const candidates = [
    { mimeType: "video/mp4;codecs=avc1.42E01E,mp4a.40.2", extension: "mp4", label: "MP4 (H.264)" },
    { mimeType: "video/mp4;codecs=avc1", extension: "mp4", label: "MP4 (H.264)" },
    { mimeType: "video/mp4", extension: "mp4", label: "MP4" },
    { mimeType: "video/webm;codecs=vp9,opus", extension: "webm", label: "WebM (VP9)" },
    { mimeType: "video/webm;codecs=vp8,opus", extension: "webm", label: "WebM (VP8)" },
    { mimeType: "video/webm", extension: "webm", label: "WebM" },
  ];
  for (const c of candidates) {
    if (MediaRecorder.isTypeSupported(c.mimeType)) {
      return c;
    }
  }
  return null;
}

function wrapText(ctx, text, maxWidth, maxLines = 3) {
  if (!text) return [];
  const words = String(text).trim().split(/\s+/);
  const lines = [];
  let line = "";
  for (const word of words) {
    const candidate = line ? `${line} ${word}` : word;
    if (ctx.measureText(candidate).width <= maxWidth) {
      line = candidate;
    } else {
      if (line) lines.push(line);
      line = word;
      if (lines.length >= maxLines) break;
    }
  }
  if (line && lines.length < maxLines) lines.push(line);
  return lines;
}

function drawCoverImage(ctx, img, x, y, w, h, scale = 1, panX = 0, panY = 0) {
  if (!img || !img.width || !img.height) return;
  const imgRatio = img.width / img.height;
  const boxRatio = w / h;
  let drawW = w;
  let drawH = h;
  if (imgRatio > boxRatio) {
    drawH = h * scale;
    drawW = drawH * imgRatio;
  } else {
    drawW = w * scale;
    drawH = drawW / imgRatio;
  }
  const maxOffsetX = Math.max(0, (drawW - w) / 2);
  const maxOffsetY = Math.max(0, (drawH - h) / 2);
  const offsetX = x + (w - drawW) / 2 + panX * maxOffsetX;
  const offsetY = y + (h - drawH) / 2 + panY * maxOffsetY;
  ctx.drawImage(img, offsetX, offsetY, drawW, drawH);
}

function drawContainImage(ctx, img, x, y, w, h, scale = 1) {
  if (!img || !img.width || !img.height) return;
  const imgRatio = img.width / img.height;
  const boxRatio = w / h;
  let drawW = w;
  let drawH = h;
  if (imgRatio > boxRatio) {
    drawW = w * scale;
    drawH = drawW / imgRatio;
  } else {
    drawH = h * scale;
    drawW = drawH * imgRatio;
  }
  const offsetX = x + (w - drawW) / 2;
  const offsetY = y + (h - drawH) / 2;
  ctx.drawImage(img, offsetX, offsetY, drawW, drawH);
}

/**
 * Render a single scene frame onto a canvas context.
 * `progress` is in [0, 1] across the scene duration.
 */
export function drawSceneFrame(ctx, width, height, scene, image, themeKey, transition, progress = 0) {
  const palette = THEME_PALETTES[themeKey] || THEME_PALETTES.classic;
  const grad = ctx.createLinearGradient(0, 0, width, height);
  grad.addColorStop(0, palette.bgTop);
  grad.addColorStop(1, palette.bgBottom);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, width, height);

  // Subtle fade in/out envelope
  const fadeAlpha =
    transition === "fade" || transition === "crossfade"
      ? progress < 0.14
        ? progress / 0.14
        : progress > 0.86
          ? (1 - progress) / 0.14
          : 1
      : 1;

  // Ken Burns / zoom transform (gentle so entire photograph remains clearly framed)
  let scale = 1.0;
  let panX = 0;
  let panY = 0;
  if (transition === "ken_burns") {
    scale = 1.0 + progress * 0.06;
    panX = -0.25 + progress * 0.5;
    panY = 0.15 - progress * 0.3;
  } else if (transition === "zoom_in") {
    scale = 1.0 + progress * 0.07;
  } else if (transition === "zoom_out") {
    scale = 1.07 - progress * 0.07;
  }

  ctx.save();
  ctx.globalAlpha = Math.max(0, Math.min(1, fadeAlpha));

  const pad = Math.round(Math.min(width, height) * 0.045);
  const titleSize = Math.round(Math.min(width, height) * 0.056);
  const bodySize = Math.round(Math.min(width, height) * 0.026);
  const badgeSize = Math.round(Math.min(width, height) * 0.019);

  // Ambient blurred background matching the photograph so portrait & landscape photos both shine
  if (image && scene.slideType === "photo") {
    ctx.save();
    ctx.filter = "blur(28px) brightness(0.45)";
    drawCoverImage(ctx, image, -40, -40, width + 80, height + 80, 1.12, panX, panY);
    ctx.restore();
    ctx.fillStyle = "rgba(15,23,42,0.28)";
    ctx.fillRect(0, 0, width, height);
  } else if (image && scene.slideType === "closing") {
    ctx.save();
    ctx.globalAlpha = 0.25 * fadeAlpha;
    drawCoverImage(ctx, image, 0, 0, width, height, 1.05, 0, 0);
    ctx.restore();
  }

  if (scene.slideType === "title" || scene.slideType === "closing") {
    ctx.textAlign = "center";
    ctx.fillStyle = palette.accent;
    ctx.font = `800 ${badgeSize}px "Plus Jakarta Sans", sans-serif`;
    ctx.fillText((scene.badge || "").toUpperCase(), width / 2, height * 0.36);

    ctx.fillStyle = palette.text;
    ctx.font = `800 ${titleSize}px "Plus Jakarta Sans", sans-serif`;
    const titleLines = wrapText(ctx, scene.title, width - pad * 2.5, 2);
    titleLines.forEach((ln, i) => {
      ctx.fillText(ln, width / 2, height * 0.46 + i * (titleSize * 1.18));
    });

    ctx.fillStyle = palette.subtext;
    ctx.font = `600 ${bodySize}px "Plus Jakarta Sans", sans-serif`;
    ctx.fillText(scene.subtitle || "", width / 2, height * 0.62);

    if (scene.summary) {
      ctx.fillStyle = palette.accent;
      ctx.font = `italic 600 ${Math.round(bodySize * 1.1)}px "Plus Jakarta Sans", sans-serif`;
      const qLines = wrapText(ctx, `"${scene.summary}"`, width - pad * 3, 2);
      qLines.forEach((ln, i) => {
        ctx.fillText(ln, width / 2, height * 0.72 + i * (bodySize * 1.45));
      });
    }
  } else {
    // Compact top header bar: Day badge + Title + Verified Location
    ctx.textAlign = "left";
    ctx.font = `800 ${badgeSize}px "Plus Jakarta Sans", sans-serif`;
    const badgeText = (scene.badge || "").toUpperCase();
    const badgeW = ctx.measureText(badgeText).width + 32;
    const badgeH = badgeSize + 18;
    ctx.fillStyle = palette.badgeBg;
    ctx.fillRect(pad, pad, badgeW, badgeH);
    ctx.fillStyle = palette.accent;
    ctx.fillText(badgeText, pad + 16, pad + badgeSize + 4);

    const headerTitleX = pad + badgeW + 20;
    ctx.fillStyle = palette.text;
    ctx.font = `800 ${Math.round(titleSize * 0.56)}px "Plus Jakarta Sans", sans-serif`;
    ctx.fillText(scene.title || "", headerTitleX, pad + badgeSize + 6);

    if (scene.locations && scene.locations.length > 0) {
      ctx.textAlign = "right";
      ctx.font = `700 ${Math.round(badgeSize * 0.98)}px "Plus Jakarta Sans", sans-serif`;
      ctx.fillStyle = palette.accent;
      ctx.fillText(scene.locations.join(" • "), width - pad, pad + badgeSize + 4);
      ctx.textAlign = "left";
    }

    // Large central photograph frame preserving FULL original image (no unwanted cropping)
    const contentText = scene.caption || scene.summary || "";
    const footerH = contentText ? Math.round(height * 0.16) : Math.round(height * 0.05);
    const photoTop = pad + badgeH + Math.round(pad * 0.55);
    const photoH = Math.max(120, height - photoTop - footerH - pad);
    const photoW = width - pad * 2;

    if (image) {
      ctx.save();
      ctx.shadowColor = "rgba(0,0,0,0.45)";
      ctx.shadowBlur = 24;
      drawContainImage(ctx, image, pad, photoTop, photoW, photoH, scale);
      ctx.restore();
    }

    // Clean bottom caption/summary strip
    if (contentText) {
      const stripY = height - footerH - pad * 0.3;
      ctx.fillStyle = "rgba(15,23,42,0.58)";
      ctx.fillRect(pad, stripY, width - pad * 2, footerH);
      ctx.textAlign = "center";
      ctx.font = `600 ${bodySize}px "Plus Jakarta Sans", sans-serif`;
      ctx.fillStyle = palette.text;
      const lines = wrapText(ctx, contentText, width - pad * 3.2, 2);
      const lineGap = Math.round(bodySize * 1.35);
      const textStartY = stripY + (footerH - (lines.length - 1) * lineGap) / 2 + bodySize * 0.32;
      lines.forEach((ln, i) => {
        ctx.fillText(ln, width / 2, textStartY + i * lineGap);
      });
    }
  }

  ctx.restore();
}

function loadImageFromBlobUrl(url) {
  return new Promise((resolve) => {
    if (!url) {
      resolve(null);
      return;
    }
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = url;
  });
}

/**
 * Render and record a genuine playable video file from scenes using Canvas + MediaRecorder.
 */
export async function exportPresentationVideo({
  scenes,
  fetchImageBlobUrl,
  theme = "classic",
  transition = "ken_burns",
  slideDurationSec = 4,
  aspectRatio = "16:9",
  audioFile = null,
  audioVolume = 0.7,
  muted = false,
  onProgress,
}) {
  const format = selectSupportedVideoFormat();
  if (!format) {
    throw new Error("Video recording is not supported in this browser. Try Chrome, Edge, or Safari.");
  }
  if (!scenes || scenes.length === 0) {
    throw new Error("No slides available to export.");
  }

  const { width, height } = getAspectDimensions(aspectRatio);
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    throw new Error("Unable to initialize video rendering canvas.");
  }

  // Preload authenticated images cleanly
  const loadedImages = new Map();
  const createdBlobUrls = [];
  for (let i = 0; i < scenes.length; i += 1) {
    const s = scenes[i];
    if (s.thumbnailUrl && !loadedImages.has(s.thumbnailUrl)) {
      const url = await fetchImageBlobUrl(s.thumbnailUrl).catch(() => null);
      if (url) {
        createdBlobUrls.push(url);
        const img = await loadImageFromBlobUrl(url);
        loadedImages.set(s.thumbnailUrl, img);
      } else {
        loadedImages.set(s.thumbnailUrl, null);
      }
    }
    if (onProgress) onProgress(Math.round(((i + 1) / scenes.length) * 15), "Preparing photographs...");
  }

  const fps = 30;
  const stream = canvas.captureStream(fps);
  let audioCtx = null;
  let audioSource = null;

  try {
    if (audioFile && !muted && typeof AudioContext !== "undefined") {
      audioCtx = new AudioContext();
      const arrayBuf = await audioFile.arrayBuffer();
      const decoded = await audioCtx.decodeAudioData(arrayBuf);
      const dest = audioCtx.createMediaStreamDestination();
      const gain = audioCtx.createGain();
      gain.gain.value = Math.max(0, Math.min(1, audioVolume));
      audioSource = audioCtx.createBufferSource();
      audioSource.buffer = decoded;
      audioSource.loop = true;
      audioSource.connect(gain);
      gain.connect(dest);
      dest.stream.getAudioTracks().forEach((t) => stream.addTrack(t));
    }

    const recorder = new MediaRecorder(stream, {
      mimeType: format.mimeType,
      videoBitsPerSecond: 6_000_000,
    });
    const chunks = [];
    recorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) chunks.push(ev.data);
    };

    const stopped = new Promise((resolve, reject) => {
      recorder.onstop = () => resolve(new Blob(chunks, { type: format.mimeType }));
      recorder.onerror = (ev) => reject(ev.error || new Error("Video encoding failed."));
    });

    const totalMs = scenes.length * slideDurationSec * 1000;
    const startTime = performance.now();
    recorder.start(250);
    if (audioSource) audioSource.start(0);

    await new Promise((resolve) => {
      function tick() {
        const elapsed = performance.now() - startTime;
        if (elapsed >= totalMs) {
          resolve();
          return;
        }
        const sceneFloat = elapsed / (slideDurationSec * 1000);
        const idx = Math.min(scenes.length - 1, Math.floor(sceneFloat));
        const sceneProgress = sceneFloat - idx;
        const activeScene = scenes[idx];
        const img = activeScene.thumbnailUrl ? loadedImages.get(activeScene.thumbnailUrl) : null;
        drawSceneFrame(ctx, width, height, activeScene, img, theme, transition, sceneProgress);
        if (onProgress) {
          const pct = Math.min(99, 15 + Math.round((elapsed / totalMs) * 84));
          onProgress(pct, `Rendering scene ${idx + 1} of ${scenes.length}...`);
        }
        requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    });

    if (audioSource) {
      try {
        audioSource.stop();
      } catch {
        // Ignore stop errors
      }
    }
    recorder.stop();
    const blob = await stopped;
    if (onProgress) onProgress(100, "Video ready to download.");
    return {
      blob,
      mimeType: format.mimeType,
      extension: format.extension,
      label: format.label,
    };
  } finally {
    if (audioCtx) {
      audioCtx.close().catch(() => {});
    }
    createdBlobUrls.forEach((url) => URL.revokeObjectURL(url));
  }
}
