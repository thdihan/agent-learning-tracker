import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Copy, KeyRound, LogOut, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { authApi, type AgentToken, type AuthUser } from '../lib/api'
import { SESSION_KEY, useAdoptSession } from '../lib/session'
import { Button, FormError, TextInput } from './Form'

function when(iso: string | null): string {
  if (!iso) return 'never'
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

/** Name, password, and sign out for the signed-in account. */
export function AccountSection({ user }: { user: AuthUser }) {
  const qc = useQueryClient()
  const adopt = useAdoptSession()
  const [name, setName] = useState(user.name)
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [changed, setChanged] = useState(false)
  const rename = useMutation({ mutationFn: authApi.rename, onSuccess: (s) => qc.setQueryData(SESSION_KEY, s) })
  const password = useMutation({
    mutationFn: authApi.changePassword,
    onSuccess: (s) => {
      qc.setQueryData(SESSION_KEY, s)
      setCurrent('')
      setNext('')
      setChanged(true)
    },
  })
  const logout = useMutation({ mutationFn: authApi.logout, onSuccess: adopt })
  return (
    <section aria-labelledby="account-heading" className="border-t border-hairline pt-8">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 id="account-heading" className="text-heading text-ink">
          Account
        </h2>
        <Button variant="quiet" onClick={() => logout.mutate()} disabled={logout.isPending}>
          <LogOut size={14} aria-hidden /> Sign out
        </Button>
      </div>
      <p className="mt-1 text-body-sm text-ink-subtle">
        Signed in as <span className="font-medium text-ink">{user.email}</span>
        {user.is_owner ? ' · owner of this tracker' : ''}. Your goals, notes and files are yours alone.
      </p>
      <form
        className="mt-5 flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          rename.mutate(name)
        }}
      >
        <div className="min-w-[240px] flex-1">
          <TextInput label="Name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <Button type="submit" disabled={rename.isPending || name.trim() === user.name}>
          {rename.isSuccess && name.trim() === user.name ? <Check size={14} aria-hidden /> : null}
          {rename.isSuccess && name.trim() === user.name ? 'Saved' : 'Save name'}
        </Button>
      </form>
      <FormError error={rename.error} />
      <form
        className="mt-6 space-y-4 rounded-lg border border-hairline bg-surface-1 p-4 md:p-5"
        onSubmit={(e) => {
          e.preventDefault()
          password.mutate({ current_password: current, new_password: next })
        }}
        onChange={() => setChanged(false)}
      >
        <h3 className="text-body font-semibold text-ink">Change password</h3>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextInput
            label="Current password"
            type="password"
            autoComplete="current-password"
            required
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
          <TextInput
            label="New password"
            type="password"
            autoComplete="new-password"
            required
            minLength={8}
            value={next}
            onChange={(e) => setNext(e.target.value)}
            hint="At least 8 characters. Other devices are signed out."
          />
        </div>
        <FormError error={password.error} />
        <div className="flex items-center gap-3">
          <Button type="submit" variant="primary" disabled={password.isPending}>
            {password.isPending ? 'Saving…' : 'Change password'}
          </Button>
          {changed && (
            <span role="status" className="inline-flex items-center gap-1 text-body-sm text-success">
              <Check size={14} aria-hidden /> Password changed
            </span>
          )}
        </div>
      </form>
    </section>
  )
}

