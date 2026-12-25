import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import SemanticSearch from "./SemanticSearch.jsx";
import * as apiClient from "../api/client.js";

const TRIP = {
  id: "trip-1",
  title: "Autumn in Kyoto",
  destination: "Kyoto",
  start_date: "2026-12-10",
  end_date: "2026-12-12",
};

describe("SemanticSearch", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("loads status, indexes memories, and renders semantic search results", async () => {
    vi.spyOn(apiClient, "fetchAuthenticatedMediaBlobUrl").mockResolvedValue(null);
    vi.spyOn(apiClient, "fetchEmbeddingStatus").mockResolvedValue({
      trip_id: "trip-1",
      model_name: "sentence-transformers/all-MiniLM-L6-v2",
      indexed_memories: 1,
      faiss_total_vectors: 1,
      synchronized: true,
    });
    const indexSpy = vi.spyOn(apiClient, "indexTripEmbeddings").mockResolvedValue({
      indexed_count: 1,
      updated_count: 0,
      skipped_count: 0,
      removed_count: 0,
      total_vectors: 1,
    });
    const searchSpy = vi.spyOn(apiClient, "searchTripMemories").mockResolvedValue({
      trip_id: "trip-1",
      query: "autumn temple",
      model_name: "sentence-transformers/all-MiniLM-L6-v2",
      top_k: 5,
      total_results: 1,
      results: [
        {
          memory_id: "mem-1",
          trip_id: "trip-1",
          memory_type: "photo",
          score: 0.912,
          matched_text: "Autumn temple gate in Kyoto. | Landmarks: Temple Gate",
          caption: "Autumn temple gate in Kyoto.",
          title: null,
          original_filename: "temple.jpg",
          capture_date: "2026-12-10",
          thumbnail_url: "/api/trips/trip-1/memories/mem-1/media",
          location_name: "Kiyomizu",
        },
      ],
    });

    render(<SemanticSearch token="jwt" selectedTrip={TRIP} onNavigate={vi.fn()} />);

    expect(await screen.findByText(/1 indexed/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Index Memories" }));
    await waitFor(() => {
      expect(indexSpy).toHaveBeenCalledWith("jwt", "trip-1");
    });

    fireEvent.change(screen.getByPlaceholderText(/peaceful temple/i), {
      target: { value: "autumn temple" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    expect(await screen.findByText("Autumn temple gate in Kyoto.")).toBeInTheDocument();
    expect(screen.getByText("Score: 0.912")).toBeInTheDocument();
    expect(screen.getByText("Location: Kiyomizu")).toBeInTheDocument();
    expect(searchSpy).toHaveBeenCalledWith("jwt", "trip-1", "autumn temple", 5);
  });

  it("displays error state when search fails", async () => {
    vi.spyOn(apiClient, "fetchEmbeddingStatus").mockResolvedValue({
      trip_id: "trip-1",
      model_name: "sentence-transformers/all-MiniLM-L6-v2",
      indexed_memories: 0,
      faiss_total_vectors: 0,
      synchronized: true,
    });
    vi.spyOn(apiClient, "searchTripMemories").mockRejectedValue(
      new Error("Embedding model unavailable")
    );

    render(<SemanticSearch token="jwt" selectedTrip={TRIP} onNavigate={vi.fn()} />);
    await screen.findByText(/0 indexed/i);

    fireEvent.change(screen.getByPlaceholderText(/peaceful temple/i), {
      target: { value: "tea" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Embedding model unavailable");
  });
});
