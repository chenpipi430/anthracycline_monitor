const TOKEN_STORAGE_KEY = "cdss_sso_access_token";
const USER_STORAGE_KEY = "cdss_sso_user_profile";

export function getAccessToken() {
    return sessionStorage.getItem(TOKEN_STORAGE_KEY);
}

export function saveAuthSession(accessToken, userProfile) {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, accessToken);
    sessionStorage.setItem(USER_STORAGE_KEY, JSON.stringify(userProfile));
}

export function clearAuthSession() {
    sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    sessionStorage.removeItem(USER_STORAGE_KEY);
}