import React from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client.js";
import MemoryGallery from "./MemoryGallery.jsx";

describe("MemoryGallery day-wise media organization", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, "fetchAuthenticatedMediaBlobUrl").mockResolvedValue(null);
    vi.spyOn(apiClient, "fetchMemoryAnalysis").mockRejectedValue(new Error("Not found"));
    vi.spyOn(apiClient, "fetchEmbeddingStatus").mockResolvedValue({
      trip_id: "trip-goa",
      model_name: "sentence-transformers/all-MiniLM-L6-v2",
      indexed_memories: 0,
      faiss_total_vectors: 0,
      synchronized: true,
      total_memories: 0,
      missing_embeddings: 0,
      index_available: true,
    });
  });

  it("displays only photos and videos grouped chronologically by day, hides standalone notes, and shows fallback for missing captions", async () => {
    const trip = {
      id: "trip-goa",
      title: "FamilyTrip",
      start_date: "2026-12-17",
      end_date: "2026-12-19",
    };

    const memories = [
      {
        id: "m-day1-late",
        trip_id: "trip-goa",
        memory_type: "photo",
        original_filename: "sunset.jpg",
        caption: "Sunset over the Arabian Sea",
        trip_day_number: 1,
        trip_day_date: "2026-12-17",
        metadata: {},
        created_at: "2026-12-17T18:00:00Z",
      },
      {
        id: "m-day1-early",
        trip_id: "trip-goa",
        memory_type: "photo",
        original_filename: "sunrise.jpg",
        caption: "Early morning walk",
        trip_day_number: 1,
        trip_day_date: "2026-12-17",
        metadata: { captured_at: "2026-12-17T07:00:00" },
        created_at: "2026-12-18T10:00:00Z",
      },
      {
        id: "m-day3-vid",
        trip_id: "trip-goa",
        memory_type: "video",
        original_filename: "waves.mp4",
        caption: "Waves on the beach",
        trip_day_number: 3,
        trip_day_date: "2026-12-19",
        metadata: { frames: [{ storage_path: "u/t/frames/f0.jpg" }] },
        created_at: "2026-12-19T12:00:00Z",
      },
      {
        id: "m-legacy-photo",
        trip_id: "trip-goa",
        memory_type: "photo",
        original_filename: "old_photo.jpg",
        metadata: {},
        created_at: "2026-12-16T09:00:00Z",
      },
      {
        id: "m-old-standalone-note",
        trip_id: "trip-goa",
        memory_type: "note",
        title: "Old Standalone Note",
        note_text: "Should remain hidden in gallery",
        trip_day_number: 1,
        trip_day_date: "2026-12-17",
        metadata: {},
        created_at: "2026-12-17T08:00:00Z",
      },
    ];

    vi.spyOn(apiClient, "fetchMemories").mockResolvedValue(memories);

    render(<MemoryGallery token="test-jwt" selectedTrip={trip} onNavigate={vi.fn()} />);

    const day1Section = await screen.findByRole("region", {
      name: "Day 1 – 17 December 2026",
    });
    const day2Section = screen.getByRole("region", {
      name: "Day 2 – 18 December 2026",
    });
    const day3Section = screen.getByRole("region", {
      name: "Day 3 – 19 December 2026",
    });
    const unassignedSection = screen.getByRole("region", {
      name: "Unassigned Memories",
    });

    // Standalone note is hidden from gallery cards
    expect(screen.queryByText("Old Standalone Note")).not.toBeInTheDocument();
    expect(screen.queryByText("Should remain hidden in gallery")).not.toBeInTheDocument();

    expect(within(day1Section).getByText("2 memories")).toBeInTheDocument();
    expect(within(day1Section).getByText("Early morning walk")).toBeInTheDocument();
    expect(within(day1Section).getByText("Sunset over the Arabian Sea")).toBeInTheDocument();
    expect(within(day2Section).getByText("0 memories")).toBeInTheDocument();
    expect(within(day3Section).getByText("1 memory")).toBeInTheDocument();
    expect(within(day3Section).getByText("Waves on the beach")).toBeInTheDocument();

    // Older media without caption displays "Caption not available"
    expect(within(unassignedSection).getByText("old_photo.jpg")).toBeInTheDocument();
    expect(within(unassignedSection).getByText("Caption not available")).toBeInTheDocument();

    // Day 1 media sorted chronologically by captured_at (07:00) before created_at (18:00)
    const day1Headings = within(day1Section).getAllByRole("heading", { level: 4 });
    expect(day1Headings.map((h) => h.textContent)).toEqual([
      "sunrise.jpg",
      "sunset.jpg",
    ]);
  });

  it("hides empty day sections when filtering by photo or video", async () => {
    const trip = {
      id: "trip-goa",
      title: "FamilyTrip",
      start_date: "2026-12-17",
      end_date: "2026-12-19",
    };

    const allMemories = [
      {
        id: "m1",
        trip_id: "trip-goa",
        memory_type: "photo",
        original_filename: "beach.jpg",
        caption: "Sunny beach",
        trip_day_number: 1,
        trip_day_date: "2026-12-17",
        metadata: {},
        created_at: "2026-12-17T10:00:00Z",
      },
      {
        id: "m2",
        trip_id: "trip-goa",
        memory_type: "video",
        original_filename: "waves.mp4",
        caption: "Ocean waves",
        trip_day_number: 3,
        trip_day_date: "2026-12-19",
        metadata: { frames: [{ storage_path: "u/t/frames/f0.jpg" }] },
        created_at: "2026-12-19T18:00:00Z",
      },
    ];

    vi.spyOn(apiClient, "fetchMemories").mockImplementation(async (_t, _id, type) => {
      if (!type) return allMemories;
      return allMemories.filter((m) => m.memory_type === type);
    });

    render(<MemoryGallery token="test-jwt" selectedTrip={trip} onNavigate={vi.fn()} />);

    await screen.findByRole("region", { name: "Day 2 – 18 December 2026" });

    fireEvent.change(screen.getByLabelText("Filter memory type"), {
      target: { value: "video" },
    });

    await waitFor(() => {
      expect(
        screen.queryByRole("region", { name: "Day 1 – 17 December 2026" })
      ).not.toBeInTheDocument();
    });
    expect(
      screen.queryByRole("region", { name: "Day 2 – 18 December 2026" })
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: "Day 3 – 19 December 2026" })
    ).toBeInTheDocument();
  });

  it("loads only the newly selected trip's media and day groups on trip switch", async () => {
    const trip1 = {
      id: "trip-1",
      title: "Goa",
      start_date: "2026-12-17",
      end_date: "2026-12-18",
    };
    const trip2 = {
      id: "trip-2",
      title: "Kyoto",
      start_date: "2025-11-01",
      end_date: "2025-11-01",
    };

    vi.spyOn(apiClient, "fetchMemories").mockImplementation(async (_t, tripId) => {
      if (tripId === "trip-1") {
        return [
          {
            id: "m-goa",
            trip_id: "trip-1",
            memory_type: "photo",
            original_filename: "goa.jpg",
            caption: "Goa Beach",
            trip_day_number: 1,
            trip_day_date: "2026-12-17",
            metadata: {},
            created_at: "2026-12-17T09:00:00Z",
          },
        ];
      }
      return [
        {
          id: "m-kyoto",
          trip_id: "trip-2",
          memory_type: "photo",
          original_filename: "kyoto.jpg",
          caption: "Kyoto Shrine",
          trip_day_number: 1,
          trip_day_date: "2025-11-01",
          metadata: {},
          created_at: "2025-11-01T09:00:00Z",
        },
      ];
    });

    const { rerender } = render(
      <MemoryGallery token="test-jwt" selectedTrip={trip1} onNavigate={vi.fn()} />
    );

    expect(await screen.findByText("Goa Beach")).toBeInTheDocument();

    rerender(<MemoryGallery token="test-jwt" selectedTrip={trip2} onNavigate={vi.fn()} />);

    expect(await screen.findByText("Kyoto Shrine")).toBeInTheDocument();
    expect(screen.queryByText("Goa Beach")).not.toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: "Day 1 – 1 November 2025" })
    ).toBeInTheDocument();
  });

  it("shows confirmation dialog with filename and deletes only the selected memory", async () => {
    const trip = {
      id: "trip-goa",
      title: "FamilyTrip",
      start_date: "2026-12-17",
      end_date: "2026-12-17",
    };

    const memories = [
      {
        id: "m-del",
        trip_id: "trip-goa",
        memory_type: "photo",
        original_filename: "delete_me.jpg",
        caption: "To delete",
        trip_day_number: 1,
        trip_day_date: "2026-12-17",
        metadata: {},
        created_at: "2026-12-17T09:00:00Z",
      },
      {
        id: "m-keep",
        trip_id: "trip-goa",
        memory_type: "photo",
        original_filename: "keep_me.jpg",
        caption: "To keep",
        trip_day_number: 1,
        trip_day_date: "2026-12-17",
        metadata: {},
        created_at: "2026-12-17T10:00:00Z",
      },
    ];

    vi.spyOn(apiClient, "fetchMemories").mockResolvedValue(memories);
    const deleteSpy = vi.spyOn(apiClient, "deleteMemory").mockResolvedValue(null);

    render(<MemoryGallery token="test-jwt" selectedTrip={trip} onNavigate={vi.fn()} />);

    await screen.findByText("delete_me.jpg");
    const deleteButtons = screen.getAllByRole("button", { name: "Delete" });
    fireEvent.click(deleteButtons[0]);

    const dialog = screen.getByRole("dialog", { name: "Confirm delete memory" });
    expect(within(dialog).getByText("delete_me.jpg")).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: "Confirm Delete" }));

    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith("test-jwt", "trip-goa", "m-del");
    });
    expect(screen.queryByText("delete_me.jpg")).not.toBeInTheDocument();
    expect(screen.getByText("keep_me.jpg")).toBeInTheDocument();
    expect(screen.getByText(/Deleted "delete_me\.jpg"\./i)).toBeInTheDocument();
  });

  it("generates AI captions & descriptions, toggles View Full Description, and hides provider names", async () => {
    const trip = {
      id: "trip-goa",
      title: "FamilyTrip",
      start_date: "2026-12-17",
      end_date: "2026-12-17",
    };

    const memories = [
      {
        id: "m-photo",
        trip_id: "trip-goa",
        memory_type: "photo",
        original_filename: "temple.jpg",
        caption: "Morning visit",
        trip_day_number: 1,
        trip_day_date: "2026-12-17",
        metadata: {},
        created_at: "2026-12-17T09:00:00Z",
      },
    ];

    vi.spyOn(apiClient, "fetchMemories").mockResolvedValue(memories);
    const analyzeSpy = vi.spyOn(apiClient, "analyzeMemory").mockResolvedValue({
      id: "an-1",
      memory_id: "m-photo",
      status: "completed",
      result: {
        caption: "Sunlight illuminating an ancient coastal fort.",
        scene_description: "A stone fort overlooking calm blue water at sunrise.",
        buildings_and_landmarks: ["Aguada Fort"],
        natural_elements: ["ocean", "sky"],
        objects_detected: ["stone wall", "lighthouse"],
        activities: ["sightseeing", "walking"],
        possible_location: "Fort Aguada, Goa",
        confidence: "high",
      },
    });

    render(<MemoryGallery token="test-jwt" selectedTrip={trip} onNavigate={vi.fn()} />);

    const genBtn = await screen.findByRole("button", {
      name: "Generate Captions & Descriptions",
    });
    expect(screen.queryByText(/Groq/i)).not.toBeInTheDocument();

    fireEvent.click(genBtn);

    await waitFor(() => {
      expect(analyzeSpy).toHaveBeenCalledWith("test-jwt", "m-photo");
    });

    expect(
      await screen.findByText("Sunlight illuminating an ancient coastal fort.")
    ).toBeInTheDocument();
    expect(
      screen.queryByText("A stone fort overlooking calm blue water at sunrise.")
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "View Full Description" }));

    expect(
      screen.getByText("A stone fort overlooking calm blue water at sunrise.")
    ).toBeInTheDocument();
    expect(screen.getByText(/Aguada Fort/)).toBeInTheDocument();
    expect(screen.getByText(/ocean, sky/)).toBeInTheDocument();
    expect(screen.getByText(/stone wall, lighthouse/)).toBeInTheDocument();
    expect(screen.getByText(/sightseeing, walking/)).toBeInTheDocument();
    expect(screen.getByText(/Fort Aguada, Goa \(high confidence\)/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Regenerate" })).toBeInTheDocument();
  });

  it("integrates semantic search bar, browsing modes, backfill state, results, and clear search", async () => {
    const trip = {
      id: "trip-goa",
      title: "FamilyTrip",
      start_date: "2026-12-17",
      end_date: "2026-12-17",
    };

    const memories = [
      {
        id: "m-wf",
        trip_id: "trip-goa",
        memory_type: "photo",
        original_filename: "img_001.jpg",
        caption: "Lush green waterfall morning",
        trip_day_number: 1,
        trip_day_date: "2026-12-17",
        metadata: {},
        created_at: "2026-12-17T09:00:00Z",
      },
    ];

    vi.spyOn(apiClient, "fetchMemories").mockResolvedValue(memories);
    vi.spyOn(apiClient, "fetchEmbeddingStatus").mockResolvedValue({
      trip_id: "trip-goa",
      model_name: "sentence-transformers/all-MiniLM-L6-v2",
      indexed_memories: 0,
      faiss_total_vectors: 0,
      synchronized: true,
      total_memories: 1,
      missing_embeddings: 1,
      index_available: true,
    });
    const indexSpy = vi.spyOn(apiClient, "indexTripEmbeddings").mockResolvedValue({
      indexed_count: 1,
      updated_count: 0,
      skipped_count: 0,
      removed_count: 0,
      total_vectors: 1,
    });
    const searchSpy = vi
      .spyOn(apiClient, "searchTripMemories")
      .mockResolvedValueOnce({
        trip_id: "trip-goa",
        query: "waterfalls and green nature",
        diagnostic_status: "missing_embeddings",
        indexed_memories: 0,
        total_memories: 1,
        total_results: 0,
        results: [],
      })
      .mockResolvedValueOnce({
        trip_id: "trip-goa",
        query: "waterfalls and green nature",
        diagnostic_status: "ok",
        indexed_memories: 1,
        total_memories: 1,
        total_results: 1,
        results: [
          {
            memory_id: "m-wf",
            trip_id: "trip-goa",
            memory_type: "photo",
            score: 0.78,
            matched_text: "Lush green waterfall morning",
            caption: "Lush green waterfall morning",
            original_filename: "img_001.jpg",
            capture_date: "2026-12-17",
            trip_day_number: 1,
            trip_day_date: "2026-12-17",
            location_name: "Dudhsagar",
          },
        ],
      });

    render(<MemoryGallery token="test-jwt" selectedTrip={trip} onNavigate={vi.fn()} />);

    const searchInput = await screen.findByPlaceholderText(
      "Search your memories... e.g. waterfalls, mountains, food, temples"
    );
    expect(screen.getByRole("tab", { name: "Browse Memories" })).toHaveAttribute("aria-selected", "true");

    fireEvent.change(searchInput, { target: { value: "waterfalls and green nature" } });
    fireEvent.click(screen.getByRole("button", { name: /^Search$/i }));

    await waitFor(() => {
      expect(searchSpy).toHaveBeenCalledWith("test-jwt", "trip-goa", "waterfalls and green nature", 12);
    });
    expect(await screen.findByText("Existing memories are not indexed yet")).toBeInTheDocument();

    const indexButtons = screen.getAllByRole("button", { name: /Index my existing memories/i });
    fireEvent.click(indexButtons[indexButtons.length - 1]);

    await waitFor(() => {
      expect(indexSpy).toHaveBeenCalledWith("test-jwt", "trip-goa");
    });

    expect(await screen.findByRole("region", { name: "Semantic search results" })).toBeInTheDocument();
    expect(screen.getByText(/Dudhsagar/)).toBeInTheDocument();
    expect(screen.getByText("0.78")).toBeInTheDocument();

    // Clear search returns to Browse Memories day-wise gallery
    fireEvent.click(screen.getByRole("button", { name: "Clear Search" }));
    expect(screen.getByRole("tab", { name: "Browse Memories" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("region", { name: "Day 1 – 17 December 2026" })).toBeInTheDocument();
  });
});
