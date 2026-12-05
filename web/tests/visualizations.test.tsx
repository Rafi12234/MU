import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { AppProviders } from "@/app/providers";
import { App } from "@/app/App";

afterEach(() => {
  cleanup();
  window.history.replaceState({}, "", "/");
});

test("renders SVG service topology and selects downstream nodes", async () => {
  window.history.replaceState({}, "", "/topology");
  render(
    <AppProviders>
      <App />
    </AppProviders>,
  );
  expect(await screen.findByTestId("service-topology-graph")).toBeInTheDocument();
  const ledgerNode = screen.getByRole("button", { name: "Select service Ledger Service" });
  fireEvent.click(ledgerNode);
  expect(screen.getByText("DestinationRule/ledger-service")).toBeInTheDocument();
});

test("renders AI backtrack chain, structured observations, lifecycle stepper, and audit diff", async () => {
  window.history.replaceState({}, "", "/incidents/INC-001");
  render(
    <AppProviders>
      <App />
    </AppProviders>,
  );
  expect(await screen.findByTestId("ai-backtrack-flow")).toBeInTheDocument();
  expect(screen.getByTestId("incident-lifecycle-stepper")).toBeInTheDocument();
  expect(screen.getByTestId("blast-radius-card")).toBeInTheDocument();
  expect(screen.getByTestId("structured-observations")).toBeInTheDocument();

  // Filter observations to Logs and toggle Raw JSON
  fireEvent.click(await screen.findByRole("button", { name: /^Logs \(2\)$/ }));
  expect(screen.getByText(/#pending_overflow/)).toBeInTheDocument();
  const rawButtons = screen.getAllByRole("button", { name: /Raw JSON/ });
  fireEvent.click(rawButtons[0]);
  expect(screen.getByRole("button", { name: /Hide JSON/ })).toBeInTheDocument();

  // Expand state diff in audit timeline
  const diffButtons = screen.getAllByRole("button", { name: /Inspect state diff/ });
  fireEvent.click(diffButtons[0]);
  expect(screen.getByRole("button", { name: /Hide state diff/ })).toBeInTheDocument();
});

test("renders SLO exclusions visual breakdown on overview", async () => {
  window.history.replaceState({}, "", "/overview");
  render(
    <AppProviders>
      <App />
    </AppProviders>,
  );
  expect(await screen.findByTestId("slo-exclusions-visual")).toBeInTheDocument();
  expect(screen.getAllByText(/Counterfactual delta:/i).length).toBeGreaterThan(0);
});

test("opens Ctrl+K command palette and navigates to Agent Control and Platform Health", async () => {
  window.history.replaceState({}, "", "/");
  render(
    <AppProviders>
      <App />
    </AppProviders>,
  );
  fireEvent.keyDown(window, { key: "k", ctrlKey: true });
  const input = await screen.findByLabelText("Search commands");
  fireEvent.change(input, { target: { value: "Agent Control" } });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(await screen.findByTestId("agent-control-page")).toBeInTheDocument();
  expect(await screen.findByText(/Step-by-Step Trajectory Replay/i)).toBeInTheDocument();

  fireEvent.click(screen.getByRole("link", { name: /Platform Health/i }));
  expect(await screen.findByTestId("platform-health-page")).toBeInTheDocument();
  expect(await screen.findByText(/3 Mandatory Platform Safety Alerts/i)).toBeInTheDocument();
});
