import type { components } from "./api-types";

export type Schema<Name extends keyof components["schemas"]> = components["schemas"][Name];

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

let refreshing: Promise<boolean> | null = null;

async function doRefresh(): Promise<boolean> {
  // The server ends the whole login if a refresh token is used twice, so only one tab at a
  // time may refresh, and it first checks that another tab has not just done it.
  const run = async () => {
    if ((await fetch("/api/v1/users/me")).ok) return true;
    return (await fetch("/api/v1/auth/refresh", { method: "POST" })).ok;
  };
  return navigator.locks ? navigator.locks.request("refresh-login", run) : run();
}

function refresh(): Promise<boolean> {
  refreshing ??= doRefresh().finally(() => (refreshing = null));
  return refreshing;
}

function describe(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => `${d.loc?.at(-1) ?? "value"}: ${d.msg}`).join("; ");
  }
  return "Something went wrong";
}

export async function api<T>(
  path: string,
  init: Omit<RequestInit, "body"> & { body?: unknown } = {},
): Promise<T> {
  const { body, headers, ...rest } = init;
  const isForm = body instanceof FormData;
  const send = () =>
    fetch(`/api/v1${path}`, {
      ...rest,
      headers: body && !isForm ? { "Content-Type": "application/json", ...headers } : headers,
      body: isForm ? body : body === undefined ? undefined : JSON.stringify(body),
    });

  let response = await send();
  if (response.status === 401 && !path.startsWith("/auth/")) {
    if (await refresh()) response = await send();
    // A full reload on purpose: it drops everything loaded for the ended login.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    if (response.status === 401) window.location.assign("/login");
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(response.status, describe(data.detail));
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}
