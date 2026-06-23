export function humanize(value: string) {
  return value.replace(/_/g, " ").replace(/\b\w/g, (character) => character.toUpperCase());
}

export function money(value: number | string | null | undefined | unknown) {
  return new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: 2 }).format(Number(value ?? 0));
}

export function text(value: unknown) {
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return String(value);
  if (value == null) return "";
  return JSON.stringify(value);
}

export function previewValue(value: unknown) {
  if (Array.isArray(value)) return `${value.length} row${value.length === 1 ? "" : "s"}`;
  if (value && typeof value === "object") return JSON.stringify(value);
  return text(value);
}

export function errorMessage(caught: unknown) {
  if (caught instanceof TypeError && caught.message === "Failed to fetch") {
    return "The backend service could not be reached. Start the backend and try again.";
  }
  if (caught instanceof Error && caught.message === "Failed to fetch") {
    return "The backend service could not be reached. Start the backend and try again.";
  }
  if (caught && typeof caught === "object" && "status" in caught) {
    const detail = "detail" in caught ? text((caught as { detail?: unknown }).detail) : "";
    return detail ? `Backend request failed (${String((caught as { status: unknown }).status)}): ${detail}` : "Backend request failed. Check the entered details and try again.";
  }
  if (caught instanceof Error) return caught.message;
  return "Request failed. Check the selected client, source data, and backend connection.";
}

export function cleanRecord(record: Record<string, string>) {
  return Object.fromEntries(Object.entries(record).filter(([, value]) => value.trim() !== ""));
}

export function stringMap(record: Record<string, unknown>) {
  return Object.fromEntries(Object.entries(record).map(([key, value]) => [key, text(value)]));
}
