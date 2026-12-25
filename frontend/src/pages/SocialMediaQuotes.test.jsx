import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client.js";
import SocialMediaQuotes from "./SocialMediaQuotes.jsx";

describe("SocialMediaQuotes (Social Media Studio)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, "fetchAuthenticatedMediaBlobUrl").mockResolvedValue("blob:mock-photo");
    if (!URL.revokeObjectURL) {
      URL.revokeObjectURL = vi.fn();
    }
  });

  it("selects a gallery photo, generates themed content, switches preview, saves, reopens, and deletes", async () => {
    const galleryPhoto = {
      id: "photo-1",
      trip_id: "trip-1",
      memory_type: "photo",
      original_filename: "sunset.jpg",
      trip_day_date: "2026-12-17",
      metadata: { location_name: "Palolem Beach" },
    };

    vi.spyOn(apiClient, "fetchMemories").mockResolvedValue([galleryPhoto]);
    vi.spyOn(apiClient, "fetchSavedSocialPosts").mockResolvedValue([]);

    const genSpy = vi.spyOn(apiClient, "generatePhotoSocialContent").mockResolvedValue({
      trip_id: "trip-1",
      memory_id: "photo-1",
      theme: "adventure",
      platform: "instagram",
      model: "llama-3.3-70b-versatile",
      creative_titles: ["Chasing Palolem Sunsets"],
      captions: ["Golden waves along Palolem Beach."],
      hashtags: ["#Palolem", "#Adventure"],
      quotes: ["Follow the sun to the shore."],
      photo_description: "A warm sunset over calm ocean waves at Palolem Beach.",
      photo_filename: "sunset.jpg",
      photo_date: "2026-12-17",
      photo_location: "Palolem Beach",
      trip_title: "FamilyTrip",
    });

    const saveSpy = vi.spyOn(apiClient, "saveSocialPost").mockResolvedValue({
      id: "post-1",
      user_id: "u1",
      trip_id: "trip-1",
      memory_id: "photo-1",
      theme: "adventure",
      platform: "instagram",
      creative_titles: ["Edited Palolem Title"],
      captions: ["Golden waves along Palolem Beach."],
      hashtags: ["#Palolem", "#Adventure"],
      quotes: ["Follow the sun to the shore."],
      photo_description: "A warm sunset over calm ocean waves at Palolem Beach.",
      photo_filename: "sunset.jpg",
      photo_date: "2026-12-17",
      photo_location: "Palolem Beach",
      trip_title: "FamilyTrip",
      model: "llama-3.3-70b-versatile",
      created_at: "2026-12-17T18:00:00Z",
      updated_at: "2026-12-17T18:00:00Z",
    });

    const delSpy = vi.spyOn(apiClient, "deleteSavedSocialPost").mockResolvedValue(null);

    const trip = {
      id: "trip-1",
      title: "FamilyTrip",
      destination: "Goa",
      start_date: "2026-12-17",
      end_date: "2026-12-19",
    };

    render(<SocialMediaQuotes token="test-jwt" selectedTrip={trip} onNavigate={vi.fn()} />);

    expect(await screen.findByText("Social Media Studio")).toBeInTheDocument();

    // Open gallery picker & select photo
    fireEvent.click(screen.getByRole("button", { name: /Select from Memory Gallery/i }));
    fireEvent.click(await screen.findByRole("button", { name: /sunset\.jpg/i }));

    expect(await screen.findByText(/Date: 2026-12-17/i)).toBeInTheDocument();

    // Select Adventure theme and generate
    fireEvent.click(screen.getByRole("button", { name: /Adventure/i }));
    fireEvent.click(screen.getByRole("button", { name: /Generate Content/i }));

    await waitFor(() => {
      expect(genSpy).toHaveBeenCalledWith("test-jwt", "trip-1", {
        memory_id: "photo-1",
        theme: "adventure",
        platform: "instagram",
      });
    });

    expect(await screen.findByDisplayValue("Chasing Palolem Sunsets")).toBeInTheDocument();
    expect(
      screen.getByDisplayValue("A warm sunset over calm ocean waves at Palolem Beach.")
    ).toBeInTheDocument();

    // Switch preview to Facebook
    fireEvent.click(screen.getByRole("button", { name: "Facebook Preview" }));
    expect(screen.getByText("Like")).toBeInTheDocument();

    // Edit title & Copy All
    fireEvent.change(screen.getByDisplayValue("Chasing Palolem Sunsets"), {
      target: { value: "Edited Palolem Title" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Copy All" }));
    expect(await screen.findByText("All generated content copied.")).toBeInTheDocument();

    // Save post -> appears in My Created Posts
    fireEvent.click(screen.getByRole("button", { name: /Save Post/i }));
    await waitFor(() => {
      expect(saveSpy).toHaveBeenCalled();
    });
    expect(await screen.findByText("My Created Posts (1)")).toBeInTheDocument();

    // Delete saved post
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => {
      expect(delSpy).toHaveBeenCalledWith("test-jwt", "trip-1", "post-1");
    });
    expect(await screen.findByText("My Created Posts (0)")).toBeInTheDocument();
  });
});
