import React, { useEffect, useState } from "react";
import { Image as ImageIcon } from "lucide-react";
import { fetchAuthenticatedMediaBlobUrl } from "../api/client.js";

export default function AuthenticatedThumbnail({
  token,
  thumbnailUrl,
  alt,
  className = "w-full h-56 object-cover rounded-xl border border-stone-200",
  placeholderClassName = "w-full h-56 bg-stone-100 rounded-xl flex flex-col items-center justify-center gap-1.5 text-xs text-stone-400",
}) {
  const [blobUrl, setBlobUrl] = useState(null);

  useEffect(() => {
    let active = true;
    let createdUrl = null;
    if (!thumbnailUrl || !token) {
      setBlobUrl(null);
      return () => {};
    }
    fetchAuthenticatedMediaBlobUrl(token, thumbnailUrl).then((url) => {
      if (!active) {
        if (url) URL.revokeObjectURL(url);
        return;
      }
      createdUrl = url;
      setBlobUrl(url);
    });
    return () => {
      active = false;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [token, thumbnailUrl]);

  if (!thumbnailUrl) {
    return null;
  }
  if (!blobUrl) {
    return (
      <div className={placeholderClassName}>
        <ImageIcon className="h-6 w-6 text-stone-300" />
        <span>Loading preview...</span>
      </div>
    );
  }
  return <img src={blobUrl} alt={alt || "Trip memory thumbnail"} className={className} />;
}
