import React, { useCallback, useEffect, useState } from "react";
import L from "leaflet";
import { Compass, MapPin, Navigation } from "lucide-react";
import { MapContainer, Marker, Popup, TileLayer, useMap } from "react-leaflet";
import {
  deleteManualLocation,
  fetchTripMap,
  saveManualLocation,
} from "../api/client.js";
import AuthenticatedThumbnail from "./AuthenticatedThumbnail.jsx";
import ErrorMessage from "./ErrorMessage.jsx";
import LoadingState from "./LoadingState.jsx";

const ACTIVITY_OPTIONS = [
  "",
  "Nature",
  "Food",
  "Sightseeing",
  "Adventure",
  "Architecture",
  "Beaches",
  "Wildlife",
  "Culture",
  "Shopping",
  "Transportation",
  "Other",
];

const SOURCE_BADGES = {
  exif_gps: {
    label: "EXIF GPS",
    colorClass: "bg-emerald-100 text-emerald-800 border-emerald-200",
    pinHex: "#059669",
  },
  manual: {
    label: "Manual",
    colorClass: "bg-blue-100 text-blue-800 border-blue-200",
    pinHex: "#2563eb",
  },
  ai_suggestion: {
    label: "AI Suggestion",
    colorClass: "bg-amber-100 text-amber-800 border-amber-200",
    pinHex: "#d97706",
  },
};

function createPinIcon(source) {
  const hex = (SOURCE_BADGES[source] && SOURCE_BADGES[source].pinHex) || "#475569";
  return L.divIcon({
    className: "triptales-custom-pin",
    html: `<span style="display:inline-block;width:18px;height:18px;border-radius:9999px;background:${hex};border:3px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.45);"></span>`,
    iconSize: [18, 18],
    iconAnchor: [9, 9],
  });
}

function MapRecenter({ center }) {
  const map = useMap();
  const lat = center?.latitude;
  const lon = center?.longitude;

  useEffect(() => {
    if (typeof lat === "number" && typeof lon === "number") {
      map.setView([lat, lon]);
    }
  }, [map, lat, lon]);

  return null;
}

