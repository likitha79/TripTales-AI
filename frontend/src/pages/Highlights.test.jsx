import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client.js";
import Highlights from "./Highlights.jsx";

vi.mock("../components/AuthenticatedThumbnail.jsx", () => ({
  default: ({ alt, className, thumbnailUrl }) => (
    <img alt={alt} className={className} src={thumbnailUrl} data-testid="highlight-thumb" />
  ),
}));

const TRIP = {
  id: "trip-1",
  title: "Goa Getaway",
  destination: "Goa",
  start_date: "2026-12-17",
  end_date: "2026-12-19",
};

const HIGHLIGHTS_RESPONSE = {
  trip_id: "trip-1",
  count_per_day: 3,
  total_recommended: 1,
  total_accepted: 0,
  days: [
    {
      day_number: 1,
      travel_date: "2026-12-17",
      recommended: [
        {
          id: "hl-1",
          trip_id: "trip-1",
          user_id: "user-1",
          memory_id: "mem-1",
          day_number: 1,
          travel_date: "2026-12-17",
          quality_score: 88,
          scene_importance_score: 80,
          diversity_score: 90,
          metadata_score: 75,
          final_score: 85,
          quality_breakdown: {
            sharpness_score: 85,
            resolution_score: 90,
            exposure_score: 88,
            usability_score: 88,
            laplacian_variance: 250,
            width: 1920,
            height: 1080,
            is_readable: true,
          },
          reasons: ["Excellent image quality", "Interesting landmark or scenery"],
          recommendation_status: "recommended",
          user_selection_status: "pending",
          replaced_by_memory_id: null,
        },
      ],
      candidates: [],
    },
  ],
};

const GALLERY_PHOTOS = [
  {
    id: "mem-1",
    original_filename: "beach-sunset.jpg",
    caption: "Golden hour on the shore",
    trip_day_date: "2026-12-17",
  },
  {
    id: "mem-2",
    original_filename: "fort-view.jpg",
    caption: "View from Aguada Fort",
    trip_day_date: "2026-12-18",
  },
];

describe("Highlights AI Best Moments", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, "fetchHighlights").mockResolvedValue(HIGHLIGHTS_RESPONSE);
    vi.spyOn(apiClient, "fetchMemories").mockResolvedValue(GALLERY_PHOTOS);
  });

  it("renders AI Best Moments without Accept, Reject, or Pending terminology", async () => {
    render(<Highlights token="test-jwt" selectedTrip={TRIP} onNavigate={vi.fn()} />);

    expect(await screen.findByText("AI Best Moments")).toBeInTheDocument();
    expect(
      screen.getByText("Your most memorable travel moments, selected by AI.")
    ).toBeInTheDocument();
    expect(await screen.findByText("Day 1 • 2026-12-17")).toBeInTheDocument();
    expect(screen.getByText("Excellent image quality")).toBeInTheDocument();
    expect(screen.getByText("Interesting landmark or scenery")).toBeInTheDocument();

    expect(screen.queryByText(/^Accept$/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/^Reject$/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/^Pending$/i)).not.toBeInTheDocument();
  });

  it("supports View Photo, Remove from Highlights, Add to Highlights, and Regenerate Highlights", async () => {
    const rejectSpy = vi.spyOn(apiClient, "rejectHighlight").mockResolvedValue({});
    const acceptSpy = vi.spyOn(apiClient, "acceptHighlight").mockResolvedValue({});
    const genSpy = vi
      .spyOn(apiClient, "generateHighlights")
      .mockResolvedValue(HIGHLIGHTS_RESPONSE);

    render(<Highlights token="test-jwt" selectedTrip={TRIP} onNavigate={vi.fn()} />);

    expect(await screen.findByText("Golden hour on the shore")).toBeInTheDocument();

    // View Photo opens clean distraction-free lightbox with object-contain and no redundant metadata
    fireEvent.click(screen.getByRole("button", { name: /View Photo/i }));
    const dialog = screen.getByRole("dialog", { name: /View Highlight Photo/i });
    expect(dialog).toBeInTheDocument();
    expect(dialog.textContent).not.toMatch(/Selected because/i);
    expect(dialog.textContent).not.toMatch(/beach-sunset\.jpg/i);
    const viewerImg = dialog.querySelector("img");
    expect(viewerImg).toBeTruthy();
    expect(viewerImg.className).toContain("object-contain");
    expect(viewerImg.getAttribute("src")).toBe("/api/trips/trip-1/memories/mem-1/media");
    fireEvent.click(screen.getByRole("button", { name: /Close photo preview/i }));

    // Remove from Highlights
    fireEvent.click(screen.getByRole("button", { name: /Remove from Highlights/i }));
    await waitFor(() => {
      expect(rejectSpy).toHaveBeenCalledWith("test-jwt", "trip-1", "mem-1");
    });

    // Add to Highlights modal
    fireEvent.click(screen.getByRole("button", { name: /Add to Highlights/i }));
    expect(screen.getByRole("dialog", { name: /Add Photo to Highlights/i })).toBeInTheDocument();
    expect(screen.getByText("View from Aguada Fort")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Add$/i }));
    await waitFor(() => {
      expect(acceptSpy).toHaveBeenCalledWith("test-jwt", "trip-1", "mem-2");
    });
    fireEvent.click(screen.getByRole("button", { name: /Close add photo dialog/i }));

    // Regenerate Highlights
    fireEvent.click(screen.getByRole("button", { name: /Regenerate Highlights/i }));
    await waitFor(() => {
      expect(genSpy).toHaveBeenCalledWith("test-jwt", "trip-1", 3);
    });
  });
});
