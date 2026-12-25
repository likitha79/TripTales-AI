import React from "react";
import {
  BookOpen,
  Compass,
  Images,
  LayoutDashboard,
  LayoutGrid,
  Plane,
  Presentation,
  Share2,
  Sparkles,
  UploadCloud,
  Wand2,
  X,
} from "lucide-react";

export const NAV_ITEMS = [
  { id: "dashboard", label: "Dashboard", icon: LayoutDashboard, color: "bg-[#3B82F6]" },
  { id: "trips", label: "My Trips", icon: Plane, color: "bg-[#0D9488]" },
  { id: "upload", label: "Upload Memories", icon: UploadCloud, color: "bg-[#FF8A3D]" },
  { id: "gallery", label: "Memory Gallery", icon: Images, color: "bg-[#FF6B6B]" },
  { id: "albums", label: "Albums", icon: LayoutGrid, color: "bg-[#FBBF24] text-[#172554]" },
  { id: "highlights", label: "Smart Highlights", icon: Sparkles, color: "bg-[#FF6B6B]" },
  { id: "stories", label: "AI Travel Stories", icon: Wand2, color: "bg-[#8B5CF6]" },
  { id: "journal", label: "Digital Journal", icon: BookOpen, color: "bg-[#FF8A3D]" },
  { id: "social", label: "Social Media & Quotes", icon: Share2, color: "bg-[#0D9488]" },
  { id: "presentation", label: "Travel Presentation", icon: Presentation, color: "bg-[#3B82F6]" },
];

export default function Sidebar({ activePage, onNavigate, mobileOpen, onCloseMobile }) {
  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 bg-[#172554]/70 backdrop-blur-xs z-30 lg:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}
      <aside
        aria-label="Primary navigation"
        className={`fixed inset-y-0 left-0 top-0 z-40 h-screen w-[300px] lg:w-[310px] bg-gradient-to-b from-[#172554] via-[#1E1B4B] to-[#0F172A] text-white flex flex-col justify-between shrink-0 overflow-hidden shadow-2xl transition-transform duration-200 lg:translate-x-0 ${
          mobileOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="px-5 py-4 border-b border-white/15 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-3.5">
            <div className="h-11 w-11 rounded-2xl bg-gradient-to-br from-[#FF6B6B] via-[#FF8A3D] to-[#FBBF24] flex items-center justify-center shadow-lg shrink-0">
              <Compass className="h-6 w-6 text-white" />
            </div>
            <div>
              <span className="text-xl font-extrabold tracking-tight text-white block leading-tight">
                TripTales AI
              </span>
              <p className="text-xs font-semibold text-[#FBBF24] mt-0.5">
                Memory &amp; Story Studio
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onCloseMobile}
            className="lg:hidden p-2 rounded-xl text-white/80 hover:text-white hover:bg-white/10"
            aria-label="Close navigation"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 px-3.5 py-2.5 flex flex-col justify-between overflow-hidden min-h-0">
          {NAV_ITEMS.map((item) => {
            const active = activePage === item.id;
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  onNavigate(item.id);
                  onCloseMobile();
                }}
                className={`w-full flex items-center gap-3 px-3.5 py-2 rounded-xl text-[15px] font-bold transition-all duration-150 ${
                  active
                    ? "bg-gradient-to-r from-[#0D9488] via-[#3B82F6] to-[#8B5CF6] text-white shadow-lg shadow-black/30"
                    : "text-slate-100 hover:bg-white/12 hover:text-white"
                }`}
              >
                <span
                  className={`h-8 w-8 rounded-xl flex items-center justify-center shrink-0 ${
                    active ? "bg-white/25 text-white" : `${item.color} text-white shadow-xs`
                  }`}
                >
                  <Icon className="h-4 w-4" />
                </span>
                <span className="whitespace-nowrap">{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="px-5 py-3 border-t border-white/15 bg-white/5 text-xs shrink-0">
          <p className="font-bold text-[#FBBF24]">Curate • Map • Preserve</p>
          <p className="mt-0.5 text-slate-300 font-medium">Grounded in your real travel memories</p>
        </div>
      </aside>
    </>
  );
}
