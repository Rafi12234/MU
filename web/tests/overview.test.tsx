import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { AppProviders } from "@/app/providers";
import { OperationsOverview, ServiceMap } from "@/features/overview/OperationsOverview";

afterEach(cleanup);
test("overview displays measured values and disables demo edits", async () => {
  render(<AppProviders><OperationsOverview /></AppProviders>);
  expect(await screen.findByText("85.800%")).toBeInTheDocument();
  expect(screen.getByText("Paired burn windows")).toBeInTheDocument();
  expect(screen.getByText("Save SLO configuration")).toBeDisabled();
});
test("map renders directed dependencies", async () => {
  render(<AppProviders><ServiceMap /></AppProviders>);
  expect(await screen.findByText("Gateway Edge")).toBeInTheDocument();
  expect(screen.getByText("→ payments-api")).toBeInTheDocument();
});
