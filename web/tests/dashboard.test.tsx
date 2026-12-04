import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { App } from "@/app/App";
import { AppProviders } from "@/app/providers";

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
