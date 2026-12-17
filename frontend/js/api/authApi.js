import { apiRequest } from "/web/js/core/http.js";

export function loginWithCredentials(username, password) {
    return apiRequest("/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
        skipAuthRedirect: true,
    });
}

export function fetchCurrentUser() {
    return apiRequest("/auth/me");
}

export function requestSsoHandoffCode() {
    return apiRequest("/auth/sso-code", { method: "POST" });
}

export function logoutSession() {
    return apiRequest("/auth/logout", {
        method: "POST",
        skipAuthRedirect: true,
    });
}