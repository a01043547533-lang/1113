// 관리자 API 를 부르는 함수 모음. 로그인이 풀렸으면 AuthError 를 던져 화면이 로그인 창을 띄우게 한다.

export class AuthError extends Error {}

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function call(method, path, body, raw) {
  let res;
  try {
    res = await fetch(`/api/admin${path}`, {
      method,
      credentials: "same-origin",
      headers: raw ? { "Content-Type": "application/octet-stream" } : body ? { "Content-Type": "application/json" } : {},
      body: raw || (body ? JSON.stringify(body) : undefined),
    });
  } catch {
    throw new ApiError("서버에 닿지 못했습니다. 인터넷 연결을 확인하고 다시 해 주세요.", 0);
  }
  let data = null;
  try { data = await res.json(); } catch { /* 본문이 없는 응답 */ }
  if (res.ok) return data;
  const detail = data && typeof data.detail === "string" ? data.detail : null;
  if (res.status === 401 && path !== "/login" && path !== "/password") throw new AuthError(detail || "로그인이 필요합니다.");
  throw new ApiError(detail || `요청을 처리하지 못했습니다(${res.status}).`, res.status);
}

export const login = (email, password) => call("POST", "/login", { email, password });
export const logout = () => call("POST", "/logout");
export const me = () => call("GET", "/me");
export const keywordQueue = () => call("GET", "/keywords");

export const listGuides = () => call("GET", "/guides").then((d) => d.items);
export const getGuide = (slug) => call("GET", `/guides/${encodeURIComponent(slug)}`);
// originalSlug 가 있으면 그 글을 고치고, 없으면 새 글을 만든다
export const saveGuide = (guide, originalSlug) =>
  originalSlug ? call("PUT", `/guides/${encodeURIComponent(originalSlug)}`, guide) : call("POST", "/guides", guide);
export const deleteGuide = (slug) => call("DELETE", `/guides/${encodeURIComponent(slug)}`);
export const publish = () => call("POST", "/publish");

export const status = () => call("GET", "/status");
export const stats = (days) => call("GET", `/stats?days=${days}`);
export const uploadImage = (file) => call("POST", "/images", null, file).then((d) => d.url);

export const listAdmins = () => call("GET", "/admins").then((d) => d.items);
export const addAdmin = (email, password) => call("POST", "/admins", { email, password });
export const removeAdmin = (email) => call("DELETE", `/admins/${encodeURIComponent(email)}`);
export const changePassword = (current, next) => call("POST", "/password", { current, new: next });
