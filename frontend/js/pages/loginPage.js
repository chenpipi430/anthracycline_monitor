import {
    loginWithCredentials,
    logoutSession,
    requestSsoHandoffCode,
} from "/web/js/api/authApi.js";
import {
    clearAuthSession,
    getAccessToken,
    saveAuthSession,
} from "/web/js/core/session.js";

const loginForm = document.getElementById("loginForm");
const usernameInput = document.getElementById("username");
const passwordInput = document.getElementById("password");
const submitBtn = document.getElementById("loginSubmitBtn");
const errorBox = document.getElementById("loginError");

async function resetLoginState() {
    if (getAccessToken()) {
        try {
            await logoutSession();
        } catch {
            // Ignore already-expired tokens
        }
        clearAuthSession();
    }
    if (loginForm) {
        loginForm.reset();
    }
    if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = "登入並進入臨床監測系統";
    }
    if (errorBox) {
        errorBox.style.display = "none";
    }
}

window.addEventListener("pageshow", () => {
    resetLoginState();
});

document.querySelectorAll("[data-demo-user]").forEach((button) => {
    button.addEventListener("click", () => {
        usernameInput.value = button.dataset.demoUser;
        passwordInput.value = "123456";
        errorBox.style.display = "none";
    });
});

loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorBox.style.display = "none";
    submitBtn.disabled = true;
    submitBtn.textContent = "身分驗證與安全跳轉中...";

    try {
        const result = await loginWithCredentials(
            usernameInput.value.trim(),
            passwordInput.value,
        );
        saveAuthSession(result.access_token, result.user);

        const handoff = await requestSsoHandoffCode();

        // 換得一次性授權碼後，立刻撤銷並清除瀏覽器端臨時憑證
        try {
            await logoutSession();
        } catch {
            // Ignore revoke failure
        }
        clearAuthSession();

        window.location.replace(handoff.redirect_url);
    } catch (err) {
        clearAuthSession();
        errorBox.textContent = err.message;
        errorBox.style.display = "block";
        submitBtn.disabled = false;
        submitBtn.textContent = "登入並進入臨床監測系統";
    }
});