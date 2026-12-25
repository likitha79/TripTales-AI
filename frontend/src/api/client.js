const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");

export const SESSION_FLAG_KEY = "triptales_has_session";
export const LEGACY_TOKEN_KEY = "triptales_token";

// In-memory short-lived access token (refresh token lives exclusively in HttpOnly cookie).
let activeAccessToken = "";
let refreshPromise = null;
let sessionExpiryNotified = false;

let authHandlers = {
  onTokenRefreshed: null,
  onSessionExpired: null,
};

export function configureAuthHandlers(handlers = {}) {
  authHandlers = {
    onTokenRefreshed: handlers.onTokenRefreshed || null,
    onSessionExpired: handlers.onSessionExpired || null,
  };
}

export function setAccessToken(token) {
  activeAccessToken = token || "";
  if (token) {
    sessionExpiryNotified = false;
  }
}

export function getAccessToken() {
  return activeAccessToken;
}

export function hasStoredSessionHint() {
  try {
    return (
      localStorage.getItem(SESSION_FLAG_KEY) === "1" ||
      Boolean(localStorage.getItem(LEGACY_TOKEN_KEY))
    );
  } catch {
    return false;
  }
}

export function markSessionActive() {
  try {
    localStorage.setItem(SESSION_FLAG_KEY, "1");
    // Never persist refresh tokens; remove legacy plaintext access token key too.
    localStorage.removeItem(LEGACY_TOKEN_KEY);
  } catch {
    // Ignore storage errors (e.g., private mode)
  }
}

export function clearAuthSession() {
  activeAccessToken = "";
  try {
    localStorage.removeItem(SESSION_FLAG_KEY);
    localStorage.removeItem(LEGACY_TOKEN_KEY);
  } catch {
    // Ignore storage errors
  }
}

function notifySessionExpiredOnce(message = "Your session has expired. Please sign in again.") {
  clearAuthSession();
  if (!sessionExpiryNotified) {
    sessionExpiryNotified = true;
    if (typeof authHandlers.onSessionExpired === "function") {
      authHandlers.onSessionExpired(message);
    }
  }
}

function buildHeaders(token, extra = {}) {
  const headers = { ...extra };
  const resolvedToken = activeAccessToken || token;
  if (resolvedToken) {
    headers.Authorization = `Bearer ${resolvedToken}`;
  }
  return headers;
}

function createAuthError(message, status) {
  const error = new Error(message);
  error.status = status;
  error.isAuthError = status === 401 || status === 403;
  return error;
}

/**
 * Refresh the short-lived access token using the HttpOnly refresh cookie.
 * Simultaneous callers share a single in-flight promise to avoid refresh races.
 * Throws error.isAuthError === true ONLY when the refresh token is missing/invalid/expired/revoked (401/403).
 * Network errors and 5xx responses reject without clearing the user's session.
 */
export async function refreshAccessToken() {
  if (refreshPromise) {
    return refreshPromise;
  }

  refreshPromise = (async () => {
    const resp = await fetch(`${API_BASE_URL}/api/auth/refresh`, {
      method: "POST",
      credentials: "include",
    });

    if (!resp.ok) {
      const data = await resp.json().catch(() => ({}));
      const message =
        data.detail || data.message || `Session refresh failed (${resp.status})`;
      throw createAuthError(message, resp.status);
    }

    const data = await resp.json();
    if (!data?.access_token) {
      throw createAuthError("Invalid refresh response.", 500);
    }

    setAccessToken(data.access_token);
    markSessionActive();
    if (typeof authHandlers.onTokenRefreshed === "function") {
      authHandlers.onTokenRefreshed(data.access_token, data.user || null);
    }
    return data;
  })().finally(() => {
    refreshPromise = null;
  });

  return refreshPromise;
}

/**
 * Centralized fetch wrapper for authenticated API requests.
 * On HTTP 401, automatically refreshes once via the shared refresh promise and retries.
 * Never logs the user out for ordinary network or 5xx server errors.
 */
async function apiFetch(url, options = {}, token = "", { skipAuthRefresh = false } = {}) {
  const requestOptions = {
    ...options,
    headers: buildHeaders(token, options.headers || {}),
  };

  let resp = await fetch(url, requestOptions);

  if (resp.status !== 401 || skipAuthRefresh) {
    return resp;
  }

  let refreshed;
  try {
    refreshed = await refreshAccessToken();
  } catch (refreshErr) {
    // Only clear session & redirect to Login when the refresh token itself is invalid/expired/revoked.
    if (refreshErr?.status === 401 || refreshErr?.status === 403) {
      notifySessionExpiredOnce("Your session has expired. Please sign in again.");
      throw createAuthError("Your session has expired. Please sign in again.", 401);
    }
    // Network error or 5xx error during refresh: preserve session and surface the error.
    throw refreshErr;
  }

  const retryHeaders = {
    ...(options.headers || {}),
    Authorization: `Bearer ${refreshed.access_token}`,
  };
  resp = await fetch(url, { ...options, headers: retryHeaders });
  return resp;
}

