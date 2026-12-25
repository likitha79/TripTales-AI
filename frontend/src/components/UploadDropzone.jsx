import React, { useRef, useState } from "react";
import { UploadCloud } from "lucide-react";

export default function UploadDropzone({
  label,
  accept,
  multiple = false,
  helperText,
  onFilesSelected,
}) {
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);

  function handleDrop(e) {
    e.preventDefault();
    setDragging(false);
    const files = Array.from(e.dataTransfer.files || []);
    if (files.length > 0) {
      onFilesSelected(files);
    }
  }

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      onClick={() => inputRef.current?.click()}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          inputRef.current?.click();
        }
      }}
      className={`border-2 border-dashed rounded-2xl p-9 text-center cursor-pointer transition-all duration-200 ${
        dragging
          ? "border-[#0D9488] bg-[#0D9488]/10 scale-[1.01]"
          : "border-[#0D9488]/40 bg-[#FFF8EE] hover:border-[#0D9488] hover:bg-[#0D9488]/5"
      }`}
    >
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        multiple={multiple}
        className="hidden"
        onChange={(e) => {
          const files = Array.from(e.target.files || []);
          if (files.length > 0) {
            onFilesSelected(files);
          }
          e.target.value = "";
        }}
      />
      <div className="mx-auto h-16 w-16 rounded-2xl bg-gradient-to-br from-[#0D9488] via-[#3B82F6] to-[#8B5CF6] text-white flex items-center justify-center shadow-md mb-4">
        <UploadCloud className="h-8 w-8" />
      </div>
      <p className="text-lg font-bold text-[#172554]">{label}</p>
      {helperText && <p className="text-sm font-medium text-slate-600 mt-1.5">{helperText}</p>}
    </div>
  );
}
