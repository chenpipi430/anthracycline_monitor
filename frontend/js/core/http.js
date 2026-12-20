import { clearAuthSession, getAccessToken } from "/web/js/core/session.js";

const API_BASE = "/api/v1";

export async function apiRequest(endpoint, options = {}) {
    const headers = {
        "Content-Type": "application/json",
        ...(options.headers || {}),
    };

    const token = getAccessToken();
    if (token) {
        headers.Authorization = `Bearer ${token}`;
    }

    const response = await fetch(`${API_BASE}${endpoint}`, {
        ...options,
        headers,
    });

    if (response.status === 204) {
        return null;
    }

    let payload = null;
    try {
        payload = await response.json();
    } catch {
        payload = null;
    }

    if (!response.ok) {
        if (response.status === 401 && !options.skipAuthRedirect) {
            clearAuthSession();
            window.location.replace("/web/login.html");
        }
        const detail =
            payload && typeof payload.detail === "string"
                ? payload.detail
                : `系統請求失敗 (HTTP ${response.status})`;
        throw new Error(detail);
    }

    return payload;
}