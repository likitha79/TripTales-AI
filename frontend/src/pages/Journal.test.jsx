import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client.js";
import Journal from "./Journal.jsx";

vi.mock("../components/AuthenticatedThumbnail.jsx", () => ({
  default: ({ alt }) => <img alt={alt} data-testid="journal-thumb" />,
}));

const TRIP = {
  id: "trip-1",
  title: "Kyoto Journey",
  destination: "Kyoto, Japan",
  start_date: "2026-12-10",
  end_date: "2026-12-12",
  description: "Autumn temples and gardens.",
};

const PHOTOS = [
  {
    id: "p1",
    original_filename: "cover-shrine.jpg",
    caption: "Red torii gate at sunrise",
    trip_day_date: "2026-12-10",
  },
  {
    id: "p2",
    original_filename: "bamboo-grove.jpg",
    caption: "Morning walk in Arashiyama",
    trip_day_date: "2026-12-11",
  },
  {
    id: "p3",
    original_filename: "tea-house.jpg",
    caption: "Matcha by the river",
    trip_day_date: "2026-12-12",
  },
];

const INITIAL_JOURNAL = {
  id: "j-1",
  trip_id: "trip-1",
  trip_title: "Kyoto Journey",
  destination: "Kyoto, Japan",
  start_date: "2026-12-10",
  end_date: "2026-12-12",
  cover_title: "Kyoto Journey",
  cover_subtitle: "",
  cover_layout: "centered",
  introduction: "Autumn temples and gardens.",
  theme: "classic",
  cover_photo_memory_id: "p1",
  cover_photo_url: "/api/trips/trip-1/memories/p1/media",
  chapters: [
    {
      chapter_id: "day-2",
      day_number: 2,
      travel_date: "2026-12-11",
      title: "Day 2 — 2026-12-11",
      story_text: "Walked through bamboo groves.",
      location_names: ["Arashiyama"],
      photos: [
        {
          memory_id: "p2",
          caption: "Morning walk in Arashiyama",
          thumbnail_url: "/api/trips/trip-1/memories/p2/media",
        },
      ],
    },
    {
      chapter_id: "day-3",
      day_number: 3,
      travel_date: "2026-12-12",
      title: "Day 3 — 2026-12-12",
      story_text: "Quiet afternoon tea.",
      location_names: ["Uji"],
      photos: [
        {
          memory_id: "p3",
          caption: "Matcha by the river",
          thumbnail_url: "/api/trips/trip-1/memories/p3/media",
        },
      ],
    },
  ],
  total_chapters: 2,
  total_photos: 2,
  status: "draft",
};

describe("Journal guided 4-step photo book flow", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, "fetchJournals").mockResolvedValue([INITIAL_JOURNAL]);
    vi.spyOn(apiClient, "fetchMemories").mockResolvedValue(PHOTOS);
  });

  it("walks through Cover, Introduction, Chapters, and page-by-page Preview & Export", async () => {
    let latestJournal = { ...INITIAL_JOURNAL };
    vi.spyOn(apiClient, "fetchJournalPreview").mockImplementation(async () => latestJournal);
    const updateSpy = vi
      .spyOn(apiClient, "updateJournal")
      .mockImplementation(async (_t, _tid, _jid, payload) => {
        latestJournal = { ...latestJournal, ...payload };
        return latestJournal;
      });
    const addPhotoSpy = vi
      .spyOn(apiClient, "addJournalPhoto")
      .mockImplementation(async () => latestJournal);
    const removePhotoSpy = vi
      .spyOn(apiClient, "removeJournalPhoto")
      .mockImplementation(async () => latestJournal);
    const kitSpy = vi.spyOn(apiClient, "generateCreativeKit").mockResolvedValue({
      creative_titles: ["Kyoto in Golden Light"],
      closing_messages: ["Three unforgettable days in Kyoto."],
    });
    const pdfSpy = vi.spyOn(apiClient, "downloadJournalPdf").mockResolvedValue();

    render(<Journal token="jwt-1" selectedTrip={TRIP} onNavigate={vi.fn()} />);

    // Step 1: Cover
    expect(await screen.findByText("Step 1 — Design Your Cover")).toBeInTheDocument();
    expect(screen.getByText("Live Cover Preview (Page 1)")).toBeInTheDocument();
    expect(screen.getByText("Cover Photo")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Adventure/i }));
    fireEvent.click(screen.getByRole("button", { name: /Editorial Left/i }));
    fireEvent.click(screen.getByRole("button", { name: /Save & Continue/i }));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        "jwt-1",
        "trip-1",
        "j-1",
        expect.objectContaining({
          theme: "adventure",
          cover_layout: "editorial",
          cover_photo_memory_id: "p1",
        })
      );
    });

    // Step 2: Introduction
    expect(await screen.findByText("Step 2 — Introduction")).toBeInTheDocument();
    expect(screen.getByText("Introduction Page Preview (Page 2)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /AI Suggest Introduction/i }));
    await waitFor(() => {
      expect(kitSpy).toHaveBeenCalled();
    });
    fireEvent.click(screen.getByRole("button", { name: /Save & Continue/i }));

    // Step 3: Chapters
    expect(await screen.findByText(/Step 3 — Daily Chapters \(2\)/i)).toBeInTheDocument();
    expect(screen.getByDisplayValue("Day 2 — 2026-12-11")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Morning walk in Arashiyama")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Remove Photo/i }));
    await waitFor(() => {
      expect(removePhotoSpy).toHaveBeenCalledWith("jwt-1", "trip-1", "j-1", "p2");
    });

    fireEvent.change(screen.getByLabelText("Add photo to Day 2 — 2026-12-11"), {
      target: { value: "p1" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Add Photo$/i }));
    await waitFor(() => {
      expect(addPhotoSpy).toHaveBeenCalledWith("jwt-1", "trip-1", "j-1", {
        memory_id: "p1",
        chapter_id: "day-2",
      });
    });

    fireEvent.click(screen.getByRole("button", { name: /Preview Journal/i }));

    // Step 4: Page-by-page Book Preview & PDF Export
    expect(await screen.findByText("Page 1 of 4")).toBeInTheDocument();
    expect(screen.getByText(/Adventure Edition • Page 1/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Next Page/i }));
    expect(screen.getByText("Page 2 of 4")).toBeInTheDocument();
    expect(screen.getByText("Page 2")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Next Page/i }));
    expect(screen.getByText("Page 3 of 4")).toBeInTheDocument();
    expect(screen.getByText("Day 2 — 2026-12-11")).toBeInTheDocument();

    const downloadButtons = screen.getAllByRole("button", { name: /Download PDF/i });
    fireEvent.click(downloadButtons[downloadButtons.length - 1]);
    await waitFor(() => {
      expect(pdfSpy).toHaveBeenCalledWith("jwt-1", "trip-1", "j-1", "Kyoto Journey.pdf");
    });
  });
});
