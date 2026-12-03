import type { TFunction } from "i18next";
import type { FieldValues, Path, UseFormSetError } from "react-hook-form";

import { ApiError } from "./api";

/** Human message for any error: translated by code when we know it, else server text. */
export function errorMessage(t: TFunction, error: unknown): string {
  if (error instanceof ApiError) {
    const key = `errors.${error.code}`;
    if (i18nHas(t, key)) return t(key);
    if (error.status === 0) return t("errors.network_error");
    if (error.status >= 500) return t("errors.server_error");
    return error.message;
  }
  return t("errors.unexpected");
}

function i18nHas(t: TFunction, key: string): boolean {
  return t(key, { defaultValue: "__missing__" }) !== "__missing__";
}

/** Copy server field errors onto the form fields that exist; return whether any were applied. */
export function applyFieldErrors<T extends FieldValues>(
  error: unknown,
  setError: UseFormSetError<T>,
  fields: readonly string[],
): boolean {
  if (!(error instanceof ApiError)) return false;
  let applied = false;
  for (const [field, messages] of Object.entries(error.fieldErrors)) {
    if (fields.includes(field) && messages[0]) {
      setError(field as Path<T>, { type: "server", message: messages[0] });
      applied = true;
    }
  }
  return applied;
}