async function handleResponse(response) {
  if (response.status === 204) {
    return null;
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    let message = data.detail || data.message || `Request failed (${response.status})`;
    if (Array.isArray(data.errors) && data.errors.length > 0) {
      const details = data.errors
        .map((err) => {
          const field = Array.isArray(err.loc)
            ? err.loc.filter((part) => part !== "body").join(".")
            : "";
          return field ? `${field}: ${err.msg}` : err.msg;
        })
        .filter(Boolean)
        .join("; ");
      if (details) {
        message = details;
      }
    }
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return data;
}

async function downloadAuthenticatedFile(token, url, fallbackFilename, errorPrefix) {
  const resp = await apiFetch(url, {}, token);
  if (!resp.ok) {
    const data = await resp.json().catch(() => ({}));
    throw new Error(data.detail || `${errorPrefix} (${resp.status})`);
  }
  const blob = await resp.blob();
  const disposition = resp.headers.get("content-disposition") || "";
  const match = disposition.match(/filename="?([^"]+)"?/i);
  const filename = (match && match[1]) || fallbackFilename;
  const blobUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = blobUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(blobUrl);
}

// --- Authentication ---

export async function registerUser(fullName, email, password) {
  const resp = await fetch(`${API_BASE_URL}/api/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ full_name: fullName, email, password }),
  });
  return handleResponse(resp);
}

export async function loginUser(email, password) {
  const resp = await fetch(`${API_BASE_URL}/api/auth/login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  const data = await handleResponse(resp);
  if (data?.access_token) {
    setAccessToken(data.access_token);
    markSessionActive();
  }
  return data;
}

export async function logoutUser() {
  try {
    await fetch(`${API_BASE_URL}/api/auth/logout`, {
      method: "POST",
      credentials: "include",
    });
  } catch {
    // Always clear local session state even if the network request fails.
  } finally {
    clearAuthSession();
    sessionExpiryNotified = false;
  }
}

export async function fetchCurrentUser(token) {
  const resp = await apiFetch(`${API_BASE_URL}/api/auth/me`, {}, token);
  return handleResponse(resp);
}

// --- Trips ---

export async function fetchTrips(token) {
  const resp = await apiFetch(`${API_BASE_URL}/api/trips`, {}, token);
  return handleResponse(resp);
}

export async function createTrip(token, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function updateTrip(token, tripId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function deleteTrip(token, tripId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}`,
    { method: "DELETE" },
    token
  );
  return handleResponse(resp);
}

// --- Memories & Media ---

export async function fetchMemories(token, tripId, memoryType = "") {
  const query = memoryType ? `?memory_type=${encodeURIComponent(memoryType)}` : "";
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/memories${query}`,
    {},
    token
  );
  return handleResponse(resp);
}

export async function uploadPhotos(token, tripId, files, tripDay = null, captions = []) {
  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }
  if (tripDay?.dayNumber != null) {
    formData.append("trip_day_number", String(tripDay.dayNumber));
  }
  if (tripDay?.date) {
    formData.append("trip_day_date", tripDay.date);
  }
  for (const cap of captions) {
    formData.append("captions", cap);
  }
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/memories/photos`,
    {
      method: "POST",
      body: formData,
    },
    token
  );
  return handleResponse(resp);
}

export async function uploadVideo(token, tripId, file, tripDay = null, caption = "") {
  const formData = new FormData();
  formData.append("file", file);
  if (tripDay?.dayNumber != null) {
    formData.append("trip_day_number", String(tripDay.dayNumber));
  }
  if (tripDay?.date) {
    formData.append("trip_day_date", tripDay.date);
  }
  if (caption) {
    formData.append("caption", caption);
  }
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/memories/videos`,
    {
      method: "POST",
      body: formData,
    },
    token
  );
  return handleResponse(resp);
}

export async function createNote(token, tripId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/memories/notes`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function updateMemoryNote(token, tripId, memoryId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/memories/${memoryId}/note`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function deleteMemory(token, tripId, memoryId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/memories/${memoryId}`,
    { method: "DELETE" },
    token
  );
  return handleResponse(resp);
}

export async function fetchAuthenticatedMediaBlobUrl(token, relativeUrl) {
  if (!relativeUrl || (!token && !activeAccessToken)) return null;
  const fullUrl = relativeUrl.startsWith("http") ? relativeUrl : `${API_BASE_URL}${relativeUrl}`;
  const resp = await apiFetch(fullUrl, {}, token);
  if (!resp.ok) return null;
  const blob = await resp.blob();
  return URL.createObjectURL(blob);
}

// --- AI Image Analysis ---

export async function analyzeMemory(token, memoryId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/memories/${memoryId}/analyze`,
    { method: "POST" },
    token
  );
  return handleResponse(resp);
}

