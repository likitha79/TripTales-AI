import React from "react";
import EmptyState from "../components/EmptyState.jsx";
import TravelMapView from "../components/TravelMapView.jsx";

export default function TravelMap({ token, selectedTrip, onNavigate }) {
  if (!selectedTrip) {
    return (
      <EmptyState
        title="No trip selected"
        description="Select a trip to explore its geotagged memories on the Interactive Travel Map."
        actionLabel="Go to My Trips"
        onAction={() => onNavigate("trips")}
      />
    );
  }

  return <TravelMapView token={token} tripId={selectedTrip.id} />;
}
