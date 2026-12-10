import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { UsersView } from "@/components/admin/users-view";
import { SessionProvider } from "@/components/SessionProvider";
import { ToastProvider } from "@/components/ui/toast";
import { mockFetch } from "./fixtures";

const ADMIN_SESSION = { authenticated: true, user: { username: "root", role: "admin", must_change_password: false }, csrf_token: "tok" };

function user(username: string, overrides: Record<string, unknown> = {}) {
  return {
    id: `id-${username}`, username, role: "user", is_active: true, locked: false, locked_until: null,
    must_change_password: false, created_at: "2026-12-01T10:00:00Z", last_login_at: null, ...overrides,
  };
}

const LIST = { items: [user("alice"), user("bob", { locked: true }), user("carol", { is_active: false }), user("root", { role: "admin" })] };

function setup(routes: Record<string, (init?: RequestInit) => { status?: number; body: unknown }> = {}) {
  const calls = mockFetch({
    "GET /api/session": () => ({ body: ADMIN_SESSION }),
    "GET /api/admin/users": () => ({ body: LIST }),
    ...routes,
  });
  render(
    <SessionProvider>
      <ToastProvider>
        <UsersView />
      </ToastProvider>
    </SessionProvider>,
  );
  return calls;
}

const row = async (name: string) => (await screen.findByText(name, { selector: "span.font-medium" })).closest("tr")!;

afterEach(() => vi.unstubAllGlobals());

describe("UsersView", () => {
  it("lists users with their status and protects the admin's own row", async () => {
    setup();
    expect(within(await row("bob")).getByText("Locked")).toBeInTheDocument();
    expect(within(await row("bob")).getByRole("button", { name: "Unlock" })).toBeInTheDocument();
    expect(within(await row("carol")).getByText("Disabled")).toBeInTheDocument();
    expect(within(await row("carol")).getByRole("button", { name: "Enable" })).toBeInTheDocument();
    const me = await row("root");
    await waitFor(() => expect(within(me).getByText("You")).toBeInTheDocument());
    expect(within(me).getByRole("button", { name: "Disable" })).toBeDisabled();
    expect(within(me).getByRole("button", { name: "Make user" })).toBeDisabled();
    expect(screen.getByText("4 users")).toBeInTheDocument();
    expect(screen.getByText("1 admin")).toBeInTheDocument();
  });

  it("creates a user and shows the temporary password once", async () => {
    const calls = setup({
      "POST /api/admin/users": () => ({
        status: 201,
        body: { user: user("dave", { role: "admin", must_change_password: true }), temporary_password: "Temp-Pass-123456789" },
      }),
    });
    await row("alice");
    await userEvent.click(screen.getByRole("button", { name: "New user" }));
    await userEvent.type(screen.getByLabelText("Username"), "dave");
    await userEvent.click(screen.getByRole("radio", { name: "Administrator" }));
    await userEvent.click(screen.getByRole("button", { name: "Create user" }));

    expect(await screen.findByText("dave was created")).toBeInTheDocument();
    expect(screen.getByLabelText("Temporary password")).toHaveTextContent("Temp-Pass-123456789");
    const post = calls.find((c) => c.key === "POST /api/admin/users")!;
    expect(JSON.parse(post.init!.body as string)).toEqual({ username: "dave", role: "admin" });
    expect((post.init!.headers as Record<string, string>)["X-CSRF-Token"]).toBe("tok");

    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByText("Temp-Pass-123456789")).toBeNull()); // gone for good
    expect(within(await row("dave")).getByText("Must change password")).toBeInTheDocument();
  });

  it("shows server errors inside the create dialog", async () => {
    setup({
      "POST /api/admin/users": () => ({ status: 409, body: { error: { code: "username_taken", message: "A user named alice already exists." } } }),
    });
    await row("alice");
    await userEvent.click(screen.getByRole("button", { name: "New user" }));
    await userEvent.type(screen.getByLabelText("Username"), "alice");
    await userEvent.click(screen.getByRole("button", { name: "Create user" }));
    expect(await screen.findByText("A user named alice already exists.")).toBeInTheDocument();
  });

  it("asks before disabling, then updates the row", async () => {
    const calls = setup({ "PATCH /api/admin/users/id-alice": () => ({ body: user("alice", { is_active: false }) }) });
    await userEvent.click(within(await row("alice")).getByRole("button", { name: "Disable" }));
    expect(screen.getByText("Disable alice?")).toBeInTheDocument();
    expect(calls.some((c) => c.key.startsWith("PATCH"))).toBe(false); // nothing happens before confirming
    await userEvent.click(screen.getByRole("button", { name: "Disable account" }));
    await waitFor(() => expect(within(screen.getByText("alice", { selector: "span.font-medium" }).closest("tr")!).getByText("Disabled")).toBeInTheDocument());
    expect(JSON.parse(calls.find((c) => c.key.startsWith("PATCH"))!.init!.body as string)).toEqual({ is_active: false });
    expect(await screen.findByText("alice disabled")).toBeInTheDocument();
  });

  it("resets a password after confirmation and shows the new temporary password", async () => {
    setup({
      "POST /api/admin/users/id-bob/reset-password": () => ({
        body: { user: user("bob", { must_change_password: true }), temporary_password: "New-Temp-987654321" },
      }),
    });
    await userEvent.click(within(await row("bob")).getByRole("button", { name: "Reset password" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Reset password" }));
    expect(await screen.findByText("bob's password was reset")).toBeInTheDocument();
    expect(screen.getByLabelText("Temporary password")).toHaveTextContent("New-Temp-987654321");
    expect(within(await row("bob")).queryByText("Locked")).toBeNull();
  });

  it("cancelling a confirmation changes nothing", async () => {
    const calls = setup();
    await userEvent.click(within(await row("alice")).getByRole("button", { name: "Make admin" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(calls.some((c) => c.key.startsWith("PATCH"))).toBe(false);
  });
});
