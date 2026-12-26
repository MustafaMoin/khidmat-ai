/* API client with automatic CSRF synchronizer token handling and clean error normalization. */
(function () {
  "use strict";

  let csrfToken = null;

  function setCsrfToken(tok) {
    csrfToken = tok || null;
  }

  async function request(path, options = {}) {
    const method = (options.method || (options.body !== undefined ? "POST" : "GET")).toUpperCase();
    const headers = Object.assign({}, options.headers || {});
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if (method !== "GET" && method !== "HEAD" && csrfToken) {
      headers["X-CSRF-Token"] = csrfToken;
    }

    let resp;
    try {
      resp = await fetch(path, {
        method,
        headers,
        credentials: "same-origin",
        body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      });
    } catch {
      const err = new Error("Network error. Please verify the server is running.");
      err.status = 0;
      throw err;
    }

    const contentType = resp.headers.get("content-type") || "";
    const data = contentType.includes("application/json") ? await resp.json() : await resp.text();
    if (!resp.ok) {
      const msg = (data && data.error) || `Request failed (${resp.status})`;
      const err = new Error(msg);
      err.status = resp.status;
      err.code = data && data.code;
      err.field = data && data.field;
      throw err;
    }
    return data;
  }

  const get = (path) => request(path, { method: "GET" });
  const post = (path, body) => request(path, { method: "POST", body: body || {} });
  const patch = (path, body) => request(path, { method: "PATCH", body: body || {} });

  window.KhidmatApi = { setCsrfToken, get, post, patch };
})();
