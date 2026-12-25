import React from "react";
import { Loader2 } from "lucide-react";

export default function LoadingState({ message = "Loading..." }) {
  return (
    <div className="bg-white border-2 border-[#0D9488]/20 rounded-3xl p-12 text-center shadow-sm">
      <Loader2 className="h-10 w-10 animate-spin text-[#0D9488] mx-auto mb-4" />
      <p className="text-lg font-bold text-[#172554]">{message}</p>
    </div>
  );
}
