import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client.js";
import Trips from "./Trips.jsx";

describe("Trips page multi-trip management and validation", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("opens creation form on Create New Trip click and submits ISO dates", async () => {
    const createSpy = vi.spyOn(apiClient, "createTrip").mockResolvedValue({
      id: "trip-1",
      title: "FamilyTrip",
      destination: "Goa",
      start_date: "2023-12-17",
      end_date: "2023-12-24",
      description: "",
    });
    const onTripsChanged = vi.fn().mockResolvedValue();

    const { container } = render(
      <Trips
        token="test-jwt"
        trips={[]}
        selectedTripId=""
        onSelectTrip={vi.fn()}
        onTripsChanged={onTripsChanged}
      />
    );

    expect(screen.queryByPlaceholderText(/Trip title/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "Create New Trip" })[0]);

    fireEvent.change(screen.getByPlaceholderText(/Trip title/i), {
      target: { value: "FamilyTrip" },
    });
    fireEvent.change(screen.getByPlaceholderText(/Destination/i), {
      target: { value: "Goa" },
    });

    const dateInputs = container.querySelectorAll('input[type="date"]');
    fireEvent.change(dateInputs[0], { target: { value: "2023-12-17" } });
    fireEvent.change(dateInputs[1], { target: { value: "2023-12-24" } });

    fireEvent.click(screen.getByRole("button", { name: "Create Trip" }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith("test-jwt", {
        title: "FamilyTrip",
        destination: "Goa",
        start_date: "2023-12-17",
        end_date: "2023-12-24",
        description: "",
      });
    });
    expect(onTripsChanged).toHaveBeenCalledWith("trip-1");
  });

  it("displays multiple trips and allows switching between them", () => {
    const onSelectTrip = vi.fn();
    const trips = [
      {
        id: "trip-1",
        title: "Kyoto Autumn",
        destination: "Kyoto, Japan",
        start_date: "2025-11-01",
        end_date: "2025-11-05",
        description: "Temples",
      },
      {
        id: "trip-2",
        title: "FamilyTrip",
        destination: "Goa",
        start_date: "2026-12-17",
        end_date: "2026-12-24",
        description: "",
      },
    ];

    render(
      <Trips
        token="test-jwt"
        trips={trips}
        selectedTripId="trip-1"
        onSelectTrip={onSelectTrip}
        onTripsChanged={vi.fn()}
      />
    );

    expect(screen.getByText("Kyoto Autumn")).toBeInTheDocument();
    expect(screen.getByText("FamilyTrip")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create New Trip" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open Trip" }));
    expect(onSelectTrip).toHaveBeenCalledWith("trip-2");
  });

  it("rejects end date earlier than start date without calling API", () => {
    const createSpy = vi.spyOn(apiClient, "createTrip");

    const { container } = render(
      <Trips
        token="test-jwt"
        trips={[]}
        selectedTripId=""
        onSelectTrip={vi.fn()}
        onTripsChanged={vi.fn()}
      />
    );

    fireEvent.click(screen.getAllByRole("button", { name: "Create New Trip" })[0]);

    fireEvent.change(screen.getByPlaceholderText(/Trip title/i), {
      target: { value: "FamilyTrip" },
    });
    fireEvent.change(screen.getByPlaceholderText(/Destination/i), {
      target: { value: "Goa" },
    });

    const dateInputs = container.querySelectorAll('input[type="date"]');
    fireEvent.change(dateInputs[0], { target: { value: "2026-12-24" } });
    fireEvent.change(dateInputs[1], { target: { value: "2026-12-17" } });

    fireEvent.click(screen.getByRole("button", { name: "Create Trip" }));

    expect(
      screen.getByText(/End date cannot be earlier than start date\./i)
    ).toBeInTheDocument();
    expect(createSpy).not.toHaveBeenCalled();
  });
});
