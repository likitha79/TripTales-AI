import React from "react";
import { AlertCircle, X } from "lucide-react";

export default function ErrorMessage({ message, onDismiss }) {
  if (!message) return null;
  return (
    <div
      role="alert"
      className="bg-[#FF6B6B]/15 border-2 border-[#FF6B6B] text-[#172554] rounded-2xl px-5 py-4 text-base flex items-start justify-between gap-3 shadow-xs"
    >
      <div className="flex items-start gap-3">
        <AlertCircle className="h-5 w-5 text-[#FF6B6B] shrink-0 mt-0.5" />
        <span className="font-semibold leading-relaxed">{message}</span>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="inline-flex items-center gap-1 text-sm font-bold text-[#172554] hover:text-rose-700 shrink-0 px-2.5 py-1 rounded-lg hover:bg-white/60"
        >
          <X className="h-4 w-4" />
          Dismiss
        </button>
      )}
    </div>
  );
}
