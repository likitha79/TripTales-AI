import React, { useState } from "react";
import { Plane, Plus, X } from "lucide-react";
import { createTrip, deleteTrip, updateTrip } from "../api/client.js";
import EmptyState from "../components/EmptyState.jsx";
import ErrorMessage from "../components/ErrorMessage.jsx";
import TripCard from "../components/TripCard.jsx";

function normalizeIsoDate(value) {
  const trimmed = (value || "").trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) {
    return trimmed;
  }
  const dmyMatch = trimmed.match(/^(\d{2})[-/](\d{2})[-/](\d{4})$/);
  if (dmyMatch) {
    const [, day, month, year] = dmyMatch;
    return `${year}-${month}-${day}`;
  }
  return trimmed;
}

export default function Trips({
  token,
  trips,
  selectedTripId,
  onSelectTrip,
  onTripsChanged,
}) {
  const [showForm, setShowForm] = useState(false);
  const [editingTrip, setEditingTrip] = useState(null);
  const [title, setTitle] = useState("");
  const [destination, setDestination] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  function openCreateForm() {
    setEditingTrip(null);
    setTitle("");
    setDestination("");
    setStartDate("");
    setEndDate("");
    setDescription("");
    setError("");
    setShowForm(true);
  }

  function startEdit(trip) {
    setEditingTrip(trip);
    setTitle(trip.title);
    setDestination(trip.destination);
    setStartDate(trip.start_date);
    setEndDate(trip.end_date);
    setDescription(trip.description || "");
    setError("");
    setShowForm(true);
  }

  function resetForm() {
    setEditingTrip(null);
    setTitle("");
    setDestination("");
    setStartDate("");
    setEndDate("");
    setDescription("");
    setShowForm(false);
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    const normalizedStart = normalizeIsoDate(startDate);
    const normalizedEnd = normalizeIsoDate(endDate);
    if (normalizedStart && normalizedEnd && normalizedEnd < normalizedStart) {
      setError("End date cannot be earlier than start date.");
      return;
    }

    setSubmitting(true);
    const payload = {
      title: title.trim(),
      destination: destination.trim(),
      start_date: normalizedStart,
      end_date: normalizedEnd,
      description: description.trim(),
    };
    try {
      if (editingTrip) {
        const updated = await updateTrip(token, editingTrip.id, payload);
        resetForm();
        await onTripsChanged(updated.id);
      } else {
        const created = await createTrip(token, payload);
        resetForm();
        await onTripsChanged(created.id);
      }
    } catch (err) {
      setError(err.message || "Failed to save trip.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(tripId) {
    setError("");
    try {
      await deleteTrip(token, tripId);
      if (editingTrip?.id === tripId) {
        resetForm();
      }
      await onTripsChanged(selectedTripId === tripId ? "" : selectedTripId);
    } catch (err) {
      setError(err.message || "Failed to delete trip.");
    }
  }

  return (
    <div className="space-y-6 w-full">
      <div className="bg-gradient-to-r from-[#172554] via-[#0D9488] to-[#3B82F6] text-white p-7 sm:p-8 rounded-3xl shadow-lg flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <div className="h-14 w-14 rounded-2xl bg-[#FBBF24] text-[#172554] flex items-center justify-center shadow-md shrink-0">
            <Plane className="h-7 w-7" />
          </div>
          <div>
            <h2 className="text-3xl sm:text-4xl font-extrabold">My Trips</h2>
            <p className="text-base font-medium text-white/90 mt-1">
              {trips.length} trip(s) in your Travel Studio • Create and switch between journeys
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={openCreateForm}
          className="inline-flex items-center gap-2 px-6 py-3.5 rounded-2xl bg-[#FF8A3D] text-white text-base font-bold hover:bg-[#FF6B6B] shadow-md transition-colors"
        >
          <Plus className="h-5 w-5" />
          Create New Trip
        </button>
      </div>

      {!showForm && <ErrorMessage message={error} onDismiss={() => setError("")} />}

      {showForm && (
        <form
          onSubmit={handleSubmit}
          className="bg-white p-7 sm:p-8 rounded-3xl border-2 border-[#0D9488]/30 shadow-lg space-y-5"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-2xl font-extrabold text-[#172554]">
              {editingTrip ? "Edit Trip" : "Create a New Trip"}
            </h3>
            <button
              type="button"
              onClick={resetForm}
              className="inline-flex items-center gap-1.5 text-sm font-bold text-slate-600 hover:text-[#172554] px-3 py-1.5 rounded-xl hover:bg-slate-100"
            >
              <X className="h-4 w-4" />
              {editingTrip ? "Cancel editing" : "Cancel"}
            </button>
          </div>

          <ErrorMessage message={error} onDismiss={() => setError("")} />

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5 text-base">
            <input
              type="text"
              required
              placeholder="Trip title (e.g., Autumn in Kyoto)"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="border-2 border-slate-200 rounded-xl px-4 py-3 text-base font-medium focus:outline-none focus:border-[#0D9488]"
            />
            <input
              type="text"
              required
              placeholder="Destination (e.g., Kyoto, Japan)"
              value={destination}
              onChange={(e) => setDestination(e.target.value)}
              className="border-2 border-slate-200 rounded-xl px-4 py-3 text-base font-medium focus:outline-none focus:border-[#0D9488]"
            />
            <label className="flex flex-col">
              <span className="text-sm font-bold text-[#172554] mb-1.5">Start Date</span>
              <input
                type="date"
                required
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="border-2 border-slate-200 rounded-xl px-4 py-3 text-base font-medium focus:outline-none focus:border-[#0D9488]"
              />
            </label>
            <label className="flex flex-col">
              <span className="text-sm font-bold text-[#172554] mb-1.5">End Date</span>
              <input
                type="date"
                required
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="border-2 border-slate-200 rounded-xl px-4 py-3 text-base font-medium focus:outline-none focus:border-[#0D9488]"
              />
            </label>
          </div>

          <textarea
            rows={3}
            placeholder="Optional trip description"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            className="w-full border-2 border-slate-200 rounded-xl px-4 py-3 text-base font-medium focus:outline-none focus:border-[#0D9488]"
          />

          <button
            type="submit"
            disabled={submitting}
            className="px-7 py-3 rounded-xl bg-gradient-to-r from-[#0D9488] to-[#3B82F6] text-white text-base font-bold hover:opacity-95 disabled:opacity-50 shadow-md transition-all"
          >
            {submitting ? "Saving..." : editingTrip ? "Save Changes" : "Create Trip"}
          </button>
        </form>
      )}

      {trips.length === 0 ? (
        <EmptyState
          title="No trips yet"
          description="Click Create New Trip to start your first travel memory collection."
          actionLabel="Create New Trip"
          onAction={openCreateForm}
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
          {trips.map((t) => (
            <TripCard
              key={t.id}
              trip={t}
              isSelected={t.id === selectedTripId}
              onSelect={onSelectTrip}
              onEdit={startEdit}
              onDelete={handleDelete}
            />
          ))}
        </div>
      )}
    </div>
  );
}
