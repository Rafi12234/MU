import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { App } from "@/app/App";
import { AppProviders } from "@/app/providers";

afterEach(cleanup);

test("navigates to Guided Flow and steps through Observe -> Trace -> Attribute -> Remediate -> Verify", async () => {
  render(
    <AppProviders>
      <App />
    </AppProviders>,
  );

  fireEvent.click(screen.getByRole("button", { name: /Guided Flow/i }));

  expect(await screen.findByText("Engineer Guided Flow")).toBeInTheDocument();
  expect(screen.getByText("Step 1 of 5")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /Next: 2\. Trace/i }));
  expect(screen.getByText("Step 2 of 5")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /Next: 3\. Attribute/i }));
  expect(screen.getByText("Step 3 of 5")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /Next: 4\. Remediate/i }));
  expect(screen.getByText("Step 4 of 5")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /Next: 5\. Verify & Close/i }));
  expect(screen.getByText("Step 5 of 5")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /Back/i }));
  expect(screen.getByText("Step 4 of 5")).toBeInTheDocument();
});
