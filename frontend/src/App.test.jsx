import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App.jsx";
import * as apiClient from "./api/client.js";

vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => <div data-testid="leaflet-map">{children}</div>,
  TileLayer: () => <div data-testid="osm-tile-layer" />,
  Marker: ({ children }) => <div data-testid="map-marker">{children}</div>,
  Popup: ({ children }) => <div data-testid="map-popup">{children}</div>,
  useMap: () => ({ setView: vi.fn() }),
}));

describe("App navigation and core flows", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("clears expired token on 401 and prompts user to sign in again", async () => {
    localStorage.setItem("triptales_token", "expired-jwt");
    const err401 = new Error("Authentication token has expired.");
    err401.status = 401;
    vi.spyOn(apiClient, "fetchCurrentUser").mockRejectedValue(err401);
    vi.spyOn(apiClient, "fetchTrips").mockResolvedValue([]);

    render(<App />);

    expect(
      await screen.findByText(/Your session has expired\. Please sign in again\./i)
    ).toBeInTheDocument();
    expect(localStorage.getItem("triptales_token")).toBeNull();
  });

  it("signs in, renders dashboard, and navigates to Stories and Journal PDF export", async () => {
    vi.spyOn(apiClient, "loginUser").mockResolvedValue({ access_token: "valid-jwt" });
    vi.spyOn(apiClient, "fetchCurrentUser").mockResolvedValue({
      id: "user-1",
      full_name: "Alice Traveler",
      email: "alice@example.com",
    });
    vi.spyOn(apiClient, "fetchTrips").mockResolvedValue([
      {
        id: "trip-1",
        title: "Autumn in Kyoto",
        destination: "Kyoto, Japan",
        start_date: "2026-12-10",
        end_date: "2026-12-12",
        description: "Temples and tea.",
      },
    ]);
    vi.spyOn(apiClient, "fetchMemories").mockResolvedValue([]);
    vi.spyOn(apiClient, "fetchSavedSocialPosts").mockResolvedValue([]);
    vi.spyOn(apiClient, "fetchHighlights").mockResolvedValue({
      total_accepted: 2,
      total_recommended: 3,
      days: [],
    });
    vi.spyOn(apiClient, "fetchStories").mockResolvedValue([]);
    vi.spyOn(apiClient, "fetchCreativeKit").mockResolvedValue({
      trip_id: "trip-1",
      creative_titles: ["Autumn Reflections"],
      instagram_posts: [{ tone: "warm", text: "Kyoto mornings." }],
      facebook_posts: [],
      short_captions: [],
      hashtags: ["#Kyoto"],
      quotes: [],
      closing_messages: [],
    });
    vi.spyOn(apiClient, "fetchJournals").mockResolvedValue([
      {
        id: "journal-1",
        trip_id: "trip-1",
        trip_title: "Autumn in Kyoto",
        destination: "Kyoto, Japan",
        start_date: "2026-12-10",
        end_date: "2026-12-12",
        cover_title: "Kyoto Keepsake",
        introduction: "Notes from Kyoto",
        theme: "classic",
        cover_photo_memory_id: null,
        cover_photo_url: null,
        chapters: [],
        total_chapters: 0,
        total_photos: 0,
        status: "draft",
      },
    ]);
    const pdfSpy = vi.spyOn(apiClient, "downloadJournalPdf").mockResolvedValue();

    render(<App />);

    fireEvent.change(screen.getByPlaceholderText("Email address"), {
      target: { value: "alice@example.com" },
    });
    fireEvent.change(screen.getByPlaceholderText("Password"), {
      target: { value: "Password123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign In" }));

    expect(await screen.findByText("Autumn in Kyoto")).toBeInTheDocument();
    expect(screen.getByText("Alice Traveler")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "AI Travel Stories" }));
    expect(await screen.findByText("AI Travel Storytelling")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Digital Journal" }));
    expect(await screen.findByText("Digital Travel Journal & PDF Export")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));
    await waitFor(() => {
      expect(pdfSpy).toHaveBeenCalledWith("valid-jwt", "trip-1", "journal-1", "Kyoto Keepsake.pdf");
    });

    // Verify sidebar is fixed, full-height, non-scrollable, excludes Travel Map, and navigates to Social Media & Quotes
    const sidebar = screen.getByRole("complementary", { name: "Primary navigation" });
    expect(sidebar.className).toContain("fixed");
    expect(sidebar.className).toContain("h-screen");
    expect(sidebar.className).toContain("overflow-hidden");
    expect(screen.queryByRole("button", { name: "Travel Map" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Semantic Search" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Social Media & Quotes" }));
    expect(await screen.findByText("Social Media Studio")).toBeInTheDocument();
  });
});