export async function fetchMemoryAnalysis(token, memoryId) {
  const resp = await apiFetch(`${API_BASE_URL}/api/memories/${memoryId}/analysis`, {}, token);
  return handleResponse(resp);
}

// --- Organization, Timeline & Albums ---

export async function organizeTrip(token, tripId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/organize`,
    { method: "POST" },
    token
  );
  return handleResponse(resp);
}

export async function fetchOrganization(token, tripId) {
  const resp = await apiFetch(`${API_BASE_URL}/api/trips/${tripId}/organization`, {}, token);
  return handleResponse(resp);
}

export async function fetchTimeline(token, tripId) {
  const resp = await apiFetch(`${API_BASE_URL}/api/trips/${tripId}/timeline`, {}, token);
  return handleResponse(resp);
}

export async function fetchAlbums(token, tripId) {
  const resp = await apiFetch(`${API_BASE_URL}/api/trips/${tripId}/albums`, {}, token);
  return handleResponse(resp);
}

export async function fetchDuplicates(token, tripId) {
  const resp = await apiFetch(`${API_BASE_URL}/api/trips/${tripId}/duplicates`, {}, token);
  return handleResponse(resp);
}

// --- Smart Highlights ---

export async function generateHighlights(token, tripId, countPerDay = 3) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/highlights/generate?count_per_day=${countPerDay}`,
    { method: "POST" },
    token
  );
  return handleResponse(resp);
}

export async function fetchHighlights(token, tripId) {
  const resp = await apiFetch(`${API_BASE_URL}/api/trips/${tripId}/highlights`, {}, token);
  return handleResponse(resp);
}

export async function acceptHighlight(token, tripId, memoryId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/highlights/${memoryId}/accept`,
    { method: "POST" },
    token
  );
  return handleResponse(resp);
}

export async function rejectHighlight(token, tripId, memoryId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/highlights/${memoryId}/reject`,
    { method: "POST" },
    token
  );
  return handleResponse(resp);
}

export async function replaceHighlight(token, tripId, dayNumber, oldMemoryId, newMemoryId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/highlights/${dayNumber}/replace`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ old_memory_id: oldMemoryId, new_memory_id: newMemoryId }),
    },
    token
  );
  return handleResponse(resp);
}

// --- Interactive Travel Map ---

export async function fetchTripMap(token, tripId, filters = {}) {
  const params = new URLSearchParams();
  if (filters.start_date) params.set("start_date", filters.start_date);
  if (filters.end_date) params.set("end_date", filters.end_date);
  if (filters.activity) params.set("activity", filters.activity);
  if (filters.location_source) params.set("location_source", filters.location_source);
  const query = params.toString();
  const url = `${API_BASE_URL}/api/trips/${tripId}/map${query ? `?${query}` : ""}`;
  const resp = await apiFetch(url, {}, token);
  return handleResponse(resp);
}

export async function saveManualLocation(token, tripId, memoryId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/memories/${memoryId}/location`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function deleteManualLocation(token, tripId, memoryId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/memories/${memoryId}/location`,
    { method: "DELETE" },
    token
  );
  return handleResponse(resp);
}

// --- Generative AI Travel Storytelling ---

export async function generateStory(token, tripId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/generate`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function fetchStories(token, tripId) {
  const resp = await apiFetch(`${API_BASE_URL}/api/trips/${tripId}/stories`, {}, token);
  return handleResponse(resp);
}

export async function regenerateStory(token, tripId, storyId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/${storyId}/regenerate`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function editStory(token, tripId, storyId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/${storyId}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function selectStoryVersion(token, tripId, storyId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/${storyId}/select`,
    { method: "POST" },
    token
  );
  return handleResponse(resp);
}

export async function deleteStoryVersion(token, tripId, storyId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/${storyId}`,
    { method: "DELETE" },
    token
  );
  return handleResponse(resp);
}

export async function generateDailySummaries(token, tripId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/daily-summaries`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function generatePhotoCaptions(token, tripId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/captions`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function fetchCreativeKit(token, tripId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/creative-kit`,
    {},
    token
  );
  return handleResponse(resp);
}

export async function generateCreativeKit(token, tripId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/creative-kit`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function updateCreativeKit(token, tripId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/creative-kit`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

// --- Photo-Based Social Media Studio ---

export async function generatePhotoSocialContent(token, tripId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/social-studio/generate`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function fetchSavedSocialPosts(token, tripId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/social-posts`,
    {},
    token
  );
  return handleResponse(resp);
}

export async function saveSocialPost(token, tripId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/social-posts`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function updateSavedSocialPost(token, tripId, postId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/social-posts/${postId}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function deleteSavedSocialPost(token, tripId, postId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/stories/social-posts/${postId}`,
    { method: "DELETE" },
    token
  );
  return handleResponse(resp);
}

