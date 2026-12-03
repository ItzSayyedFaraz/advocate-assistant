import type { AppointmentStatus } from "../../lib/types";

export const STATUS_TONE: Record<AppointmentStatus, "info" | "success" | "warning" | "danger"> = {
  held: "info", requested: "warning", proposed: "warning", accepted: "success", declined: "danger", cancelled: "danger", expired: "info",
};
