/* CloudGuard Frontend Helpers — Theme Toggle, CSRF Fetch & UI Actions */

(function () {
  const root = document.documentElement;
  const savedTheme = localStorage.getItem("cg-theme") || "light";
  root.setAttribute("data-theme", savedTheme);

  window.toggleTheme = function () {
    const current = root.getAttribute("data-theme") === "dark" ? "dark" : "light";
    const next = current === "dark" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    localStorage.setItem("cg-theme", next);
    const label = document.getElementById("themeToggleLabel");
    if (label) label.textContent = next === "dark" ? "Light Mode" : "Dark Mode";
  };

  document.addEventListener("DOMContentLoaded", function () {
    const label = document.getElementById("themeToggleLabel");
    if (label) {
      label.textContent = root.getAttribute("data-theme") === "dark" ? "Light Mode" : "Dark Mode";
    }
  });
})();

function getCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") : "";
}

async function apiRequest(url, method = "GET", body = null) {
  const headers = { "Accept": "application/json" };
  if (method !== "GET") {
    headers["X-CSRFToken"] = getCsrfToken();
  }
  if (body !== null) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(url, {
    method: method,
    headers: headers,
    body: body !== null ? JSON.stringify(body) : null,
  });

  let data = {};
  try {
    data = await response.json();
  } catch (e) {
    data = {};
  }

  if (!response.ok) {
    throw new Error(data.error || `Request failed with status ${response.status}`);
  }
  return data;
}

function showAlertBanner(containerId, message, type = "danger") {
  const box = document.getElementById(containerId);
  if (!box) return;
  box.innerHTML = `<div class="alert alert-${type} alert-dismissible fade show py-2" role="alert">
    <span>${escapeHtml(message)}</span>
    <button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Close"></button>
  </div>`;
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text == null ? "" : String(text);
  return div.innerHTML;
}

function toggleSidebar() {
  const sidebar = document.getElementById("cgSidebar");
  if (sidebar) sidebar.classList.toggle("open");
}
