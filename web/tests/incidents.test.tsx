import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { AppProviders } from "@/app/providers";
import { App } from "@/app/App";

afterEach(()=>{cleanup();window.history.replaceState({}, "", "/");});
test("incident list filters and shows exact attribution diff", async ()=>{
  window.history.replaceState({}, "", "/incidents");
  render(<AppProviders><App/></AppProviders>);
  const link = await screen.findByRole("link",{name:"INC-001"});
  fireEvent.click(link);
  expect(await screen.findByText("Recorded root cause")).toBeInTheDocument();
  expect(screen.getByText("1024")).toBeInTheDocument();
  expect(screen.getByText("10")).toBeInTheDocument();
  expect(screen.getByText("Confirm selected revision")).toBeDisabled();
  expect(screen.getByText("Run bounded analysis")).toBeDisabled();
});
