const configuredApiBase = import.meta.env.VITE_API_BASE_URL || "";
const apiBase = configuredApiBase.replace(/\/+$/, "");

/** Build an API URL while keeping local requests same-origin for the Vite proxy. */
export function apiUrl(path) {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${apiBase}${normalizedPath}`;
}
