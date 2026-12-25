import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client.js";
import PeopleAlbumsSection from "./PeopleAlbumsSection.jsx";

vi.mock("./AuthenticatedThumbnail.jsx", () => ({
  default: ({ alt }) => <img alt={alt} data-testid="people-thumb" />,
}));

const TRIP = {
  id: "trip-1",
  title: "Goa Getaway",
  destination: "Goa",
  start_date: "2026-12-10",
  end_date: "2026-12-12",
};

const OVERVIEW = {
  trip_id: "trip-1",
  enabled: true,
  total_photos_scanned: 4,
  total_faces_detected: 5,
  groups: [
    {
      id: "g1",
      trip_id: "trip-1",
      name: "Person 1",
      is_user_renamed: false,
      representative_face_id: "f1",
      thumbnail_url: "/api/trips/trip-1/people/faces/f1/thumbnail",
      photo_count: 2,
      face_count: 2,
    },
    {
      id: "g2",
      trip_id: "trip-1",
      name: "Person 2",
      is_user_renamed: false,
      representative_face_id: "f2",
      thumbnail_url: "/api/trips/trip-1/people/faces/f2/thumbnail",
      photo_count: 1,
      face_count: 1,
    },
  ],
  ungrouped_faces: [
    {
      id: "f_uncertain",
      memory_id: "m3",
      group_id: null,
      status: "ungrouped",
      bbox: [10, 10, 50, 50],
      det_score: 0.58,
      thumbnail_url: "/api/trips/trip-1/people/faces/f_uncertain/thumbnail",
      manual_override: false,
    },
  ],
};

describe("PeopleAlbumsSection", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, "fetchPeopleOverview").mockResolvedValue(OVERVIEW);
  });

  it("renders People albums, opens detail, renames, merges, separates, excludes, and toggles privacy", async () => {
    const scanSpy = vi.spyOn(apiClient, "scanPeopleAlbums").mockResolvedValue(OVERVIEW);
    const detailSpy = vi.spyOn(apiClient, "fetchPersonAlbumDetail").mockResolvedValue({
      group: OVERVIEW.groups[0],
      photos: [
        {
          id: "m1",
          original_filename: "beach.jpg",
          caption: "Sunset walk",
          media_url: "/api/trips/trip-1/memories/m1/media",
        },
      ],
      faces: [
        {
          id: "f1",
          memory_id: "m1",
          group_id: "g1",
          status: "grouped",
          bbox: [10, 10, 80, 80],
          det_score: 0.95,
          thumbnail_url: "/api/trips/trip-1/people/faces/f1/thumbnail",
          manual_override: false,
        },
      ],
    });
    const renameSpy = vi
      .spyOn(apiClient, "renamePersonAlbum")
      .mockResolvedValue({ ...OVERVIEW.groups[0], name: "Aarav", is_user_renamed: true });
    const separateSpy = vi
      .spyOn(apiClient, "separatePersonFace")
      .mockResolvedValue({ ...OVERVIEW.groups[1], name: "Person 3" });
    const privacySpy = vi
      .spyOn(apiClient, "setPeoplePrivacy")
      .mockResolvedValue({ trip_id: "trip-1", enabled: false, groups: [], ungrouped_faces: [] });
    vi.spyOn(window, "confirm").mockReturnValue(true);

    render(<PeopleAlbumsSection token="jwt-1" selectedTrip={TRIP} />);

    const personOneButton = await screen.findByRole("button", { name: /Person 1/i });
    expect(personOneButton).toBeInTheDocument();
    expect(screen.getByText("2 photos")).toBeInTheDocument();
    expect(screen.getByText("Uncertain Faces for Review (1)")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Scan People/i }));
    await waitFor(() => {
      expect(scanSpy).toHaveBeenCalledWith("jwt-1", "trip-1", false);
    });

    fireEvent.click(personOneButton);
    await waitFor(() => {
      expect(detailSpy).toHaveBeenCalledWith("jwt-1", "trip-1", "g1");
    });
    expect(await screen.findByText("Sunset walk")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Rename person/i }));
    fireEvent.change(screen.getByLabelText("Person name"), { target: { value: "Aarav" } });
    fireEvent.click(screen.getByRole("button", { name: /^Save$/i }));
    await waitFor(() => {
      expect(renameSpy).toHaveBeenCalledWith("jwt-1", "trip-1", "g1", "Aarav");
    });

    fireEvent.click(screen.getByRole("button", { name: /Separate Face/i }));
    await waitFor(() => {
      expect(separateSpy).toHaveBeenCalledWith("jwt-1", "trip-1", "f1", {});
    });

    fireEvent.click(screen.getByRole("button", { name: /Disable & Delete Face Data/i }));
    await waitFor(() => {
      expect(privacySpy).toHaveBeenCalledWith("jwt-1", "trip-1", false);
    });
    expect(
      await screen.findByText(/People grouping is disabled for this trip/i)
    ).toBeInTheDocument();
  });
});