// --- Travel Memory Presentation & Posters ---

export async function fetchPresentation(token, tripId) {
  const resp = await apiFetch(`${API_BASE_URL}/api/trips/${tripId}/presentation`, {}, token);
  return handleResponse(resp);
}

export async function updatePresentation(token, tripId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/presentation`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function downloadPresentationPdf(token, tripId, fallbackFilename = "presentation.pdf") {
  return downloadAuthenticatedFile(
    token,
    `${API_BASE_URL}/api/trips/${tripId}/presentation/export/pdf`,
    fallbackFilename,
    "Failed to export presentation"
  );
}

// --- Digital Travel Journals & PDF Export ---

export async function createJournal(token, tripId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/journals`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function fetchJournals(token, tripId) {
  const resp = await apiFetch(`${API_BASE_URL}/api/trips/${tripId}/journals`, {}, token);
  return handleResponse(resp);
}

export async function fetchJournalPreview(token, tripId, journalId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/journals/${journalId}/preview`,
    {},
    token
  );
  return handleResponse(resp);
}

export async function updateJournal(token, tripId, journalId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/journals/${journalId}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function addJournalPhoto(token, tripId, journalId, payload) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/journals/${journalId}/photos`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function removeJournalPhoto(token, tripId, journalId, memoryId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/journals/${journalId}/photos/${memoryId}`,
    { method: "DELETE" },
    token
  );
  return handleResponse(resp);
}

export async function deleteJournal(token, tripId, journalId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/journals/${journalId}`,
    { method: "DELETE" },
    token
  );
  return handleResponse(resp);
}

export async function downloadJournalPdf(token, tripId, journalId, fallbackFilename = "travel_journal.pdf") {
  return downloadAuthenticatedFile(
    token,
    `${API_BASE_URL}/api/trips/${tripId}/journals/${journalId}/export/pdf`,
    fallbackFilename,
    "Failed to export PDF"
  );
}

// --- HuggingFace Embeddings & FAISS Semantic Search ---

export async function fetchEmbeddingStatus(token, tripId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/embeddings/status`,
    {},
    token
  );
  return handleResponse(resp);
}

export async function indexTripEmbeddings(token, tripId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/embeddings/index`,
    { method: "POST" },
    token
  );
  return handleResponse(resp);
}

export async function rebuildTripEmbeddings(token, tripId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/embeddings/rebuild`,
    { method: "POST" },
    token
  );
  return handleResponse(resp);
}

export async function searchTripMemories(token, tripId, query, topK = 5) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/embeddings/search`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, top_k: topK }),
    },
    token
  );
  return handleResponse(resp);
}

// --- People Albums (Local Face Detection & Clustering) ---

export async function fetchPeopleOverview(token, tripId) {
  const resp = await apiFetch(`${API_BASE_URL}/api/trips/${tripId}/people`, {}, token);
  return handleResponse(resp);
}

export async function scanPeopleAlbums(token, tripId, rescan = false) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/people/scan`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rescan }),
    },
    token
  );
  return handleResponse(resp);
}

export async function fetchPersonAlbumDetail(token, tripId, groupId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/people/${groupId}`,
    {},
    token
  );
  return handleResponse(resp);
}

export async function renamePersonAlbum(token, tripId, groupId, name) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/people/${groupId}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    },
    token
  );
  return handleResponse(resp);
}

export async function mergePeopleAlbums(token, tripId, sourceGroupId, targetGroupId) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/people/merge`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        source_group_id: sourceGroupId,
        target_group_id: targetGroupId,
      }),
    },
    token
  );
  return handleResponse(resp);
}

export async function separatePersonFace(token, tripId, faceId, payload = {}) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/people/faces/${faceId}/separate`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    token
  );
  return handleResponse(resp);
}

export async function excludePersonFace(token, tripId, faceId, excludeEntirePhoto = false) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/people/faces/${faceId}/exclude`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ exclude_entire_photo: excludeEntirePhoto }),
    },
    token
  );
  return handleResponse(resp);
}

export async function setPeoplePrivacy(token, tripId, enabled) {
  const resp = await apiFetch(
    `${API_BASE_URL}/api/trips/${tripId}/people/privacy`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled }),
    },
    token
  );
  return handleResponse(resp);
}
