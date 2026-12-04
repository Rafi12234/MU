import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { App } from "../src/App";
import { AppProviders } from "../src/app/providers";

test("labels synthetic mode explicitly", () => {
  render(<AppProviders><App /></AppProviders>);
  expect(screen.getByText(/DEMO MODE/)).toBeInTheDocument();
});
