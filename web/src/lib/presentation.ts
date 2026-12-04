import { ApiError } from "./api-client";

export function percent(value: string | number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "Unknown";
  return (Number(value) * 100).toFixed(3) + "%";
}
export function errorInfo(error: unknown): { message: string; detail?: string } | null {
  if (!error) return null;
  return error instanceof ApiError
    ? { message: error.body.error + ": " + error.body.message, detail: error.body.detail }
    : { message: error instanceof Error ? error.message : "Request failed" };
}
export function str(value: unknown): string {
  if (value == null) return "Unknown";
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}
