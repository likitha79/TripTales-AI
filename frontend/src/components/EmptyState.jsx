import React from "react";
import { Compass } from "lucide-react";

export default function EmptyState({ title, description, actionLabel, onAction }) {
  return (
    <div className="bg-white border-2 border-dashed border-[#0D9488]/40 rounded-3xl p-12 text-center shadow-sm">
      <div className="mx-auto h-16 w-16 rounded-2xl bg-gradient-to-br from-[#0D9488] to-[#3B82F6] text-white flex items-center justify-center shadow-md mb-5">
        <Compass className="h-8 w-8" />
      </div>
      <h3 className="text-2xl font-extrabold text-[#172554]">{title}</h3>
      {description && (
        <p className="text-base sm:text-[17px] font-medium text-slate-600 mt-2.5 max-w-xl mx-auto leading-relaxed">
          {description}
        </p>
      )}
      {actionLabel && onAction && (
        <button
          type="button"
          onClick={onAction}
          className="mt-6 px-6 py-3 rounded-xl bg-gradient-to-r from-[#0D9488] to-[#3B82F6] text-white text-base font-bold hover:opacity-95 shadow-md transition-all"
        >
          {actionLabel}
        </button>
      )}
    </div>
  );
}
