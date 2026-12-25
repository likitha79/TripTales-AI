import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client.js";
import Stories from "./Stories.jsx";

describe("Stories focused travel storytelling", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, "fetchStories").mockResolvedValue([]);
    vi.spyOn(apiClient, "fetchMemories").mockResolvedValue([]);
  });

  it("renders travel story generation without social media & quotes section", async () => {
    const genSpy = vi.spyOn(apiClient, "generateStory").mockResolvedValue({
      id: "story-1",
      title: "Goa Memories",
      content: "A peaceful evening by the shore.",
      writing_style: "simple_personal_diary",
      version: 1,
      is_selected: true,
    });

    const trip = {
      id: "trip-1",
      title: "FamilyTrip",
      destination: "Goa",
      start_date: "2026-12-17",
      end_date: "2026-12-19",
    };

    render(<Stories token="test-jwt" selectedTrip={trip} onNavigate={vi.fn()} />);

    expect(await screen.findByText("AI Travel Storytelling")).toBeInTheDocument();
    expect(
      screen.queryByText(/Social Media Posts, Creative Titles & Quotations/i)
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/Generate Photo Captions/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Generate Travel Story/i }));
    await waitFor(() => {
      expect(genSpy).toHaveBeenCalled();
    });
  });
});
