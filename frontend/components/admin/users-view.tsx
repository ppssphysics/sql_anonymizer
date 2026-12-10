"use client";

import {
  KeyRound,
  Lock,
  Search,
  ShieldCheck,
  ShieldMinus,
  ShieldPlus,
  UserCheck,
  UserPlus,
  Users as UsersIcon,
  UserX,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { adminUsers, type AdminUser, type TemporaryPassword } from "@/lib/api";
import { cn } from "@/lib/cn";
import { dateTime, plural, relativeTime } from "@/lib/format";
import { useSession } from "../SessionProvider";
import { PageHeader } from "../shell/page-header";
import { Button } from "../ui/button";
import { Card } from "../ui/card";
import { Chip } from "../ui/chip";
import { CopyButton } from "../ui/copy-button";
import { Dialog } from "../ui/dialog";
import { EmptyState } from "../ui/empty-state";
import { ErrorAlert } from "../ui/error-alert";
import { Field, TextInput } from "../ui/field";
import { Segmented } from "../ui/segmented";
import { useToast } from "../ui/toast";
import { Tooltip } from "../ui/tooltip";

type Role = "user" | "admin";
type Confirm = {
  user: AdminUser;
  title: string;
  description: string;
  confirmLabel: string;
  done: string;
  icon: LucideIcon;
  tone: "accent" | "danger" | "warn";
  run: () => Promise<AdminUser | TemporaryPassword>;
};

export function UsersView() {
  const toast = useToast();
  const { session } = useSession();
  const me = session?.user?.username;
  const [users, setUsers] = useState<AdminUser[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [q, setQ] = useState("");
  const [creating, setCreating] = useState(false);
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const [confirmError, setConfirmError] = useState<unknown>(null);
  const [temp, setTemp] = useState<{ result: TemporaryPassword; created: boolean } | null>(null);

  useEffect(() => {
    adminUsers.list().then((l) => setUsers(l.items), setError);
  }, []);

  function upsert(u: AdminUser) {
    setUsers((all) => {
      const list = all ?? [];
      const i = list.findIndex((x) => x.id === u.id);
      const next = i >= 0 ? list.map((x) => (x.id === u.id ? u : x)) : [...list, u];
      return next.sort((a, b) => a.username.localeCompare(b.username));
    });
  }

  async function runConfirm() {
    if (!confirm) return;
    setConfirmBusy(true);
    setConfirmError(null);
    try {
      const out = await confirm.run();
      if ("temporary_password" in out) {
        upsert(out.user);
        setTemp({ result: out, created: false });
      } else {
        upsert(out);
        toast(confirm.done);
      }
      setConfirm(null);
    } catch (e) {
      setConfirmError(e);
    } finally {
      setConfirmBusy(false);
    }
  }

  function ask(c: Confirm) {
    setConfirmError(null);
    setConfirm(c);
  }

  const counts = useMemo(() => {
    const u = users ?? [];
    return {
      total: u.length,
      admins: u.filter((x) => x.role === "admin").length,
      disabled: u.filter((x) => !x.is_active).length,
      locked: u.filter((x) => x.locked).length,
    };
  }, [users]);
  const needle = q.trim().toLowerCase();
  const shown = (users ?? []).filter((u) => !needle || u.username.includes(needle));

  return (
    <>
      <PageHeader
        title="Users"
        description="Accounts that can use the tool. There is no self-registration: create accounts here and hand over the temporary password."
        aside={
          <Button variant="primary" icon={UserPlus} onClick={() => setCreating(true)}>
            New user
          </Button>
        }
      />
      <ErrorAlert error={error} />
      {!(error && !users) && (
        <Card className="overflow-hidden">
          <div className="flex flex-wrap items-center gap-3 border-b border-border-soft px-4 py-3">
            <div className="relative w-64">
              <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-faint" aria-hidden />
              <TextInput aria-label="Search users" placeholder="Search by username" className="pl-8" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <div className="flex flex-wrap gap-1.5 text-xs" aria-label="Summary">
              <Chip>{plural(counts.total, "user")}</Chip>
              <Chip tone="accent" icon={ShieldCheck}>
                {plural(counts.admins, "admin")}
              </Chip>
              {counts.disabled > 0 && <Chip tone="neutral" icon={UserX}>{counts.disabled} disabled</Chip>}
              {counts.locked > 0 && <Chip tone="warn" icon={Lock}>{counts.locked} locked</Chip>}
            </div>
          </div>
          {users && shown.length === 0 ? (
            <EmptyState icon={UsersIcon} title={needle ? "No user matches" : "No users yet"} />
          ) : (
            <div className="overflow-x-auto">
              <table className="users w-full min-w-[920px] text-sm">
                <thead className="border-b border-border bg-surface-muted text-left text-xs uppercase tracking-[0.06em] text-muted">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">User</th>
                    <th className="px-4 py-2.5 font-medium">Role</th>
                    <th className="px-4 py-2.5 font-medium">Status</th>
                    <th className="px-4 py-2.5 font-medium">Last login</th>
                    <th className="px-4 py-2.5 font-medium">Created</th>
                    <th className="px-4 py-2.5 text-right font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((u) => {
                    const self = u.username === me;
                    return (
                      <tr key={u.id} className={cn("border-b border-border-soft last:border-0 hover:bg-surface-muted", !u.is_active && "text-muted")}>
                        <td className="px-4 py-3">
                          <span className="inline-flex items-center gap-2.5">
                            <span
                              className={cn(
                                "grid size-8 place-items-center rounded-full text-[11px] font-semibold",
                                u.is_active ? "bg-accent text-white" : "bg-surface-sunken text-faint",
                              )}
                            >
                              {u.username.slice(0, 2).toUpperCase()}
                            </span>
                            <span className="font-medium text-ink">{u.username}</span>
                            {self && <Chip tone="accent">You</Chip>}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          {u.role === "admin" ? (
                            <Chip tone="accent" icon={ShieldCheck}>
                              Admin
                            </Chip>
                          ) : (
                            <Chip>User</Chip>
                          )}
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex flex-wrap gap-1.5">
                            {u.is_active ? <Chip tone="ok">Active</Chip> : <Chip tone="neutral" icon={UserX}>Disabled</Chip>}
                            {u.locked && (
                              <Chip tone="warn" icon={Lock} title={u.locked_until ? `Until ${dateTime(u.locked_until)}` : undefined}>
                                Locked
                              </Chip>
                            )}
                            {u.must_change_password && <Chip tone="warn" icon={KeyRound}>Must change password</Chip>}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-xs whitespace-nowrap" title={u.last_login_at ? dateTime(u.last_login_at) : undefined}>
                          {u.last_login_at ? relativeTime(u.last_login_at) : <span className="text-faint">Never</span>}
                        </td>
                        <td className="px-4 py-3 text-xs whitespace-nowrap text-muted" title={dateTime(u.created_at)}>
                          {relativeTime(u.created_at)}
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex items-center justify-end gap-1.5">
                            <Button
                              size="sm"
                              icon={KeyRound}
                              onClick={() =>
                                ask({
                                  user: u,
                                  title: `Reset ${u.username}'s password?`,
                                  description: "Their current password stops working immediately. You get a temporary password to give them; they must change it at first login. This also unlocks the account.",
                                  confirmLabel: "Reset password",
                                  done: `${u.username}'s password was reset`,
                                  icon: KeyRound,
                                  tone: "warn",
                                  run: () => adminUsers.resetPassword(u.id),
                                })
                              }
                            >
                              Reset password
                            </Button>
                            <SelfGuard self={self}>
                              {u.role === "admin" ? (
                                <Button
                                  size="sm"
                                  icon={ShieldMinus}
                                  disabled={self}
                                  onClick={() =>
                                    ask({
                                      user: u,
                                      title: `Make ${u.username} a regular user?`,
                                      description: "They lose access to the Users and Audit log pages.",
                                      confirmLabel: "Remove admin role",
                                      done: `${u.username} is now a regular user`,
                                      icon: ShieldMinus,
                                      tone: "warn",
                                      run: () => adminUsers.update(u.id, { role: "user" }),
                                    })
                                  }
                                >
                                  Make user
                                </Button>
                              ) : (
                                <Button
                                  size="sm"
                                  icon={ShieldPlus}
                                  onClick={() =>
                                    ask({
                                      user: u,
                                      title: `Make ${u.username} an administrator?`,
                                      description: "Administrators manage accounts and read the audit log. They still cannot see other users' jobs.",
                                      confirmLabel: "Make admin",
                                      done: `${u.username} is now an administrator`,
                                      icon: ShieldPlus,
                                      tone: "accent",
                                      run: () => adminUsers.update(u.id, { role: "admin" }),
                                    })
                                  }
                                >
                                  Make admin
                                </Button>
                              )}
                            </SelfGuard>
                            <SelfGuard self={self}>
                              {u.is_active && !u.locked ? (
                                <Button
                                  size="sm"
                                  variant="danger-ghost"
                                  icon={UserX}
                                  disabled={self}
                                  onClick={() =>
                                    ask({
                                      user: u,
                                      title: `Disable ${u.username}?`,
                                      description: "They are logged out on their next request and cannot log in until re-enabled. Their jobs and audit trail are kept.",
                                      confirmLabel: "Disable account",
                                      done: `${u.username} disabled`,
                                      icon: UserX,
                                      tone: "danger",
                                      run: () => adminUsers.update(u.id, { is_active: false }),
                                    })
                                  }
                                >
                                  Disable
                                </Button>
                              ) : (
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  icon={UserCheck}
                                  onClick={() =>
                                    ask({
                                      user: u,
                                      title: u.is_active ? `Unlock ${u.username}?` : `Enable ${u.username}?`,
                                      description: u.is_active
                                        ? "The account was locked after too many wrong passwords. Unlocking lets them try again now."
                                        : "They can log in again with their current password.",
                                      confirmLabel: u.is_active ? "Unlock" : "Enable account",
                                      done: u.is_active ? `${u.username} unlocked` : `${u.username} enabled`,
                                      icon: UserCheck,
                                      tone: "accent",
                                      run: () => adminUsers.update(u.id, { is_active: true }),
                                    })
                                  }
                                >
                                  {u.is_active ? "Unlock" : "Enable"}
                                </Button>
                              )}
                            </SelfGuard>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {!users && !error && <div className="h-40 animate-pulse bg-surface-muted" aria-label="Loading" />}
            </div>
          )}
        </Card>
      )}

      <CreateUserDialog
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={(r) => {
          upsert(r.user);
          setCreating(false);
          setTemp({ result: r, created: true });
        }}
      />

      <Dialog
        open={confirm !== null}
        onClose={() => !confirmBusy && setConfirm(null)}
        title={confirm?.title ?? ""}
        description={confirm?.description}
        icon={confirm?.icon}
        tone={confirm?.tone}
        footer={
          <>
            <Button onClick={() => setConfirm(null)} disabled={confirmBusy}>
              Cancel
            </Button>
            <Button variant={confirm?.tone === "danger" ? "danger" : "primary"} loading={confirmBusy} onClick={runConfirm}>
              {confirm?.confirmLabel}
            </Button>
          </>
        }
      >
        {confirmError ? <ErrorAlert error={confirmError} /> : null}
      </Dialog>

      <TemporaryPasswordDialog value={temp} onClose={() => setTemp(null)} />
    </>
  );
}

function SelfGuard({ self, children }: { self: boolean; children: React.ReactNode }) {
  if (!self) return <>{children}</>;
  return <Tooltip label="You cannot disable or demote your own account">{children}</Tooltip>;
}

function CreateUserDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (r: TemporaryPassword) => void;
}) {
  const [username, setUsername] = useState("");
  const [role, setRole] = useState<Role>("user");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (open) {
      setUsername("");
      setRole("user");
      setError(null);
    }
  }, [open]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onCreated(await adminUsers.create(username, role));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onClose={() => !busy && onClose()} title="New user" description="A temporary password is generated; the user must change it at first login." icon={UserPlus}>
      <form onSubmit={submit} className="space-y-4">
        <ErrorAlert error={error} />
        <Field label="Username" htmlFor="new-username" hint="2–64 characters: lower-case letters, digits, '.', '_' or '-'.">
          <TextInput
            id="new-username"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            autoFocus
            required
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
        </Field>
        <div>
          <div className="text-sm font-medium text-ink">Role</div>
          <div className="mt-1.5">
            <Segmented
              label="Role"
              value={role}
              onChange={setRole}
              options={[
                { value: "user", label: "User" },
                { value: "admin", label: "Administrator", icon: ShieldCheck },
              ]}
            />
          </div>
          <p className="mt-1.5 text-xs text-muted">
            {role === "admin" ? "Can also manage users and read the audit log." : "Can anonymize and restore scripts."}
          </p>
        </div>
        <div className="flex justify-end gap-2 pt-2">
          <Button onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" icon={UserPlus} loading={busy} disabled={!username.trim()}>
            Create user
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function TemporaryPasswordDialog({
  value,
  onClose,
}: {
  value: { result: TemporaryPassword; created: boolean } | null;
  onClose: () => void;
}) {
  const name = value?.result.user.username ?? "";
  return (
    <Dialog
      open={value !== null}
      onClose={onClose}
      title={value?.created ? `${name} was created` : `${name}'s password was reset`}
      description="Give this temporary password to the user over a secure channel. They must change it at first login."
      icon={KeyRound}
      tone="ok"
      footer={
        <Button variant="primary" onClick={onClose}>
          Done
        </Button>
      }
    >
      {value && (
        <>
          <div className="flex items-center gap-2 rounded-lg border border-border bg-surface-muted p-2 pl-3">
            <code aria-label="Temporary password" className="min-w-0 flex-1 font-mono text-[15px] font-medium tracking-wide break-all text-ink select-all">
              {value.result.temporary_password}
            </code>
            <CopyButton size="sm" text={value.result.temporary_password} label="Copy" toastLabel="Temporary password copied" />
          </div>
          <p className="mt-3 flex items-center gap-1.5 text-xs text-warn-text">
            <Lock className="size-3.5" aria-hidden />
            Shown only once. It is not stored in clear and cannot be displayed again.
          </p>
        </>
      )}
    </Dialog>
  );
}
