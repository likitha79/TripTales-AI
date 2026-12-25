import React from "react";
import { Calendar, CheckCircle2, Edit3, MapPin, Trash2 } from "lucide-react";

export default function TripCard({ trip, isSelected, onSelect, onEdit, onDelete }) {
  return (
    <div
      className={`bg-white rounded-3xl border-2 overflow-hidden shadow-md transition-all duration-200 flex flex-col justify-between ${
        isSelected
          ? "border-[#0D9488] ring-4 ring-[#0D9488]/20 shadow-xl"
          : "border-slate-200 hover:border-[#3B82F6] hover:shadow-lg"
      }`}
    >
      <div>
        <div
          className={`px-6 py-6 ${
            isSelected
              ? "bg-gradient-to-r from-[#172554] via-[#0D9488] to-[#3B82F6] text-white"
              : "bg-gradient-to-r from-[#0D9488] via-[#3B82F6] to-[#8B5CF6] text-white"
          }`}
        >
          <div className="flex items-start justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-[#172554] bg-[#FBBF24] px-3.5 py-1 rounded-full shadow-xs">
              <MapPin className="h-3.5 w-3.5" />
              {trip.destination}
            </span>
            {isSelected && (
              <span className="inline-flex items-center gap-1 text-xs font-extrabold bg-white text-[#172554] px-3 py-1 rounded-full shadow-xs">
                <CheckCircle2 className="h-3.5 w-3.5 text-[#0D9488]" />
                Active
              </span>
            )}
          </div>
          <h3 className="text-[22px] font-extrabold mt-3.5 leading-snug">{trip.title}</h3>
          <p className="inline-flex items-center gap-1.5 text-sm font-semibold text-white/90 mt-2">
            <Calendar className="h-4 w-4 text-[#FBBF24]" />
            {trip.start_date} to {trip.end_date}
          </p>
        </div>

        <div className="px-6 pt-5 pb-3">
          {trip.description ? (
            <p className="text-base font-medium text-slate-700 line-clamp-2 leading-relaxed">
              {trip.description}
            </p>
          ) : (
            <p className="text-base font-medium text-slate-400 italic">No description added yet.</p>
          )}
        </div>
      </div>

      <div className="px-6 py-4 mt-2 border-t border-slate-100 flex flex-wrap items-center gap-2.5 bg-[#FFF8EE]/60">
        <button
          type="button"
          onClick={() => onSelect(trip.id)}
          className={`px-4 py-2.5 rounded-xl text-[15px] font-bold transition-colors ${
            isSelected
              ? "bg-[#0D9488] text-white hover:bg-teal-700"
              : "bg-[#172554] text-white hover:bg-[#0D9488]"
          }`}
        >
          {isSelected ? "Selected" : "Open Trip"}
        </button>
        <button
          type="button"
          onClick={() => onEdit(trip)}
          className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl border-2 border-slate-300 bg-white text-[#172554] text-[15px] font-bold hover:border-[#3B82F6]"
        >
          <Edit3 className="h-4 w-4" />
          Edit
        </button>
        <button
          type="button"
          onClick={() => onDelete(trip.id)}
          className="inline-flex items-center gap-1.5 px-3.5 py-2.5 rounded-xl bg-[#FF6B6B]/15 text-rose-700 text-[15px] font-bold hover:bg-[#FF6B6B] hover:text-white ml-auto transition-colors"
        >
          <Trash2 className="h-4 w-4" />
          Delete
        </button>
      </div>
    </div>
  );
}
