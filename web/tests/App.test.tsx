import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { App } from "../src/App";

test("renders the foundation without claiming incident data", () => {
  render(<App />);
  expect(screen.getByRole("heading", { name: "CHA-BAGAN OPS AI" })).toBeInTheDocument();
  expect(screen.getByText(/not wired yet/)).toBeInTheDocument();
});
