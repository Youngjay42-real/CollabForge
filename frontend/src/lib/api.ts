const configured = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const BASE = (configured.includes("://") ? configured : `https://${configured}`).replace(/\/$/, "");
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  init: RequestInit = {},
  token?: string,
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", "Bearer " + token);
  let response: Response;
  try {
    response = await fetch(BASE + path, {
      ...init,
      headers,
      cache: "no-store",
      signal: init.signal || AbortSignal.timeout(25000),
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "TimeoutError") {
      throw new Error("The API timed out. Check its connection and retry.");
    }
    throw new Error(
      `The API is unavailable (${BASE}). Check its connection and retry.`,
    );
  }
  const data = await response.json().catch(() => null);
  if (!response.ok)
    throw new ApiError(
      data?.error?.message ||
        data?.detail ||
        `Request failed (${response.status}).`,
      response.status,
    );
  return data as T;
}
