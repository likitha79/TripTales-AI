import React, { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft,
  Edit3,
  GitMerge,
  RefreshCw,
  Shield,
  ShieldOff,
  UserCheck,
  UserMinus,
  UserPlus,
  Users,
} from "lucide-react";
import {
  excludePersonFace,
  fetchPeopleOverview,
  fetchPersonAlbumDetail,
  mergePeopleAlbums,
  renamePersonAlbum,
  scanPeopleAlbums,
  separatePersonFace,
  setPeoplePrivacy,
} from "../api/client.js";
import AuthenticatedThumbnail from "./AuthenticatedThumbnail.jsx";

export default function PeopleAlbumsSection({ token, selectedTrip }) {
  const [overview, setOverview] = useState(null);
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [renameValue, setRenameValue] = useState("");
  const [isRenaming, setIsRenaming] = useState(false);
  const [mergeTargetId, setMergeTargetId] = useState("");
  const [assignTargets, setAssignTargets] = useState({});

  const loadOverview = useCallback(async () => {
    if (!token || !selectedTrip) return;
    setLoading(true);
    setError("");
    try {
      const res = await fetchPeopleOverview(token, selectedTrip.id);
      setOverview(res);
    } catch (err) {
      setError(err.message || "Failed to load People albums.");
    } finally {
      setLoading(false);
    }
  }, [token, selectedTrip]);

  useEffect(() => {
    setDetail(null);
    loadOverview();
  }, [loadOverview]);

  async function handleScan(rescan = false) {
    if (!selectedTrip) return;
    setScanning(true);
    setError("");
    setNotice("");
    try {
      const res = await scanPeopleAlbums(token, selectedTrip.id, rescan);
      setOverview(res);
      setNotice(
        res.groups.length > 0
          ? `Found ${res.groups.length} ${res.groups.length === 1 ? "person" : "people"} across ${res.total_photos_scanned} photos.`
          : "Face scan completed."
      );
    } catch (err) {
      setError(err.message || "Failed to scan faces.");
    } finally {
      setScanning(false);
    }
  }

  async function openPersonAlbum(groupId) {
    if (!selectedTrip) return;
    setWorking(true);
    setError("");
    try {
      const res = await fetchPersonAlbumDetail(token, selectedTrip.id, groupId);
      setDetail(res);
      setRenameValue(res.group.name);
      setIsRenaming(false);
      setMergeTargetId("");
    } catch (err) {
      setError(err.message || "Failed to open Person album.");
    } finally {
      setWorking(false);
    }
  }

  async function handleRename(e) {
    e.preventDefault();
    if (!detail || !renameValue.trim()) return;
    setWorking(true);
    setError("");
    try {
      const updated = await renamePersonAlbum(
        token,
        selectedTrip.id,
        detail.group.id,
        renameValue.trim()
      );
      setDetail((prev) => (prev ? { ...prev, group: updated } : prev));
      setIsRenaming(false);
      setNotice(`Renamed to "${updated.name}".`);
      await loadOverview();
    } catch (err) {
      setError(err.message || "Failed to rename person.");
    } finally {
      setWorking(false);
    }
  }

  async function handleMerge() {
    if (!detail || !mergeTargetId) return;
    setWorking(true);
    setError("");
    try {
      const merged = await mergePeopleAlbums(
        token,
        selectedTrip.id,
        detail.group.id,
        mergeTargetId
      );
      setNotice(`Merged into "${merged.name}".`);
      await loadOverview();
      await openPersonAlbum(merged.id);
    } catch (err) {
      setError(err.message || "Failed to merge people albums.");
    } finally {
      setWorking(false);
    }
  }

  async function handleSeparateFace(faceId, targetGroupId = null) {
    setWorking(true);
    setError("");
    try {
      const createdOrTarget = await separatePersonFace(
        token,
        selectedTrip.id,
        faceId,
        targetGroupId ? { target_group_id: targetGroupId } : {}
      );
      setNotice(`Moved face to "${createdOrTarget.name}".`);
      await loadOverview();
      if (detail) {
        try {
          const refreshed = await fetchPersonAlbumDetail(
            token,
            selectedTrip.id,
            detail.group.id
          );
          setDetail(refreshed);
        } catch {
          setDetail(null);
        }
      }
    } catch (err) {
      setError(err.message || "Failed to separate face.");
    } finally {
      setWorking(false);
    }
  }

  async function handleExcludeFace(faceId, excludeEntirePhoto = false) {
    setWorking(true);
    setError("");
    try {
      const res = await excludePersonFace(
        token,
        selectedTrip.id,
        faceId,
        excludeEntirePhoto
      );
      setOverview(res);
      setNotice(excludeEntirePhoto ? "Photo excluded from People albums." : "Face excluded.");
      if (detail) {
        try {
          const refreshed = await fetchPersonAlbumDetail(
            token,
            selectedTrip.id,
            detail.group.id
          );
          setDetail(refreshed);
        } catch {
          setDetail(null);
        }
      }
    } catch (err) {
      setError(err.message || "Failed to exclude face.");
    } finally {
      setWorking(false);
    }
  }

  async function handleTogglePrivacy(nextEnabled) {
    if (!selectedTrip) return;
    if (
      !nextEnabled &&
      typeof window !== "undefined" &&
      !window.confirm(
        "Disable People grouping for this trip? This will permanently delete all detected face crops and person groups for this trip."
      )
    ) {
      return;
    }
    setWorking(true);
    setError("");
    setNotice("");
    try {
      const res = await setPeoplePrivacy(token, selectedTrip.id, nextEnabled);
      setOverview(res);
      setDetail(null);
      setNotice(
        nextEnabled
          ? "People grouping enabled for this trip."
          : "People grouping disabled and face data deleted."
      );
    } catch (err) {
      setError(err.message || "Failed to update People grouping privacy setting.");
    } finally {
      setWorking(false);
    }
  }

  if (!selectedTrip) {
    return null;
  }

  const groups = overview?.groups || [];
  const ungrouped = overview?.ungrouped_faces || [];
  const enabled = overview?.enabled ?? true;

  return (
    <section className="bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#0D9488]/20 shadow-md space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-2xl bg-[#ECFDF5] text-[#0D9488]">
            <Users className="h-6 w-6" />
          </div>
          <div>
            <h3 className="text-[24px] font-extrabold text-[#172554]">
              People Albums — {selectedTrip.title}
            </h3>
            <p className="text-[14px] font-medium text-[#172554]/70">
              Automatically group recurring faces locally on-device. Scoped to this trip only.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {enabled ? (
            <>
              <button
                type="button"
                disabled={scanning || working}
                onClick={() => handleScan(false)}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-2xl bg-[#0D9488] text-white text-[14px] font-bold hover:bg-[#0F766E] disabled:opacity-50 shadow-sm cursor-pointer"
              >
                <RefreshCw className={`h-4 w-4 ${scanning ? "animate-spin" : ""}`} />
                {scanning ? "Scanning Faces..." : "Scan People"}
              </button>
              <button
                type="button"
                disabled={working || scanning}
                onClick={() => handleTogglePrivacy(false)}
                className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-2xl border-2 border-[#FF6B6B]/35 text-[#BE123C] text-[13px] font-bold hover:bg-[#FFF1F2] disabled:opacity-50 cursor-pointer"
              >
                <ShieldOff className="h-4 w-4" />
                Disable &amp; Delete Face Data
              </button>
            </>
          ) : (
            <button
              type="button"
              disabled={working}
              onClick={() => handleTogglePrivacy(true)}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-2xl bg-[#172554] text-white text-[14px] font-bold hover:bg-[#0F172A] disabled:opacity-50 cursor-pointer"
            >
              <Shield className="h-4 w-4" />
              Enable People Grouping
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="p-3.5 rounded-2xl bg-[#FFF1F2] border border-[#FF6B6B]/40 text-[#BE123C] text-[14px] font-bold">
          {error}
        </div>
      )}
      {notice && (
        <div className="p-3.5 rounded-2xl bg-[#ECFDF5] border border-[#0D9488]/30 text-[#172554] text-[14px] font-bold">
          {notice}
        </div>
      )}

      {!enabled ? (
        <p className="text-[15px] font-medium text-[#172554]/70 bg-[#FFF8EE] p-5 rounded-2xl">
          People grouping is disabled for this trip. All face embeddings and crops have been removed.
        </p>
      ) : loading ? (
        <p className="text-[15px] font-medium text-[#172554]/65">Loading People albums...</p>
      ) : detail ? (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#172554]/10 pb-4">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setDetail(null)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border-2 border-[#172554]/15 text-[#172554] text-[14px] font-bold hover:bg-[#FFF8EE] cursor-pointer"
              >
                <ArrowLeft className="h-4 w-4" />
                All People
              </button>
              {detail.group.thumbnail_url && (
                <AuthenticatedThumbnail
                  token={token}
                  thumbnailUrl={detail.group.thumbnail_url}
                  alt={detail.group.name}
                  className="h-12 w-12 rounded-full object-cover border-2 border-[#0D9488]"
                />
              )}
              {isRenaming ? (
                <form onSubmit={handleRename} className="flex items-center gap-2">
                  <input
                    type="text"
                    value={renameValue}
                    onChange={(e) => setRenameValue(e.target.value)}
                    aria-label="Person name"
                    className="border-2 border-[#0D9488] rounded-xl px-3 py-1.5 text-[15px] font-bold text-[#172554]"
                  />
                  <button
                    type="submit"
                    disabled={working}
                    className="px-3.5 py-1.5 rounded-xl bg-[#0D9488] text-white text-[13px] font-bold cursor-pointer"
                  >
                    Save
                  </button>
                </form>
              ) : (
                <div className="flex items-center gap-2">
                  <h4 className="text-[20px] font-extrabold text-[#172554]">
                    {detail.group.name}
                  </h4>
                  <button
                    type="button"
                    onClick={() => setIsRenaming(true)}
                    aria-label="Rename person"
                    className="p-1.5 rounded-lg text-[#0D9488] hover:bg-[#ECFDF5] cursor-pointer"
                  >
                    <Edit3 className="h-4 w-4" />
                  </button>
                </div>
              )}
            </div>

            {groups.filter((g) => g.id !== detail.group.id).length > 0 && (
              <div className="flex items-center gap-2">
                <select
                  aria-label="Merge into person"
                  value={mergeTargetId}
                  onChange={(e) => setMergeTargetId(e.target.value)}
                  className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3 py-2 text-[13px] font-bold text-[#172554]"
                >
                  <option value="">Merge with...</option>
                  {groups
                    .filter((g) => g.id !== detail.group.id)
                    .map((g) => (
                      <option key={g.id} value={g.id}>
                        {g.name} ({g.photo_count})
                      </option>
                    ))}
                </select>
                <button
                  type="button"
                  disabled={!mergeTargetId || working}
                  onClick={handleMerge}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border-2 border-[#8B5CF6] text-[#8B5CF6] text-[13px] font-bold hover:bg-[#8B5CF6] hover:text-white disabled:opacity-45 cursor-pointer"
                >
                  <GitMerge className="h-4 w-4" />
                  Merge
                </button>
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
            {detail.photos.map((photo) => {
              const photoFaces = detail.faces.filter((f) => f.memory_id === photo.id);
              const primaryFace = photoFaces[0];
              return (
                <div
                  key={photo.id}
                  className="rounded-2xl border-2 border-[#172554]/10 bg-[#FFF8EE]/50 overflow-hidden flex flex-col justify-between"
                >
                  <AuthenticatedThumbnail
                    token={token}
                    thumbnailUrl={photo.media_url}
                    alt={photo.caption || photo.original_filename || detail.group.name}
                    className="w-full h-56 object-cover"
                  />
                  <div className="p-4 space-y-2.5">
                    <p className="text-[14px] font-bold text-[#172554] line-clamp-2">
                      {photo.caption || photo.original_filename || "Trip Photo"}
                    </p>
                    {primaryFace && (
                      <div className="flex flex-wrap gap-2 pt-1">
                        <button
                          type="button"
                          disabled={working}
                          onClick={() => handleSeparateFace(primaryFace.id)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-white border border-[#172554]/15 text-[#172554] text-[12px] font-bold hover:border-[#0D9488] cursor-pointer"
                        >
                          <UserPlus className="h-3.5 w-3.5" />
                          Separate Face
                        </button>
                        <button
                          type="button"
                          disabled={working}
                          onClick={() => handleExcludeFace(primaryFace.id, false)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-[#FFF1F2] text-[#BE123C] text-[12px] font-bold hover:bg-[#FFE4E6] cursor-pointer"
                        >
                          <UserMinus className="h-3.5 w-3.5" />
                          Exclude
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ) : groups.length === 0 && ungrouped.length === 0 ? (
        <div className="p-6 rounded-2xl bg-[#FFF8EE] border-2 border-[#FBBF24]/30 text-center space-y-2">
          <p className="text-[16px] font-bold text-[#172554]">
            No People albums yet for this trip.
          </p>
          <p className="text-[14px] font-medium text-[#172554]/70">
            Click <strong>Scan People</strong> to detect and group recurring faces across your uploaded trip photos.
          </p>
        </div>
      ) : (
        <div className="space-y-6">
          {groups.length > 0 && (
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-4">
              {groups.map((group) => (
                <button
                  key={group.id}
                  type="button"
                  onClick={() => openPersonAlbum(group.id)}
                  className="group p-4 rounded-3xl border-2 border-[#172554]/10 bg-[#FFF8EE]/60 hover:border-[#0D9488] hover:shadow-md transition-all text-center space-y-3 cursor-pointer"
                >
                  <div className="mx-auto w-24 h-24 rounded-full overflow-hidden border-3 border-[#0D9488]/40 bg-white flex items-center justify-center">
                    {group.thumbnail_url ? (
                      <AuthenticatedThumbnail
                        token={token}
                        thumbnailUrl={group.thumbnail_url}
                        alt={group.name}
                        className="w-full h-full object-cover group-hover:scale-105 transition-transform"
                        placeholderClassName="w-full h-full bg-stone-100 flex items-center justify-center text-xs text-stone-400"
                      />
                    ) : (
                      <Users className="h-8 w-8 text-[#0D9488]/60" />
                    )}
                  </div>
                  <div>
                    <p className="text-[16px] font-extrabold text-[#172554] truncate">
                      {group.name}
                    </p>
                    <p className="text-[13px] font-bold text-[#0D9488]">
                      {group.photo_count} {group.photo_count === 1 ? "photo" : "photos"}
                    </p>
                  </div>
                </button>
              ))}
            </div>
          )}

          {ungrouped.length > 0 && (
            <div className="p-5 rounded-2xl bg-[#FFF8EE] border-2 border-[#FBBF24]/40 space-y-3">
              <div className="flex items-center gap-2">
                <UserCheck className="h-5 w-5 text-[#B45309]" />
                <h4 className="text-[16px] font-extrabold text-[#172554]">
                  Uncertain Faces for Review ({ungrouped.length})
                </h4>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {ungrouped.map((face) => (
                  <div
                    key={face.id}
                    className="p-3 rounded-2xl bg-white border border-[#172554]/10 flex items-center gap-3"
                  >
                    <AuthenticatedThumbnail
                      token={token}
                      thumbnailUrl={face.thumbnail_url}
                      alt="Uncertain face"
                      className="h-14 w-14 rounded-xl object-cover shrink-0"
                      placeholderClassName="h-14 w-14 rounded-xl bg-stone-100 shrink-0"
                    />
                    <div className="flex-1 min-w-0 space-y-1.5">
                      <select
                        aria-label="Assign uncertain face"
                        value={assignTargets[face.id] || ""}
                        onChange={(e) =>
                          setAssignTargets((prev) => ({ ...prev, [face.id]: e.target.value }))
                        }
                        className="w-full border border-[#172554]/20 rounded-lg px-2 py-1 text-[12px] font-semibold text-[#172554]"
                      >
                        <option value="">New Person Group</option>
                        {groups.map((g) => (
                          <option key={g.id} value={g.id}>
                            {g.name}
                          </option>
                        ))}
                      </select>
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          disabled={working}
                          onClick={() =>
                            handleSeparateFace(face.id, assignTargets[face.id] || null)
                          }
                          className="px-2.5 py-1 rounded-lg bg-[#0D9488] text-white text-[11px] font-bold cursor-pointer"
                        >
                          Assign
                        </button>
                        <button
                          type="button"
                          disabled={working}
                          onClick={() => handleExcludeFace(face.id, false)}
                          className="px-2.5 py-1 rounded-lg bg-[#FFF1F2] text-[#BE123C] text-[11px] font-bold cursor-pointer"
                        >
                          Dismiss
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
