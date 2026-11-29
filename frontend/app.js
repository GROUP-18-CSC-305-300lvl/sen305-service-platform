const API_BASE = "http://127.0.0.1:8000/api/v1";

let accessToken = sessionStorage.getItem("access_token");
let refreshToken = sessionStorage.getItem("refresh_token");

const loginPanel = document.querySelector("#login-panel");
const dashboard = document.querySelector("#dashboard");
const loginMessage = document.querySelector("#login-message");
const apiMessage = document.querySelector("#api-message");

document.querySelector("#login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  loginMessage.textContent = "Signing in...";
  const response = await fetch(`${API_BASE}/auth/token/`, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({
      username: document.querySelector("#username").value,
      password: document.querySelector("#password").value,
    }),
  });
  if (!response.ok) {
    loginMessage.textContent = response.status === 429
      ? "Too many attempts. Wait and try again."
      : "Invalid username or password.";
    return;
  }
  const data = await response.json();
  accessToken = data.access;
  refreshToken = data.refresh;
  sessionStorage.setItem("access_token", accessToken);
  sessionStorage.setItem("refresh_token", refreshToken);
  document.querySelector("#password").value = "";
  await showDashboard();
});

async function refreshAccessToken() {
  if (!refreshToken) return false;
  const response = await fetch(`${API_BASE}/auth/token/refresh/`, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({refresh: refreshToken}),
  });
  if (!response.ok) return false;
  const data = await response.json();
  accessToken = data.access;
  refreshToken = data.refresh ?? refreshToken;
  sessionStorage.setItem("access_token", accessToken);
  sessionStorage.setItem("refresh_token", refreshToken);
  return true;
}

async function apiFetch(path, options = {}, retry = true) {
  const headers = new Headers(options.headers || {});
  headers.set("Authorization", `Bearer ${accessToken}`);
  headers.set("Accept", "application/json");
  const response = await fetch(`${API_BASE}${path}`, {...options, headers});
  if (response.status === 401 && retry && await refreshAccessToken()) {
    return apiFetch(path, options, false);
  }
  return response;
}

async function showDashboard() {
  const userResponse = await apiFetch("/auth/me/");
  if (!userResponse.ok) {
    clearSession();
    loginMessage.textContent = "Your session has expired. Sign in again.";
    return;
  }
  const user = await userResponse.json();
  document.querySelector("#assigned-button").hidden = user.role !== "technician";
  document.querySelector("#user-summary").textContent =
    `Signed in as ${user.username} (${user.role})`;
  loginPanel.hidden = true;
  dashboard.hidden = false;
  await loadRequests();
}

async function loadRequests(path = "/requests/") {
  apiMessage.textContent = "Loading...";
  const response = await apiFetch(path);
  if (!response.ok) {
    apiMessage.textContent = `Unable to load requests (HTTP ${response.status}).`;
    return;
  }
  const data = await response.json();
  const list = document.querySelector("#request-list");
  list.replaceChildren();
  for (const item of data.results) {
    const li = document.createElement("li");
    li.className = "request-card";
    const title = document.createElement("h3");
    title.textContent = item.title;
    const meta = document.createElement("p");
    meta.textContent = `${item.status_display} | Priority ${item.priority} | ${item.location}`;
    li.append(title, meta);
    list.append(li);
  }
  apiMessage.textContent = `${data.count} request(s) found.`;
}

document.querySelector("#load-button").addEventListener("click", () => loadRequests());
document.querySelector("#assigned-button").addEventListener(
  "click", () => loadRequests("/requests/assigned-to-me/")
);

function clearSession() {
  accessToken = null;
  refreshToken = null;
  sessionStorage.removeItem("access_token");
  sessionStorage.removeItem("refresh_token");
  dashboard.hidden = true;
  loginPanel.hidden = false;
}

document.querySelector("#logout-button").addEventListener("click", async () => {
  if (accessToken && refreshToken) {
    await apiFetch("/auth/logout/", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({refresh: refreshToken}),
    }, false);
  }
  clearSession();
  loginMessage.textContent = "Signed out.";
});

if (accessToken && refreshToken) showDashboard();