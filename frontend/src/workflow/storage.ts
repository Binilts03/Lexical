import { emptyFirm, type FirmProfile } from "./model";

export function loadFirm(): FirmProfile {
  const stored = localStorage.getItem("nce.firm");
  if (!stored) return emptyFirm;
  try {
    return { ...emptyFirm, ...JSON.parse(stored) };
  } catch {
    return emptyFirm;
  }
}

export function persistFirm(firm: FirmProfile) {
  const safeFirm: Omit<FirmProfile, "adminPassword"> = {
    adminEmail: firm.adminEmail,
    adminName: firm.adminName,
    firmName: firm.firmName,
    role: firm.role,
    tenantId: firm.tenantId,
    userId: firm.userId,
  };
  localStorage.setItem("nce.firm", JSON.stringify(safeFirm));
}
