const API_BASE = "http://127.0.0.1:8000/api/v1";

let accessToken = sessionStorage.getItem("access_token");
let refreshToken = sessionStorage.getItem("refresh_token");

const loginPanel = document.querySelector("#login-panel");
const dashboard = document.querySelector("#dashboard");
const loginMessage = document.querySelector("#login-message");
const apiMessage = document.querySelector("#api-message");
const formMessage = document.querySelector("#form-message");
const lookupMessage = document.querySelector("#lookup-message");

function retryAfterSeconds(response) {
  const value = Number(response.headers.get("Retry-After"));
  return Number.isFinite(value) && value > 0 ? value : 60;
}

function lockButton(button, seconds) {
  const label = button.textContent;
  let remaining = seconds;
  button.disabled = true;
  const timer = setInterval(() => {
    remaining -= 1;
    if (remaining <= 0) {
      clearInterval(timer);
      button.disabled = false;
      button.textContent = label;
    } else {
      button.textContent = `${label} (${remaining}s)`;
    }
  }, 1000);
}

async function describeError(response) {
  let body = null;
  try { body = await response.json(); } catch {}
  if (response.status === 400 && body) {
    return Object.entries(body).map(([field, messages]) => {
      const text = Array.isArray(messages) ? messages.join(" ") : String(messages);
      return field === "detail" || field === "non_field_errors" ? text : `${field}: ${text}`;
    }).join(" | ");
  }
  if (response.status === 403) return "You do not have permission to do that.";
  if (response.status === 404) return "That item was not found or is not available to you.";
  if (response.status === 429) {
    return `Too many requests. Wait ${retryAfterSeconds(response)} seconds before trying again.`;
  }
  return `Unexpected error (HTTP ${response.status}).`;
}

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
    if (response.status === 429) {
      const wait = retryAfterSeconds(response);
      loginMessage.textContent = `Too many attempts. Try again in ${wait} seconds.`;
      lockButton(document.querySelector("#login-form button"), wait);
    } else {
      loginMessage.textContent = "Invalid username or password.";
    }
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
  if (!refreshToken) return "rejected";
  let response;
  try {
    response = await fetch(`${API_BASE}/auth/token/refresh/`, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({refresh: refreshToken}),
    });
  } catch {
    return "error";
  }
  if (response.status === 400 || response.status === 401) return "rejected";
  if (!response.ok) return "error";
  const data = await response.json();
  accessToken = data.access;
  refreshToken = data.refresh ?? refreshToken;
  sessionStorage.setItem("access_token", accessToken);
  sessionStorage.setItem("refresh_token", refreshToken);
  return "ok";
}

// Retries exactly once after a 401. Tokens are cleared only when the refresh itself is rejected.
async function apiFetch(path, options = {}, retry = true) {
  const headers = new Headers(options.headers || {});
  headers.set("Authorization", `Bearer ${accessToken}`);
  headers.set("Accept", "application/json");
  const response = await fetch(`${API_BASE}${path}`, {...options, headers});
  if (response.status !== 401 || !retry) return response;

  const outcome = await refreshAccessToken();
  if (outcome === "ok") return apiFetch(path, options, false);
  if (outcome === "rejected") {
    clearSession();
    loginMessage.textContent = "Your session has expired. Sign in again.";
  }
  return response;
}

async function loadCategories() {
  const response = await apiFetch("/categories/");
  if (!response.ok) return;
  const data = await response.json();
  const select = document.querySelector("#category");
  select.replaceChildren();
  for (const category of data.results) {
    const option = document.createElement("option");
    option.value = category.id;
    option.textContent = category.name;
    select.append(option);
  }
}

async function showDashboard() {
  const userResponse = await apiFetch("/auth/me/");
  if (!accessToken) return;
  if (!userResponse.ok) {
    clearSession();
    loginMessage.textContent = "Could not load your profile. Sign in again.";
    return;
  }
  const user = await userResponse.json();
  document.querySelector("#user-summary").textContent =
    `Signed in as ${user.username} (${user.role})`;
  document.querySelector("#assigned-button").hidden = user.role !== "technician";
  loginPanel.hidden = true;
  dashboard.hidden = false;
  await loadCategories();
  await loadRequests();
}

async function loadRequests(path = "/requests/") {
  apiMessage.textContent = "Loading...";
  const response = await apiFetch(path);
  if (!accessToken) return;
  if (!response.ok) {
    apiMessage.textContent = await describeError(response);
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

document.querySelector("#request-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  formMessage.textContent = "";
  const body = {
    category: Number(document.querySelector("#category").value) || null,
    title: document.querySelector("#title").value,
    description: document.querySelector("#description").value,
    location: document.querySelector("#location").value,
  };
  const priority = document.querySelector("#priority").value;
  if (priority !== "") body.priority = Number(priority);

  const response = await apiFetch("/requests/", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body),
  });
  if (!accessToken) return;
  if (!response.ok) {
    formMessage.textContent = await describeError(response);
    return;
  }
  event.target.reset();
  await loadRequests();
});

document.querySelector("#lookup-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const id = document.querySelector("#lookup-id").value.trim();
  lookupMessage.textContent = "Looking up...";
  const response = await apiFetch(`/requests/${encodeURIComponent(id)}/`);
  if (!accessToken) return;
  if (!response.ok) {
    lookupMessage.textContent = await describeError(response);
    return;
  }
  const item = await response.json();
  lookupMessage.textContent = `${item.title} (${item.status_display})`;
});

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