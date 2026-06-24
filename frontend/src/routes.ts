import type { Stage } from "./workflow/model";

export type AppSection = "dashboard" | "clients" | "engagements" | "documents" | "tasks" | "review-points" | "approvals" | "reports" | "settings";
export type PublicPage = "login" | "signup";
export type AppRoute = { publicPage: PublicPage | null; section: AppSection; stage: Stage };

export const stagePaths: Record<Stage, string> = {
  "Approval & Final": "/output",
  "Data Ingestion": "/upload",
  "Draft Preview": "/workflow/draft-preview",
  "User Data": "/workflow/user-data",
};

export const sectionPaths: Record<AppSection, string> = {
  approvals: "/approvals",
  clients: "/clients",
  dashboard: "/dashboard",
  documents: "/documents",
  engagements: stagePaths["Data Ingestion"],
  reports: "/reports",
  "review-points": "/review-points",
  settings: "/settings",
  tasks: "/tasks",
};

export function isKnownPath(pathname: string) {
  return (
    pathname === "/" ||
    pathname === "/login" ||
    pathname === "/signup" ||
    Object.values(stagePaths).includes(pathname) ||
    Object.values(sectionPaths).includes(pathname)
  );
}

export function routeFromPath(pathname: string): AppRoute {
  if (pathname === "/" || pathname === "/login") return { publicPage: "login", section: "engagements", stage: "Data Ingestion" };
  if (pathname === "/signup") return { publicPage: "signup", section: "engagements", stage: "Data Ingestion" };
  const canonicalStage = Object.entries(stagePaths).find(([, path]) => path === pathname)?.[0] as Stage | undefined;
  const section = (Object.entries(sectionPaths).find(([, path]) => path === pathname)?.[0] as AppSection | undefined) ?? "engagements";
  return canonicalStage ? { publicPage: null, section: "engagements", stage: canonicalStage } : { publicPage: null, section, stage: "Data Ingestion" };
}

export function pushRoute(path: string) {
  if (window.location.pathname !== path) window.history.pushState(null, "", path);
}

export function replaceRoute(path: string) {
  if (window.location.pathname !== path) window.history.replaceState(null, "", path);
}
