import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  clearAuthSession,
  configureAuthHandlers,
  fetchCurrentUser,
  fetchTrips,
  getAccessToken,
  hasStoredSessionHint,
  logoutUser,
  setAccessToken,
} from "./client.js";

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Centralized auth session & automatic token refresh", () => {
  beforeEach(() => {
    clearAuthSession();
    configureAuthHandlers({});
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("automatically refreshes an expired access token and retries the original request", async () => {
    setAccessToken("expired-access");
    const onTokenRefreshed = vi.fn();
    const onSessionExpired = vi.fn();
    configureAuthHandlers({ onTokenRefreshed, onSessionExpired });

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse({ detail: "Authentication token has expired." }, 401))
      .mockResolvedValueOnce(
        jsonResponse({
          access_token: "fresh-access",
          user: { id: "u1", full_name: "Alice", email: "alice@example.com" },
        })
      )
      .mockResolvedValueOnce(
        jsonResponse({ id: "u1", full_name: "Alice", email: "alice@example.com" })
      );

    const me = await fetchCurrentUser("expired-access");

    expect(me.email).toBe("alice@example.com");
    expect(getAccessToken()).toBe("fresh-access");
    expect(onTokenRefreshed).toHaveBeenCalledWith(
      "fresh-access",
      expect.objectContaining({ id: "u1" })
    );
    expect(onSessionExpired).not.toHaveBeenCalled();

    const refreshCall = fetchSpy.mock.calls[1];
    expect(refreshCall[0]).toMatch(/\/api\/auth\/refresh$/);
    expect(refreshCall[1]).toEqual(
      expect.objectContaining({ method: "POST", credentials: "include" })
    );

    const retryCall = fetchSpy.mock.calls[2];
    expect(retryCall[1].headers.Authorization).toBe("Bearer fresh-access");
  });

  it("deduplicates simultaneous 401 requests into a single refresh call", async () => {
    setAccessToken("expired-access");
    let refreshCount = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (url, opts = {}) => {
      if (String(url).endsWith("/api/auth/refresh")) {
        refreshCount += 1;
        await new Promise((r) => setTimeout(r, 20));
        return jsonResponse({
          access_token: "shared-fresh-access",
          user: { id: "u1", full_name: "Alice", email: "alice@example.com" },
        });
      }

      if (opts?.headers?.Authorization === "Bearer expired-access") {
        return jsonResponse({ detail: "Authentication token has expired." }, 401);
      }

      if (String(url).endsWith("/api/auth/me")) {
        return jsonResponse({ id: "u1", full_name: "Alice", email: "alice@example.com" });
      }
      if (String(url).endsWith("/api/trips")) {
        return jsonResponse([{ id: "trip-1", title: "Goa" }]);
      }
      return jsonResponse({}, 404);
    });

    const [me, trips] = await Promise.all([
      fetchCurrentUser("expired-access"),
      fetchTrips("expired-access"),
    ]);

    expect(refreshCount).toBe(1);
    expect(me.id).toBe("u1");
    expect(trips).toHaveLength(1);
  });

  it("clears auth state and notifies onSessionExpired exactly once when refresh returns 401", async () => {
    setAccessToken("expired-access");
    const onSessionExpired = vi.fn();
    configureAuthHandlers({ onSessionExpired });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
      if (String(url).endsWith("/api/auth/refresh")) {
        return jsonResponse({ detail: "Refresh token has expired." }, 401);
      }
      return jsonResponse({ detail: "Authentication token has expired." }, 401);
    });

    const results = await Promise.allSettled([
      fetchCurrentUser("expired-access"),
      fetchTrips("expired-access"),
    ]);

    expect(results.every((r) => r.status === "rejected")).toBe(true);
    expect(onSessionExpired).toHaveBeenCalledTimes(1);
    expect(getAccessToken()).toBe("");
    expect(hasStoredSessionHint()).toBe(false);
  });

  it("does NOT clear auth state or redirect on network error during refresh", async () => {
    setAccessToken("expired-access");
    const onSessionExpired = vi.fn();
    configureAuthHandlers({ onSessionExpired });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
      if (String(url).endsWith("/api/auth/refresh")) {
        throw new TypeError("Failed to fetch");
      }
      return jsonResponse({ detail: "Authentication token has expired." }, 401);
    });

    await expect(fetchCurrentUser("expired-access")).rejects.toThrow("Failed to fetch");
    expect(onSessionExpired).not.toHaveBeenCalled();
    expect(getAccessToken()).toBe("expired-access");
  });

  it("does NOT clear auth state or redirect on 500 server error during refresh", async () => {
    setAccessToken("expired-access");
    const onSessionExpired = vi.fn();
    configureAuthHandlers({ onSessionExpired });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
      if (String(url).endsWith("/api/auth/refresh")) {
        return jsonResponse({ detail: "Temporary server error" }, 500);
      }
      return jsonResponse({ detail: "Authentication token has expired." }, 401);
    });

    await expect(fetchCurrentUser("expired-access")).rejects.toThrow("Temporary server error");
    expect(onSessionExpired).not.toHaveBeenCalled();
    expect(getAccessToken()).toBe("expired-access");
  });

  it("revokes server session via logout endpoint and clears local session hint", async () => {
    setAccessToken("valid-access");
    localStorage.setItem("triptales_has_session", "1");

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse({ detail: "Logged out successfully." }, 200));

    await logoutUser();

    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringMatching(/\/api\/auth\/logout$/),
      expect.objectContaining({ method: "POST", credentials: "include" })
    );
    expect(getAccessToken()).toBe("");
    expect(hasStoredSessionHint()).toBe(false);
  });
});
