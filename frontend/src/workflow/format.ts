export function humanize(value: string) {
  return value.replace(/_/g, " ").replace(/\b\w/g, (character) => character.toUpperCase());
}

export function money(value: number | string | null | undefined | unknown) {
  const raw = typeof value === "string" ? value.trim() : String(value ?? 0);
  const match = /^([+-]?)(\d+)(?:\.(\d+))?$/.exec(raw);
  if (!match) return new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: 2 }).format(Number(value ?? 0));
  const negative = match[1] === "-";
  const fraction = (match[3] ?? "").padEnd(3, "0");
  let scaled = BigInt(match[2]) * 100n + BigInt(fraction.slice(0, 2));
  if (fraction[2] >= "5") scaled += 1n;
  const integer = (scaled / 100n).toString();
  const decimals = (scaled % 100n).toString().padStart(2, "0");
  const grouped = integer.length <= 3
    ? integer
    : `${integer.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",")},${integer.slice(-3)}`;
  return `${negative && scaled !== 0n ? "-" : ""}${grouped}.${decimals}`;
}

export function text(value: unknown) {
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return String(value);
  if (value == null) return "";
  return JSON.stringify(value);
}

export function previewValue(value: unknown) {
  if (Array.isArray(value)) return `${value.length} row${value.length === 1 ? "" : "s"}`;
  if (value && typeof value === "object") {
    const entries = Object.entries(value);
    if (entries.length <= 4 && entries.every(([, item]) => item == null || ["boolean", "number", "string"].includes(typeof item))) {
      return entries.map(([key, item]) => `${humanize(key)}: ${text(item) || "-"}`).join(" · ");
    }
    return `${entries.length} field${entries.length === 1 ? "" : "s"}`;
  }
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
    const detail = "detail" in caught ? apiDetail((caught as { detail?: unknown }).detail) : "";
    if (String((caught as { status: unknown }).status) === "401") {
      return detail || "Invalid email or password.";
    }
    if (String((caught as { status: unknown }).status) === "500") {
      return "The backend failed while handling this request. The deployment logs have been notified; try again after the fix is deployed.";
    }
    if (["400", "409", "422"].includes(String((caught as { status: unknown }).status)) && detail) {
      return detail;
    }
    return detail ? `Backend request failed (${String((caught as { status: unknown }).status)}): ${detail}` : "Backend request failed. Check the entered details and try again.";
  }
  if (caught instanceof Error) return caught.message;
  return "Request failed. Check the selected client, source data, and backend connection.";
}

function apiDetail(detail: unknown) {
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "detail" in detail) {
    return apiDetail((detail as { detail?: unknown }).detail);
  }
  return text(detail);
}

export function cleanRecord(record: Record<string, any>) {
  return Object.fromEntries(
    Object.entries(record).filter(([key, value]) => {
      if (key === "validation_errors" || key === "missing_manual_fields" || key === "visible") return false;
      if (typeof value === "string") return value.trim() !== "";
      return value != null;
    })
  );
}

export function stringMap(record: Record<string, unknown>) {
  return Object.fromEntries(Object.entries(record).map(([key, value]) => [key, text(value)]));
}
