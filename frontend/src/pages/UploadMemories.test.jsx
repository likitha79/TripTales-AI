import React from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client.js";
import UploadMemories, { buildTripDays } from "./UploadMemories.jsx";

describe("UploadMemories Trip Day selector and mandatory media captions", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("dynamically calculates trip day options from start_date and end_date", () => {
    const days = buildTripDays("2026-12-17", "2026-12-20");
    expect(days).toEqual([
      { dayNumber: 1, date: "2026-12-17", label: "Day 1 – 17 December 2026" },
      { dayNumber: 2, date: "2026-12-18", label: "Day 2 – 18 December 2026" },
      { dayNumber: 3, date: "2026-12-19", label: "Day 3 – 19 December 2026" },
      { dayNumber: 4, date: "2026-12-20", label: "Day 4 – 20 December 2026" },
    ]);
  });

  it("omits standalone note section, requires individual captions for multiple photos and videos, and applies selected trip day", async () => {
    const photoSpy = vi
      .spyOn(apiClient, "uploadPhotos")
      .mockResolvedValue([{ id: "m1" }, { id: "m2" }]);
    const videoSpy = vi
      .spyOn(apiClient, "uploadVideo")
      .mockResolvedValue({ id: "m3", original_filename: "clip.mp4" });

    const trip = {
      id: "trip-goa",
      title: "FamilyTrip",
      start_date: "2026-12-17",
      end_date: "2026-12-20",
    };

    const { container } = render(
      <UploadMemories token="test-jwt" selectedTrip={trip} onNavigate={vi.fn()} />
    );

    expect(screen.queryByText(/Add Personal Travel Note/i)).not.toBeInTheDocument();

    const select = screen.getByLabelText("Select Trip Day");
    expect(select).toHaveValue("1");
    expect(within(select).getAllByRole("option")).toHaveLength(4);

    // Stage 2 photos
    const fileInputs = container.querySelectorAll('input[type="file"]');
    const photo1 = new File(["img1"], "beach.jpg", { type: "image/jpeg" });
    const photo2 = new File(["img2"], "fort.jpg", { type: "image/jpeg" });
    fireEvent.change(fileInputs[0], { target: { files: [photo1, photo2] } });

    const uploadPhotosBtn = screen.getByRole("button", { name: "Upload 2 Photo(s)" });
    expect(uploadPhotosBtn).toBeDisabled();

    // Fill caption for photo 1 only -> still disabled
    fireEvent.change(screen.getByLabelText("Caption for beach.jpg"), {
      target: { value: "Morning swim at Palolem" },
    });
    expect(uploadPhotosBtn).toBeDisabled();

    // Change day before upload -> newly selected day applies to staged photos
    fireEvent.change(select, { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("Caption for fort.jpg"), {
      target: { value: "Sunset at Aguada Fort" },
    });
    expect(uploadPhotosBtn).toBeEnabled();

    fireEvent.click(uploadPhotosBtn);

    await waitFor(() => {
      expect(photoSpy).toHaveBeenCalledWith(
        "test-jwt",
        "trip-goa",
        [photo1, photo2],
        {
          dayNumber: 3,
          date: "2026-12-19",
          label: "Day 3 – 19 December 2026",
        },
        ["Morning swim at Palolem", "Sunset at Aguada Fort"]
      );
    });

    // Stage video -> requires caption
    const videoFile = new File(["vid"], "clip.mp4", { type: "video/mp4" });
    fireEvent.change(fileInputs[1], { target: { files: [videoFile] } });

    const uploadVideoBtn = screen.getByRole("button", { name: "Upload Video" });
    expect(uploadVideoBtn).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Caption for clip.mp4"), {
      target: { value: "Waves crashing on the shore" },
    });
    expect(uploadVideoBtn).toBeEnabled();

    fireEvent.click(uploadVideoBtn);

    await waitFor(() => {
      expect(videoSpy).toHaveBeenCalledWith(
        "test-jwt",
        "trip-goa",
        videoFile,
        {
          dayNumber: 3,
          date: "2026-12-19",
          label: "Day 3 – 19 December 2026",
        },
        "Waves crashing on the shore"
      );
    });
  });

  it("recalculates days and resets selection to Day 1 when switching trips", () => {
    const trip1 = {
      id: "trip-1",
      title: "Goa",
      start_date: "2026-12-17",
      end_date: "2026-12-20",
    };
    const trip2 = {
      id: "trip-2",
      title: "Kyoto",
      start_date: "2025-11-01",
      end_date: "2025-11-02",
    };

    const { rerender } = render(
      <UploadMemories token="test-jwt" selectedTrip={trip1} onNavigate={vi.fn()} />
    );

    const select = screen.getByLabelText("Select Trip Day");
    fireEvent.change(select, { target: { value: "4" } });
    expect(select).toHaveValue("4");

    rerender(<UploadMemories token="test-jwt" selectedTrip={trip2} onNavigate={vi.fn()} />);

    expect(within(screen.getByLabelText("Select Trip Day")).getAllByRole("option")).toHaveLength(2);
    expect(screen.getByLabelText("Select Trip Day")).toHaveValue("1");
    expect(screen.getByText("Day 1 – 1 November 2025")).toBeInTheDocument();
    expect(screen.getByText("Day 2 – 2 November 2025")).toBeInTheDocument();
  });
});
