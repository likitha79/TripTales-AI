import React from "react";
import { LogOut, MapPin, Menu, User } from "lucide-react";

export default function Header({
  user,
  trips,
  selectedTripId,
  onSelectTrip,
  onLogout,
  onOpenMobileMenu,
}) {
  return (
    <header className="bg-white/95 backdrop-blur-md border-b-2 border-[#0D9488]/20 px-6 sm:px-9 py-5 min-h-[88px] flex flex-wrap items-center justify-between gap-4 sticky top-0 z-20 shadow-xs">
      <div className="flex items-center gap-4">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          className="lg:hidden p-2.5 rounded-xl bg-[#172554] text-white hover:bg-[#0D9488]"
          aria-label="Open navigation"
        >
          <Menu className="h-5 w-5" />
        </button>
        <div>
          <h1 className="text-[28px] sm:text-[32px] font-extrabold text-[#172554] tracking-tight leading-tight">
            TripTales AI
          </h1>
          <p className="text-[15.5px] font-medium text-slate-600 hidden sm:block mt-0.5">
            Curate memories, map journeys, and craft keepsake travel journals
          </p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3.5">
        {trips.length > 0 && (
          <div className="flex items-center gap-2.5 bg-[#FFF8EE] border-2 border-[#0D9488]/40 rounded-xl px-4 py-2.5 shadow-2xs">
            <MapPin className="h-5 w-5 text-[#0D9488] shrink-0" />
            <select
              aria-label="Select trip"
              value={selectedTripId}
              onChange={(e) => onSelectTrip(e.target.value)}
              className="bg-transparent text-[16px] font-bold text-[#172554] max-w-[300px] focus:outline-none cursor-pointer"
            >
              {trips.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.title} ({t.destination})
                </option>
              ))}
            </select>
          </div>
        )}

        {user && (
          <span className="inline-flex items-center gap-2 text-[15.5px] font-bold text-[#172554] bg-[#FBBF24]/25 border border-[#FBBF24] px-4.5 py-2.5 rounded-full hidden md:inline-flex">
            <User className="h-4.5 w-4.5 text-[#172554]" />
            {user.full_name}
          </span>
        )}

        <button
          type="button"
          onClick={onLogout}
          className="inline-flex items-center gap-2 text-[16px] font-bold text-white bg-[#FF6B6B] hover:bg-rose-600 px-5 py-2.5 rounded-xl shadow-xs transition-colors"
        >
          <LogOut className="h-5 w-5" />
          <span>Sign out</span>
        </button>
      </div>
    </header>
  );
}
