const configured = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const BASE = (configured.includes("://") ? configured : `https://${configured}`).replace(/\/$/, "");

type ApiErrorDetail = {
  field?: string[] | string;
  message?: string;
};

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public details: ApiErrorDetail[] = [],
  ) {
    super(message);
  }
}

function cleanValidationMessage(message: string) {
  return message.replace(/^Value error,?\s*/i, "").replace(/^ValueError,?\s*/i, "").trim();
}

function errorFromBody(data: unknown, status: number) {
  const body = data as {
    error?: { message?: string; details?: ApiErrorDetail[] };
    detail?: string;
  } | null;
  const details = Array.isArray(body?.error?.details) ? body.error.details : [];
  const fromFields = details
    .map((item) => cleanValidationMessage(String(item?.message || "")))
    .filter(Boolean);
  const message =
    fromFields[0] ||
    body?.error?.message ||
    body?.detail ||
    `Request failed (${status}).`;
  return new ApiError(message, status, details);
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
  if (!response.ok) throw errorFromBody(data, response.status);
  return data as T;
}