export default function TravelMapView({ token, tripId }) {
  const [mapData, setMapData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filters, setFilters] = useState({
    start_date: "",
    end_date: "",
    activity: "",
    location_source: "",
  });

  const [selectedMemoryId, setSelectedMemoryId] = useState("");
  const [manualLat, setManualLat] = useState("");
  const [manualLon, setManualLon] = useState("");
  const [manualName, setManualName] = useState("");
  const [replaceGps, setReplaceGps] = useState(false);
  const [savingLocation, setSavingLocation] = useState(false);
  const [locationMessage, setLocationMessage] = useState("");

  const loadMap = useCallback(async () => {
    if (!token || !tripId) return;
    setLoading(true);
    setError("");
    try {
      const data = await fetchTripMap(token, tripId, filters);
      setMapData(data);
    } catch (err) {
      setError(err.message || "Failed to load travel map.");
    } finally {
      setLoading(false);
    }
  }, [token, tripId, filters]);

  useEffect(() => {
    loadMap();
  }, [loadMap]);

  async function handleSaveManualLocation(e) {
    e.preventDefault();
    if (!selectedMemoryId) {
      setLocationMessage("Select a memory first.");
      return;
    }
    setSavingLocation(true);
    setLocationMessage("");
    try {
      await saveManualLocation(token, tripId, selectedMemoryId, {
        latitude: Number(manualLat),
        longitude: Number(manualLon),
        location_name: manualName || null,
        confirm: true,
        replace_verified_gps: replaceGps,
      });
      setLocationMessage("Manual location saved.");
      setManualLat("");
      setManualLon("");
      setManualName("");
      setReplaceGps(false);
      await loadMap();
    } catch (err) {
      setLocationMessage(err.message || "Failed to save location.");
    } finally {
      setSavingLocation(false);
    }
  }

  async function handleDeleteManual(memoryId) {
    setLocationMessage("");
    try {
      await deleteManualLocation(token, tripId, memoryId);
      setLocationMessage("Manual location override removed.");
      await loadMap();
    } catch (err) {
      setLocationMessage(err.message || "Unable to remove manual override.");
    }
  }

  if (loading) {
    return <LoadingState message="Loading interactive travel map..." />;
  }

  if (error) {
    return <ErrorMessage message={`Unable to load travel map: ${error}`} />;
  }

  if (!mapData) {
    return null;
  }

  const allMemories = [
    ...mapData.markers.map((m) => ({
      id: m.memory_id,
      label: `${m.original_filename || m.title || m.memory_id} (${m.location_source})`,
    })),
    ...mapData.unlocated_memories.map((m) => ({
      id: m.memory_id,
      label: `${m.original_filename || m.title || m.memory_id} (no coordinates)`,
    })),
  ];

  return (
    <div className="space-y-7 w-full">
      <div className="relative overflow-hidden rounded-3xl bg-gradient-to-r from-[#172554] via-[#0D9488] to-[#3B82F6] p-7 sm:p-9 text-white shadow-xl space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="text-4xl sm:text-[42px] font-extrabold tracking-tight leading-tight">
              {mapData.trip.title}
            </h2>
            <p className="text-[17px] font-medium text-white/90 mt-2 inline-flex items-center gap-2">
              <MapPin className="h-5 w-5 text-[#FBBF24]" />
              {mapData.trip.destination} • {mapData.trip.start_date} to {mapData.trip.end_date}
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5 text-[15px]">
          <label className="flex flex-col">
            <span className="text-[13px] font-bold uppercase tracking-wider text-white/85 mb-1.5">
              Start Date
            </span>
            <input
              type="date"
              aria-label="Filter start date"
              value={filters.start_date}
              onChange={(e) => setFilters((f) => ({ ...f, start_date: e.target.value }))}
              className="border-2 border-white/30 bg-white text-[#172554] font-semibold rounded-xl px-3.5 py-2.5 text-[16px]"
            />
          </label>
          <label className="flex flex-col">
            <span className="text-[13px] font-bold uppercase tracking-wider text-white/85 mb-1.5">
              End Date
            </span>
            <input
              type="date"
              aria-label="Filter end date"
              value={filters.end_date}
              onChange={(e) => setFilters((f) => ({ ...f, end_date: e.target.value }))}
              className="border-2 border-white/30 bg-white text-[#172554] font-semibold rounded-xl px-3.5 py-2.5 text-[16px]"
            />
          </label>
          <label className="flex flex-col">
            <span className="text-[13px] font-bold uppercase tracking-wider text-white/85 mb-1.5">
              Activity
            </span>
            <select
              aria-label="Filter activity"
              value={filters.activity}
              onChange={(e) => setFilters((f) => ({ ...f, activity: e.target.value }))}
              className="border-2 border-white/30 bg-white text-[#172554] font-semibold rounded-xl px-3.5 py-2.5 text-[16px]"
            >
              {ACTIVITY_OPTIONS.map((opt) => (
                <option key={opt || "all"} value={opt}>
                  {opt || "All Activities"}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col">
            <span className="text-[13px] font-bold uppercase tracking-wider text-white/85 mb-1.5">
              Source
            </span>
            <select
              aria-label="Filter location source"
              value={filters.location_source}
              onChange={(e) => setFilters((f) => ({ ...f, location_source: e.target.value }))}
              className="border-2 border-white/30 bg-white text-[#172554] font-semibold rounded-xl px-3.5 py-2.5 text-[16px]"
            >
              <option value="">All Sources</option>
              <option value="exif_gps">EXIF GPS</option>
              <option value="manual">Manual</option>
              <option value="ai_suggestion">AI Suggestion</option>
            </select>
          </label>
        </div>
      </div>

      <div className="flex flex-wrap gap-3 text-[14px] font-bold">
        <span className="px-4 py-2 rounded-full bg-[#0D9488] text-white shadow-xs">
          EXIF GPS (Verified)
        </span>
        <span className="px-4 py-2 rounded-full bg-[#3B82F6] text-white shadow-xs">
          Manual Location
        </span>
        <span className="px-4 py-2 rounded-full bg-[#FBBF24] text-[#172554] shadow-xs">
          AI Suggestion (Unverified — not plotted as GPS)
        </span>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6 items-start">
        <div className="xl:col-span-2">
          {mapData.total_markers === 0 || !mapData.center ? (
            <div className="p-12 bg-white border-2 border-dashed border-[#0D9488]/40 rounded-3xl text-center shadow-sm">
              <Compass className="h-12 w-12 text-[#0D9488] mx-auto mb-4" />
              <p className="text-[24px] font-extrabold text-[#172554]">
                No GPS coordinates available for this trip
              </p>
              <p className="text-[16px] font-medium text-[#172554]/70 mt-2">
                Upload geotagged photos or add a manual location below to plot memories on the map.
              </p>
            </div>
          ) : (
            <div className="h-[540px] w-full rounded-3xl overflow-hidden border-2 border-[#172554]/15 shadow-lg">
              <MapContainer
                center={[mapData.center.latitude, mapData.center.longitude]}
                zoom={12}
                className="h-full w-full"
              >
                <MapRecenter center={mapData.center} />
                <TileLayer
                  attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                  url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                />
                {mapData.markers.map((marker) => {
                  const badge = SOURCE_BADGES[marker.location_source] || SOURCE_BADGES.manual;
                  return (
                    <Marker
                      key={marker.memory_id}
                      position={[marker.latitude, marker.longitude]}
                      icon={createPinIcon(marker.location_source)}
                    >
                      <Popup>
                        <div className="w-60 space-y-2">
                          <AuthenticatedThumbnail
                            token={token}
                            thumbnailUrl={marker.thumbnail_url}
                            alt={marker.caption || marker.original_filename}
                            className="w-full h-36 object-cover rounded-xl"
                            placeholderClassName="w-full h-36 bg-stone-100 rounded-xl flex items-center justify-center text-xs text-stone-400"
                          />
                          <div className="flex items-center justify-between gap-2">
                            <span className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border ${badge.colorClass}`}>
                              {badge.label} • {marker.verification_status}
                            </span>
                            <span className="text-[11px] text-stone-500">{marker.capture_date}</span>
                          </div>
                          {marker.location_name && (
                            <p className="text-xs font-bold text-[#132030]">{marker.location_name}</p>
                          )}
                          {marker.caption && (
                            <p className="text-xs text-stone-700">{marker.caption}</p>
                          )}
                          <p className="text-[11px] text-stone-500">
                            {marker.latitude.toFixed(4)}, {marker.longitude.toFixed(4)} •{" "}
                            {marker.activity_category}
                          </p>
                          {marker.location_source === "manual" && (
                            <button
                              type="button"
                              onClick={() => handleDeleteManual(marker.memory_id)}
                              className="text-xs font-semibold text-rose-600 hover:underline"
                            >
                              Remove manual override
                            </button>
                          )}
                        </div>
                      </Popup>
                    </Marker>
                  );
                })}
              </MapContainer>
            </div>
          )}
        </div>

        <div className="space-y-6">
          <div className="bg-white p-6 rounded-3xl border-2 border-[#0D9488]/20 shadow-md space-y-4">
            <h3 className="text-[21px] font-bold text-[#172554]">
              Nearby Location Groups ({mapData.nearby_groups.length})
            </h3>
            {mapData.nearby_groups.length === 0 ? (
              <p className="text-[16px] font-medium text-[#172554]/65">No nearby coordinate groups yet.</p>
            ) : (
              <ul className="space-y-2.5">
                {mapData.nearby_groups.map((grp) => (
                  <li
                    key={grp.group_id}
                    className="p-3.5 rounded-2xl bg-[#FFF8EE] border-2 border-[#0D9488]/20 flex justify-between items-center gap-2"
                  >
                    <span className="text-[14px] font-semibold text-[#172554]">
                      Center: {grp.center_latitude.toFixed(4)}, {grp.center_longitude.toFixed(4)}
                    </span>
                    <span className="text-[13px] font-bold text-white bg-[#0D9488] px-3 py-1 rounded-full">
                      {grp.memory_count} memories
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="bg-white p-6 rounded-3xl border-2 border-[#FF8A3D]/25 shadow-md space-y-4">
            <h3 className="text-[21px] font-bold text-[#172554]">
              Memories Without GPS ({mapData.total_unlocated})
            </h3>
            {mapData.unlocated_memories.length === 0 ? (
              <p className="text-[16px] font-medium text-[#172554]/65">All filtered memories have coordinates.</p>
            ) : (
              <ul className="space-y-2.5 max-h-72 overflow-y-auto">
                {mapData.unlocated_memories.map((item) => (
                  <li
                    key={item.memory_id}
                    className="p-3.5 rounded-2xl bg-[#FFF8EE] border-2 border-[#FF8A3D]/25 flex items-center justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <p className="text-[15px] font-bold text-[#172554] truncate">
                        {item.original_filename || item.title || item.memory_id}
                      </p>
                      <p className="text-[13px] font-medium text-[#172554]/70">
                        {item.location_source === "ai_suggestion"
                          ? `AI suggested: ${item.location_name} (unverified)`
                          : `GPS ${item.gps_status}`}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setSelectedMemoryId(item.memory_id)}
                      className="text-[14px] font-bold text-[#0D9488] hover:underline shrink-0"
                    >
                      Add location
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>

      <form
        onSubmit={handleSaveManualLocation}
        className="bg-white p-6 sm:p-8 rounded-3xl border-2 border-[#172554]/10 shadow-md space-y-5"
      >
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-[#3B82F6] text-white">
            <Navigation className="h-5 w-5" />
          </div>
          <h3 className="text-[22px] font-bold text-[#172554]">Manual Location Entry</h3>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3.5">
          <select
            aria-label="Select memory for manual location"
            value={selectedMemoryId}
            onChange={(e) => setSelectedMemoryId(e.target.value)}
            className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3.5 py-2.5 text-[16px] font-medium text-[#172554]"
          >
            <option value="">Select memory...</option>
            {allMemories.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
          <input
            type="number"
            step="any"
            min="-90"
            max="90"
            required
            placeholder="Latitude (-90 to 90)"
            value={manualLat}
            onChange={(e) => setManualLat(e.target.value)}
            className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3.5 py-2.5 text-[16px] font-medium text-[#172554]"
          />
          <input
            type="number"
            step="any"
            min="-180"
            max="180"
            required
            placeholder="Longitude (-180 to 180)"
            value={manualLon}
            onChange={(e) => setManualLon(e.target.value)}
            className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3.5 py-2.5 text-[16px] font-medium text-[#172554]"
          />
          <input
            type="text"
            placeholder="Location name (optional)"
            value={manualName}
            onChange={(e) => setManualName(e.target.value)}
            className="border-2 border-[#172554]/15 bg-[#FFF8EE] rounded-xl px-3.5 py-2.5 text-[16px] font-medium text-[#172554]"
          />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2.5 text-[15px] font-semibold text-[#172554]/80">
            <input
              type="checkbox"
              checked={replaceGps}
              onChange={(e) => setReplaceGps(e.target.checked)}
              className="h-4 w-4 accent-[#0D9488]"
            />
            Explicitly override existing verified EXIF GPS coordinates
          </label>
          <button
            type="submit"
            disabled={savingLocation}
            className="px-6 py-3 rounded-xl bg-[#0D9488] text-white text-[16px] font-bold hover:bg-[#0F766E] disabled:opacity-50 shadow-sm"
          >
            {savingLocation ? "Saving..." : "Save Location"}
          </button>
        </div>
        {locationMessage && <p className="text-[15px] font-bold text-[#0D9488]">{locationMessage}</p>}
      </form>
    </div>
  );
}