/** Agent tokens: how an agent (Claude Code, Claude Desktop, any MCP client) acts for this account. */
export function AgentTokensSection() {
  const qc = useQueryClient()
  const tokens = useQuery({ queryKey: ['agent-tokens'], queryFn: authApi.tokens })
  const [name, setName] = useState('')
  const [fresh, setFresh] = useState<AgentToken | null>(null)
  const create = useMutation({
    mutationFn: authApi.createToken,
    onSuccess: (t) => {
      setFresh(t)
      setName('')
      void qc.invalidateQueries({ queryKey: ['agent-tokens'] })
    },
  })
  const revoke = useMutation({
    mutationFn: authApi.revokeToken,
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['agent-tokens'] }),
  })
  return (
    <section aria-labelledby="tokens-heading" className="border-t border-hairline pt-8">
      <h2 id="tokens-heading" className="text-heading text-ink">
        Agent tokens
      </h2>
      <p className="mt-1 max-w-[68ch] text-body-sm text-ink-subtle">
        Your agent connects to <code className="text-ink">{window.location.origin}/mcp</code> with one of these tokens,
        and then sees and changes only your data. Make one per agent or device, so you can revoke one without the others.
      </p>
      <form
        className="mt-5 flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          create.mutate(name || 'Agent')
        }}
      >
        <div className="min-w-[240px] flex-1">
          <TextInput
            label="Token name"
            placeholder="e.g. Claude Code on my laptop"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>
        <Button type="submit" variant="primary" disabled={create.isPending}>
          <KeyRound size={14} aria-hidden /> Create token
        </Button>
      </form>
      <FormError error={create.error} />
      {fresh?.token && <NewToken token={fresh.token} onDone={() => setFresh(null)} />}
      {tokens.data && tokens.data.length > 0 && (
        <ul className="mt-5 divide-y divide-hairline rounded-lg border border-hairline bg-surface-1">
          {tokens.data.map((t) => (
            <li key={t.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3">
              <span className="min-w-0 flex-1">
                <span className="block text-body text-ink">{t.name}</span>
                <span className="block text-caption text-ink-subtle">
                  <code>{t.hint}…</code> · made {when(t.created_at)} · last used {when(t.last_used_at)}
                </span>
              </span>
              <Button
                variant="quiet"
                onClick={() => {
                  if (window.confirm(`Revoke “${t.name}”? Agents using it lose access at once.`)) revoke.mutate(t.id)
                }}
                disabled={revoke.isPending}
              >
                <Trash2 size={14} aria-hidden /> Revoke
              </Button>
            </li>
          ))}
        </ul>
      )}
      <FormError error={revoke.error ?? tokens.error} />
    </section>
  )
}

/** A token is shown once, with the MCP settings to paste. */
function NewToken({ token, onDone }: { token: string; onDone: () => void }) {
  const config = JSON.stringify(
    {
      mcpServers: {
        'learning-tracker': {
          type: 'http',
          url: `${window.location.origin}/mcp`,
          headers: { Authorization: `Bearer ${token}` },
        },
      },
    },
    null,
    2,
  )
  return (
    <div role="status" className="mt-5 rounded-lg border border-success/45 bg-success/10 p-4 md:p-5">
      <p className="text-body font-semibold text-ink">Copy your token now. It won't be shown again.</p>
      <CopyRow value={token} label="Copy token" />
      <p className="mt-4 text-body-sm text-ink-muted">
        For Claude Code, add it to <code className="text-ink">.mcp.json</code> (other MCP clients take the same URL and
        header):
      </p>
      <pre className="mt-2 overflow-x-auto rounded-md border border-hairline bg-surface-1 p-3 text-caption text-ink">
        {config}
      </pre>
      <div className="mt-3 flex gap-2">
        <CopyButton value={config} label="Copy settings" />
        <Button variant="quiet" onClick={onDone}>
          Done
        </Button>
      </div>
    </div>
  )
}

function CopyRow({ value, label }: { value: string; label: string }) {
  return (
    <div className="mt-2 flex items-center gap-2">
      <code className="min-w-0 flex-1 truncate rounded-md border border-hairline bg-surface-1 px-3 py-2 text-body-sm text-ink">
        {value}
      </code>
      <CopyButton value={value} label={label} />
    </div>
  )
}

function CopyButton({ value, label }: { value: string; label: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <Button
      onClick={() => {
        void navigator.clipboard?.writeText(value)
        setCopied(true)
        setTimeout(() => setCopied(false), 2000)
      }}
    >
      {copied ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
      {copied ? 'Copied' : label}
    </Button>
  )
}
