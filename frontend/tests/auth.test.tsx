import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { LoginView } from "@/components/LoginView";
import { PasswordView } from "@/components/PasswordView";
import { api, ApiError } from "@/lib/api";
import { loginUrl, safeNext } from "@/lib/nav";
import { mockFetch } from "./fixtures";

const ANON = { authenticated: false, user: null, csrf_token: "t0" };
const ALICE = { authenticated: true, user: { username: "alice", role: "user", must_change_password: false }, csrf_token: "t1" };

let assign: ReturnType<typeof vi.fn>;
function stubLocation(pathname: string) {
  assign = vi.fn();
  Object.defineProperty(window, "location", {
    value: { ...window.location, pathname, assign },
    writable: true,
    configurable: true,
  });
}

afterEach(() => vi.unstubAllGlobals());

describe("safeNext (no open redirects)", () => {
  it.each([
    ["/deanonymize", "/deanonymize"],
    ["%2Fdeanonymize%3Fx%3D1", "/deanonymize?x=1"],
    [null, "/"],
    ["", "/"],
    ["https://evil.example/", "/"],
    ["//evil.example", "/"],
    ["/\\evil.example", "/"],
    ["%2F%2Fevil.example", "/"],
    ["javascript:alert(1)", "/"],
    ["/login?next=/x", "/"],
    ["/api/jobs", "/"],
    ["/%0d%0aSet-Cookie:x", "/"],
    ["%E0%A4%A", "/"],
  ])("%s -> %s", (input, expected) => {
    expect(safeNext(input)).toBe(expected);
  });

  it("builds the login URL with a safe next", () => {
    expect(loginUrl("/deanonymize")).toBe("/login?next=%2Fdeanonymize");
    expect(loginUrl("/")).toBe("/login");
  });
});

describe("LoginView", () => {
  it("logs in with the CSRF token and goes to the requested page", async () => {
    stubLocation("/login");
    const calls = mockFetch({ "GET /api/session": () => ({ body: ANON }), "POST /api/login": () => ({ body: ALICE }) });
    render(<LoginView next="/deanonymize" />);
    await userEvent.type(screen.getByLabelText("Username"), "alice");
    await userEvent.type(screen.getByLabelText("Password"), "correct horse battery staple");
    await userEvent.click(screen.getByRole("button", { name: "Log in" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/deanonymize"));
    const post = calls.find((c) => c.key === "POST /api/login")!;
    expect((post.init!.headers as Record<string, string>)["X-CSRF-Token"]).toBe("t0");
    expect(JSON.parse(post.init!.body as string)).toEqual({ username: "alice", password: "correct horse battery staple" });
  });

  it("ignores an unsafe next", async () => {
    stubLocation("/login");
    mockFetch({ "GET /api/session": () => ({ body: ANON }), "POST /api/login": () => ({ body: ALICE }) });
    render(<LoginView next="//evil.example" />);
    await userEvent.type(screen.getByLabelText("Username"), "alice");
    await userEvent.type(screen.getByLabelText("Password"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Log in" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/"));
  });

  it("sends a user with a temporary password to the password page", async () => {
    stubLocation("/login");
    const forced = { ...ALICE, user: { ...ALICE.user, must_change_password: true } };
    mockFetch({ "GET /api/session": () => ({ body: ANON }), "POST /api/login": () => ({ body: forced }) });
    render(<LoginView next="/deanonymize" />);
    await userEvent.type(screen.getByLabelText("Username"), "alice");
    await userEvent.type(screen.getByLabelText("Password"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Log in" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/account/password"));
  });

  it("shows the error and clears the password on failure", async () => {
    stubLocation("/login");
    mockFetch({
      "GET /api/session": () => ({ body: ANON }),
      "POST /api/login": () => ({ status: 401, body: { error: { code: "login_failed", message: "Invalid username or password, or the account is temporarily locked." } } }),
    });
    render(<LoginView next={null} />);
    await userEvent.type(screen.getByLabelText("Username"), "alice");
    await userEvent.type(screen.getByLabelText("Password"), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid username or password");
    expect(screen.getByLabelText("Password")).toHaveValue("");
    expect(assign).not.toHaveBeenCalled(); // a failed login is not a redirect-to-login 401
  });
});

describe("PasswordView", () => {
  it("checks that both new passwords match before calling the API", async () => {
    stubLocation("/account/password");
    const calls = mockFetch({ "GET /api/session": () => ({ body: ALICE }) });
    render(<PasswordView />);
    await userEvent.type(screen.getByLabelText("Current password"), "old password 123");
    await userEvent.type(screen.getByLabelText(/New password/), "a new passphrase 1");
    await userEvent.type(screen.getByLabelText("Repeat the new password"), "a new passphrase 2");
    await userEvent.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("do not match");
    expect(calls.some((c) => c.key === "POST /api/account/password")).toBe(false);
  });
});

describe("API client redirects", () => {
  it("goes to the login page (with next) on 401", async () => {
    stubLocation("/deanonymize");
    mockFetch({ "GET /api/jobs": () => ({ status: 401, body: { error: { code: "not_authenticated", message: "Please log in." } } }) });
    await expect(api.jobs("anonymize")).rejects.toBeInstanceOf(ApiError);
    expect(assign).toHaveBeenCalledWith("/login?next=%2Fdeanonymize");
  });

  it("goes to the password page when a change is required", async () => {
    stubLocation("/");
    mockFetch({ "GET /api/config": () => ({ status: 403, body: { error: { code: "password_change_required", message: "Please change your temporary password first." } } }) });
    await expect(api.config()).rejects.toBeInstanceOf(ApiError);
    expect(assign).toHaveBeenCalledWith("/account/password");
  });
});
