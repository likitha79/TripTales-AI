import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client.js";
import Timeline from "./Timeline.jsx";

vi.mock("../components/AuthenticatedThumbnail.jsx", () => ({
  default: ({ alt, className }) => (
    <img alt={alt} className={className} data-testid="album-thumb" />
  ),
}));

const TRIP_GOA = {
  id: "trip-goa",
  title: "Goa Getaway",
  destination: "Goa",
  start_date: "2026-12-10",
  end_date: "2026-12-12",
};

const MEMORIES_GOA = [
  {
    id: "m1",
    trip_id: "trip-goa",
    memory_type: "photo",
    original_filename: "waterfall.jpg",
    caption: "Morning at Dudhsagar",
    trip_day_date: "2026-12-10",
    metadata: {},
  },
  {
    id: "m2",
    trip_id: "trip-goa",
    memory_type: "photo",
    original_filename: "lunch.jpg",
    caption: "Seafood thali",
    trip_day_date: "2026-12-11",
    metadata: {},
  },
];

const ORG_GOA = {
  trip_id: "trip-goa",
  memory_count: 2,
  timeline: [
    {
      day_number: 1,
      label: "Day 1",
      memories: [{ memory_id: "m1" }],
    },
  ],
  location_groups: [
    {
      group_id: "loc-1",
      label: "Dudhsagar Falls",
      is_location_known: true,
      memory_count: 1,
      memory_ids: ["m1", "m1"], // duplicate ID to test deduplication
    },
    {
      group_id: "loc-unknown",
      label: "Unknown",
      is_location_known: false,
      memory_count: 1,
      memory_ids: ["m2"],
    },
  ],
  category_groups: [
    { category: "Nature", memories: [{ memory_id: "m1" }] },
    { category: "Food", memories: [{ memory_id: "m2" }] },
    { category: "Uncategorized", memories: [{ memory_id: "m2" }] },
  ],
  albums: [
    {
      album_id: "day-1",
      title: "Day 1 Memories",
      album_type: "day",
      memory_count: 1,
      memory_ids: ["m1"],
    },
    {
      album_id: "day-2",
      title: "Day 2 Memories",
      album_type: "day",
      memory_count: 1,
      memory_ids: ["m2"],
    },
  ],
  duplicates: {
    exact_duplicate_group_count: 1,
    exact_duplicate_groups: [{ group_id: "dup-1", memory_ids: ["m1", "m2"] }],
  },
};

describe("Albums page (simplified from Timeline & Albums)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, "fetchPeopleOverview").mockResolvedValue({
      trip_id: "trip-goa",
      enabled: true,
      groups: [
        {
          id: "p1",
          trip_id: "trip-goa",
          name: "Person 1",
          is_user_renamed: false,
          representative_face_id: "f1",
          thumbnail_url: "/api/trips/trip-goa/people/faces/f1/thumbnail",
          photo_count: 1,
          face_count: 1,
        },
      ],
      ungrouped_faces: [],
      total_photos_scanned: 2,
      total_faces_detected: 1,
    });
  });

  it("displays People, Places, and thematic albums while removing Timeline, Day albums, Duplicate Detection, and Re-organize", async () => {
    vi.spyOn(apiClient, "fetchMemories").mockResolvedValue(MEMORIES_GOA);
    vi.spyOn(apiClient, "fetchOrganization").mockResolvedValue(ORG_GOA);

    render(<Timeline token="jwt-1" selectedTrip={TRIP_GOA} onNavigate={vi.fn()} />);

    expect(await screen.findByRole("heading", { name: "Albums" })).toBeInTheDocument();
    expect(await screen.findByText("Dudhsagar Falls")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Nature/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Food/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Person 1/i })).toBeInTheDocument();

    // Removed sections must NOT appear
    expect(screen.queryByText(/Timeline & Albums/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Chronological Timeline/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Day 1 Memories/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Day 2 Memories/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Duplicate Detection/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Re-organize/i })).not.toBeInTheDocument();
    expect(screen.queryByText("Uncategorized")).not.toBeInTheDocument();

    // Clicking a Place album opens its deduplicated photos (1 memory, not 2)
    fireEvent.click(screen.getByRole("button", { name: /Dudhsagar Falls/i }));
    const albumRegion = await screen.findByRole("region", { name: "Dudhsagar Falls album" });
    expect(albumRegion).toBeInTheDocument();
    expect(screen.getByText("1 item")).toBeInTheDocument();
    expect(screen.getByText("Morning at Dudhsagar")).toBeInTheDocument();

    // Back to Albums returns to the grid
    fireEvent.click(screen.getByRole("button", { name: /Back to Albums/i }));
    expect(await screen.findByRole("region", { name: "Places albums" })).toBeInTheDocument();
  });

  it("shows a helpful empty state when no places or thematic albums exist for the trip", async () => {
    vi.spyOn(apiClient, "fetchMemories").mockResolvedValue([]);
    vi.spyOn(apiClient, "fetchOrganization").mockResolvedValue(null);

    render(<Timeline token="jwt-1" selectedTrip={TRIP_GOA} onNavigate={vi.fn()} />);

    expect(
      await screen.findByText("No places or thematic albums yet")
    ).toBeInTheDocument();
  });

  it("isolates albums per selected trip when switching trips", async () => {
    const fetchOrgSpy = vi
      .spyOn(apiClient, "fetchOrganization")
      .mockResolvedValueOnce(ORG_GOA)
      .mockResolvedValueOnce({
        trip_id: "trip-kyoto",
        memory_count: 1,
        location_groups: [
          {
            group_id: "loc-kyoto",
            label: "Kiyomizu Temple",
            is_location_known: true,
            memory_count: 1,
            memory_ids: ["mk1"],
          },
        ],
        category_groups: [],
        albums: [],
      });

    vi.spyOn(apiClient, "fetchMemories")
      .mockResolvedValueOnce(MEMORIES_GOA)
      .mockResolvedValueOnce([
        {
          id: "mk1",
          trip_id: "trip-kyoto",
          memory_type: "photo",
          original_filename: "temple.jpg",
          caption: "Kyoto temple",
          metadata: {},
        },
      ]);

    const { rerender } = render(
      <Timeline token="jwt-1" selectedTrip={TRIP_GOA} onNavigate={vi.fn()} />
    );
    expect(await screen.findByText("Dudhsagar Falls")).toBeInTheDocument();

    rerender(
      <Timeline
        token="jwt-1"
        selectedTrip={{
          id: "trip-kyoto",
          title: "Kyoto Trip",
          destination: "Kyoto",
          start_date: "2026-12-15",
          end_date: "2026-12-17",
        }}
        onNavigate={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(fetchOrgSpy).toHaveBeenCalledWith("jwt-1", "trip-kyoto");
    });
    expect(await screen.findByText("Kiyomizu Temple")).toBeInTheDocument();
    expect(screen.queryByText("Dudhsagar Falls")).not.toBeInTheDocument();
  });
});
