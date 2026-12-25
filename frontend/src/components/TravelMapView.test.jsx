import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import TravelMapView from "./TravelMapView.jsx";
import * as apiClient from "../api/client.js";

const mockSetView = vi.fn();

vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => <div data-testid="leaflet-map">{children}</div>,
  TileLayer: () => <div data-testid="osm-tile-layer" />,
  Marker: ({ children }) => <div data-testid="map-marker">{children}</div>,
  Popup: ({ children }) => <div data-testid="map-popup">{children}</div>,
  useMap: () => ({ setView: mockSetView }),
}));

describe("TravelMapView", () => {
  it("renders empty state when trip has no GPS coordinates", async () => {
    vi.spyOn(apiClient, "fetchTripMap").mockResolvedValue({
      trip: {
        id: "trip-1",
        title: "Empty Map Trip",
        destination: "Kyoto",
        start_date: "2026-12-10",
        end_date: "2026-12-12",
      },
      center: null,
      markers: [],
      nearby_groups: [],
      unlocated_memories: [
        {
          memory_id: "mem-1",
          memory_type: "photo",
          location_name: "Gion",
          location_source: "ai_suggestion",
          verification_status: "unverified",
          gps_status: "missing",
          thumbnail_url: "/api/trips/trip-1/memories/mem-1/media",
          capture_date: "2026-12-10",
          caption: "Wooden street",
          scene_description: "Street",
          activity_category: "Sightseeing",
          original_filename: "street.jpg",
          title: null,
        },
      ],
      total_markers: 0,
      total_unlocated: 1,
    });

    render(<TravelMapView token="test-token" tripId="trip-1" />);

    expect(await screen.findByText(/No GPS coordinates available/i)).toBeInTheDocument();
    expect(screen.getByText(/AI suggested: Gion \(unverified\)/i)).toBeInTheDocument();
  });

  it("renders markers and submits manual location entry", async () => {
    vi.spyOn(apiClient, "fetchAuthenticatedMediaBlobUrl").mockResolvedValue(null);
    vi.spyOn(apiClient, "fetchTripMap").mockResolvedValue({
      trip: {
        id: "trip-1",
        title: "Kyoto Trip",
        destination: "Kyoto",
        start_date: "2026-12-10",
        end_date: "2026-12-12",
      },
      center: { latitude: 35.0116, longitude: 135.7681 },
      markers: [
        {
          memory_id: "mem-gps",
          memory_type: "photo",
          latitude: 35.0116,
          longitude: 135.7681,
          altitude: null,
          location_name: "Kyoto Center",
          location_source: "exif_gps",
          verification_status: "verified",
          thumbnail_url: "/api/trips/trip-1/memories/mem-gps/media",
          capture_date: "2026-12-10",
          caption: "Temple gate",
          scene_description: "Temple",
          activity_category: "Architecture",
          original_filename: "temple.jpg",
          title: null,
        },
      ],
      nearby_groups: [
        {
          group_id: "nearby-1",
          center_latitude: 35.0116,
          center_longitude: 135.7681,
          memory_count: 1,
          memory_ids: ["mem-gps"],
          markers: [],
        },
      ],
      unlocated_memories: [],
      total_markers: 1,
      total_unlocated: 0,
    });
    const saveSpy = vi.spyOn(apiClient, "saveManualLocation").mockResolvedValue({});

    render(<TravelMapView token="test-token" tripId="trip-1" />);

    expect(await screen.findByTestId("leaflet-map")).toBeInTheDocument();
    expect(screen.getByTestId("map-marker")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Select memory for manual location"), {
      target: { value: "mem-gps" },
    });
    fireEvent.change(screen.getByPlaceholderText("Latitude (-90 to 90)"), {
      target: { value: "35.02" },
    });
    fireEvent.change(screen.getByPlaceholderText("Longitude (-180 to 180)"), {
      target: { value: "135.77" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Location" }));

    await waitFor(() => {
      expect(saveSpy).toHaveBeenCalledWith("test-token", "trip-1", "mem-gps", {
        latitude: 35.02,
        longitude: 135.77,
        location_name: null,
        confirm: true,
        replace_verified_gps: false,
      });
    });
  });

  it("recenters the map when center coordinates change across trips or filters", async () => {
    mockSetView.mockClear();
    vi.spyOn(apiClient, "fetchAuthenticatedMediaBlobUrl").mockResolvedValue(null);
    const fetchMapSpy = vi
      .spyOn(apiClient, "fetchTripMap")
      .mockResolvedValueOnce({
        trip: {
          id: "trip-1",
          title: "Kyoto Trip",
          destination: "Kyoto",
          start_date: "2026-12-10",
          end_date: "2026-12-12",
        },
        center: { latitude: 35.0116, longitude: 135.7681 },
        markers: [],
        nearby_groups: [],
        unlocated_memories: [],
        total_markers: 1,
        total_unlocated: 0,
      })
      .mockResolvedValueOnce({
        trip: {
          id: "trip-2",
          title: "Tokyo Trip",
          destination: "Tokyo",
          start_date: "2026-12-13",
          end_date: "2026-12-15",
        },
        center: { latitude: 35.6762, longitude: 139.6503 },
        markers: [],
        nearby_groups: [],
        unlocated_memories: [],
        total_markers: 1,
        total_unlocated: 0,
      });

    const { rerender } = render(<TravelMapView token="test-token" tripId="trip-1" />);

    await waitFor(() => {
      expect(mockSetView).toHaveBeenCalledWith([35.0116, 135.7681]);
    });

    rerender(<TravelMapView token="test-token" tripId="trip-2" />);

    await waitFor(() => {
      expect(fetchMapSpy).toHaveBeenCalledTimes(2);
      expect(mockSetView).toHaveBeenCalledWith([35.6762, 139.6503]);
    });
  });
});
