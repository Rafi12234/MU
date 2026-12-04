import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { ThemeProvider, useTheme } from "@/app/theme-provider";

function Control() {
  const { theme, setTheme } = useTheme();
  return <button onClick={() => setTheme(theme === "light" ? "dark" : "light")}>{theme}</button>;
}

afterEach(() => { cleanup(); localStorage.clear(); document.documentElement.classList.remove("dark"); });
test("theme toggle updates root and persists selection", () => {
  localStorage.setItem("cha-bagan-theme", "light");
  render(<ThemeProvider><Control /></ThemeProvider>);
  fireEvent.click(screen.getByRole("button", { name: "light" }));
  expect(document.documentElement).toHaveClass("dark");
  expect(localStorage.getItem("cha-bagan-theme")).toBe("dark");
  fireEvent.click(screen.getByRole("button", { name: "dark" }));
  expect(document.documentElement).not.toHaveClass("dark");
});
