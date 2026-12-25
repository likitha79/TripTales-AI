import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client.js";
import TravelPresentation from "./TravelPresentation.jsx";

describe("TravelPresentation slideshow and poster studio", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, "fetchAuthenticatedMediaBlobUrl").mockResolvedValue(null);
  });

  it("navigates slides, saves poster settings, and exports presentation PDF", async () => {
    vi.spyOn(apiClient, "fetchMemories").mockResolvedValue([
      { id: "p1", memory_type: "photo", original_filename: "beach.jpg" },
    ]);
    vi.spyOn(apiClient, "fetchPresentation").mockResolvedValue({
      trip_id: "trip-1",
      trip_title: "FamilyTrip",
      destination: "Goa",
      start_date: "2026-12-17",
      end_date: "2026-12-18",
      theme: "classic",
      closing_quote: "Sunsets together.",
      poster: {
        title: "FamilyTrip",
        subtitle: "Goa",
        travel_dates: "2026-12-17 to 2026-12-18",
        style: "classic_frame",
        photo_memory_id: "p1",
      },
      slides: [
        {
          slide_id: "slide-title",
          slide_type: "title",
          title: "FamilyTrip",
          subtitle: "Goa • 2026-12-17 to 2026-12-18",
        },
        {
          slide_id: "slide-day-1",
          slide_type: "day",
          title: "Day 1 — 2026-12-17",
          day_number: 1,
          travel_date: "2026-12-17",
          summary: "Relaxed at Palolem beach.",
          locations: ["Palolem"],
          media: [
            {
              memory_id: "p1",
              memory_type: "photo",
              filename: "beach.jpg",
              thumbnail_url: "/api/trips/trip-1/memories/p1/media",
              caption: "Beach walk",
            },
          ],
        },
        {
          slide_id: "slide-closing",
          slide_type: "closing",
          title: "Memories of Goa",
          subtitle: "Trip Highlights & Closing Reflection",
          highlights: [],
          quotation: "Sunsets together.",
        },
      ],
    });
    const saveSpy = vi.spyOn(apiClient, "updatePresentation").mockResolvedValue({
      trip_id: "trip-1",
      trip_title: "FamilyTrip",
      destination: "Goa",
      start_date: "2026-12-17",
      end_date: "2026-12-18",
      theme: "adventure",
      closing_quote: "Sunsets together.",
      poster: {
        title: "Goa Poster",
        subtitle: "Goa",
        travel_dates: "2026-12-17 to 2026-12-18",
        style: "classic_frame",
        photo_memory_id: "p1",
      },
      slides: [],
    });
    const pdfSpy = vi.spyOn(apiClient, "downloadPresentationPdf").mockResolvedValue();

    const trip = {
      id: "trip-1",
      title: "FamilyTrip",
      destination: "Goa",
      start_date: "2026-12-17",
      end_date: "2026-12-18",
    };

    render(<TravelPresentation token="test-jwt" selectedTrip={trip} onNavigate={vi.fn()} />);

    expect(await screen.findByText("Slide 1 of 3")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Next Slide/i }));
    expect(screen.getByText("Slide 2 of 3")).toBeInTheDocument();
    expect(screen.getByText("Relaxed at Palolem beach.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Next Slide/i }));
    expect(screen.getByText("Slide 3 of 3")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Export Presentation PDF" }));
    await waitFor(() => {
      expect(pdfSpy).toHaveBeenCalledWith("test-jwt", "trip-1", "FamilyTrip.pdf");
    });

    fireEvent.click(screen.getByRole("button", { name: "Save Settings" }));
    await waitFor(() => {
      expect(saveSpy).toHaveBeenCalled();
    });
  });

  it("plays slides automatically, scrubs controls, customizes video options, and exports video", async () => {
    const mockPresentation = {
      trip_id: "trip-1",
      trip_title: "FamilyTrip",
      destination: "Goa",
      start_date: "2026-12-17",
      end_date: "2026-12-18",
      theme: "classic",
      closing_quote: "Sunsets together.",
      poster: {
        title: "FamilyTrip",
        subtitle: "Goa",
        travel_dates: "2026-12-17 to 2026-12-18",
        style: "classic_frame",
        photo_memory_id: "p1",
      },
      slides: [
        {
          slide_id: "slide-title",
          slide_type: "title",
          title: "FamilyTrip",
          subtitle: "Goa • 2026-12-17 to 2026-12-18",
        },
        {
          slide_id: "slide-day-1",
          slide_type: "day",
          title: "Day 1 — 2026-12-17",
          day_number: 1,
          travel_date: "2026-12-17",
          summary: "Relaxed at Palolem beach.",
          locations: ["Palolem"],
          media: [
            {
              memory_id: "p1",
              memory_type: "photo",
              filename: "beach.jpg",
              thumbnail_url: "/api/trips/trip-1/memories/p1/media",
              caption: "Beach walk",
            },
          ],
        },
      ],
    };

    vi.spyOn(apiClient, "fetchMemories").mockResolvedValue([
      { id: "p1", memory_type: "photo", original_filename: "beach.jpg" },
    ]);
    vi.spyOn(apiClient, "fetchPresentation").mockResolvedValue(mockPresentation);

    const videoUtils = await import("../utils/videoRenderer.js");
    const exportSpy = vi.spyOn(videoUtils, "exportPresentationVideo").mockResolvedValue({
      blob: new Blob(["fake-mp4-bytes"], { type: "video/mp4" }),
      mimeType: "video/mp4",
      extension: "mp4",
      label: "MP4 (H.264)",
    });

    if (!URL.createObjectURL) {
      URL.createObjectURL = vi.fn(() => "blob:mock-video-url");
    } else {
      vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-video-url");
    }
    if (!URL.revokeObjectURL) {
      URL.revokeObjectURL = vi.fn();
    }

    const trip = {
      id: "trip-1",
      title: "FamilyTrip",
      destination: "Goa",
      start_date: "2026-12-17",
      end_date: "2026-12-18",
    };

    render(<TravelPresentation token="test-jwt" selectedTrip={trip} onNavigate={vi.fn()} />);

    expect(await screen.findByText("Slide 1 of 2")).toBeInTheDocument();

    // Play & pause toggle
    const playBtn = screen.getByRole("button", { name: "Play video" });
    fireEvent.click(playBtn);
    expect(screen.getByRole("button", { name: "Pause video" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Pause video" }));
    expect(screen.getByRole("button", { name: "Play video" })).toBeInTheDocument();

    // Customize video title, transition, and aspect ratio
    fireEvent.change(screen.getByLabelText("Video title"), {
      target: { value: "Goa Summer Film" },
    });
    fireEvent.change(screen.getByLabelText("Transition style"), {
      target: { value: "zoom_in" },
    });
    fireEvent.change(screen.getByLabelText("Video aspect ratio"), {
      target: { value: "9:16" },
    });

    // Trigger MP4 export
    fireEvent.click(screen.getByRole("button", { name: "Export MP4" }));

    await waitFor(() => {
      expect(exportSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          transition: "zoom_in",
          aspectRatio: "9:16",
          slideDurationSec: 4,
        })
      );
    });

    const downloadLink = await screen.findByRole("link", { name: /Download MP4/i });
    expect(downloadLink).toHaveAttribute("download", "goa_summer_film.mp4");
    expect(downloadLink).toHaveAttribute("href", "blob:mock-video-url");
  });
});
