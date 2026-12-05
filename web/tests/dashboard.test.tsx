import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, test } from "vitest";
import { App } from "@/app/App";
import { AppProviders } from "@/app/providers";
import { StatusGraphs } from "@/components/StatusGraphs";
import { MOCK_SLOS } from "@/lib/mock-data";

afterEach(cleanup);

test("navigates to minimal dashboard, interacts with status graphs, and returns to overview", async () => {
  render(
    <AppProviders>
      <App />
    </AppProviders>,
  );

  const dashboardBtn = screen.getByRole("button", { name: /Go to Dashboard/i });
  fireEvent.click(dashboardBtn);

  expect(
    await screen.findByText(/Autonomous SRE & incident resilience platform/i),
  ).toBeInTheDocument();
  expect(screen.getByText("Observed Telemetry")).toBeInTheDocument();
  expect(screen.getByText("Incident Attribution")).toBeInTheDocument();
  expect(screen.getByText("Bounded Autonomy")).toBeInTheDocument();

  // Interactive status graphs are shown and can be toggled on/off
  expect(await screen.findByTestId("status-graphs-panel")).toBeInTheDocument();
  expect(await screen.findByText("85.8%")).toBeInTheDocument();

  // Switch donut metric to Budget
  fireEvent.click(screen.getByRole("button", { name: "Budget" }));
  expect(await screen.findByText("98.4%")).toBeInTheDocument();

  // Toggle graphs off and back on
  fireEvent.click(screen.getByRole("button", { name: /Status Graphs: On/i }));
  expect(screen.queryByTestId("status-graphs-panel")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /Show Status Graphs/i }));
  expect(await screen.findByTestId("status-graphs-panel")).toBeInTheDocument();

  const overviewBtn = screen.getByRole("button", {
    name: /Open Operations Overview/i,
  });
  fireEvent.click(overviewBtn);

  expect(await screen.findByText("Operations Overview")).toBeInTheDocument();
});

test("status graphs select the first service with observed telemetry when slos[0] is empty", () => {
  const observedSlo = MOCK_SLOS[0];
  const emptyFirstSlo = {
    ...observedSlo,
    id: "SLO-UNOBSERVED",
    service: "fx-rates-service",
    current_evaluation: null,
  };
  render(
    <MemoryRouter>
      <StatusGraphs slos={[emptyFirstSlo, observedSlo]} incidents={[]} services={[]} />
    </MemoryRouter>,
  );

  expect(screen.getAllByText(observedSlo.service).length).toBeGreaterThan(0);
  expect(screen.getByText("85.8%")).toBeInTheDocument();
  expect(screen.queryByText("No observed telemetry yet.")).not.toBeInTheDocument();
});
