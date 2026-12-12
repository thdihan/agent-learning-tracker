import { useMutation } from '@tanstack/react-query'
import { ArrowLeft, Mail } from 'lucide-react'
import { type FormEvent, type ReactNode, useEffect, useState } from 'react'
import { Button, FormError, TextInput } from '../components/Form'
import { authApi, type AuthSession } from '../lib/api'
import { useAdoptSession } from '../lib/session'

type Step = 'login' | 'register' | 'forgot' | 'reset'

/** Sign in, create an account, or set a new password with an emailed code. */
export function SignInScreen({ session }: { session: AuthSession }) {
  const firstRun = session.has_accounts === false
  const [step, setStep] = useState<Step>(firstRun ? 'register' : 'login')
  const [email, setEmail] = useState('')
  const [notice, setNotice] = useState<string | null>(null)
  useEffect(() => {
    document.title = `${TITLES[step]} · Learning Tracker`
  }, [step])
  const go = (next: Step, message: string | null = null) => {
    setNotice(message)
    setStep(next)
  }
  return (
    <div className="grid min-h-dvh md:grid-cols-[minmax(320px,5fr)_7fr]">
      <Brand />
      <main id="main" className="flex items-start justify-center px-5 py-10 md:items-center md:px-12">
        <div className="w-full max-w-[400px]">
          <h1 className="font-display text-title text-ink">{TITLES[step]}</h1>
          <p className="mt-1.5 text-body-sm text-ink-subtle">
            {step === 'register' && firstRun
              ? 'Create the first account. It becomes the owner, and keeps any goals and notes already in this tracker.'
              : INTROS[step]}
          </p>
          {notice && (
            <p role="status" className="mt-4 rounded-md border border-success/40 bg-success/10 px-3 py-2 text-body-sm text-ink">
              {notice}
            </p>
          )}
          <div className="mt-6">
            {step === 'login' && (
              <LoginForm
                email={email}
                setEmail={setEmail}
                canRegister={session.registration_open}
                onForgot={() => go('forgot')}
                onRegister={() => go('register')}
              />
            )}
            {step === 'register' && (
              <RegisterForm email={email} setEmail={setEmail} firstRun={firstRun} onLogin={() => go('login')} />
            )}
            {step === 'forgot' && (
              <ForgotForm
                email={email}
                setEmail={setEmail}
                emailEnabled={session.email_enabled}
                onSent={(message) => go('reset', message)}
                onBack={() => go('login')}
              />
            )}
            {step === 'reset' && (
              <ResetForm email={email} onResend={() => go('forgot')} onBack={() => go('login')} />
            )}
          </div>
        </div>
      </main>
    </div>
  )
}

const TITLES: Record<Step, string> = {
  login: 'Sign in',
  register: 'Create your account',
  forgot: 'Reset your password',
  reset: 'Enter your code',
}

const INTROS: Record<Step, string> = {
  login: 'Your roadmaps, focuses and notes are where you left them.',
  register: 'Your goals, roadmaps and notes are yours alone: nobody else on this tracker sees them.',
  forgot: "We'll email you a six-digit code to set a new password.",
  reset: 'Type the code from the email and choose a new password.',
}

/** The tracker's own world: the navy rail and three coloured lines with their stations. */
function Brand() {
  return (
    <aside className="relative flex items-center gap-2.5 overflow-hidden bg-rail px-5 py-4 text-rail-ink md:flex-col md:items-start md:justify-between md:px-10 md:py-10">
      <span className="flex items-center gap-2.5">
        <img src="/favicon.svg" alt="" className="size-7" />
        <span className="font-display text-[1.0625rem] font-extrabold tracking-[-0.01em]">Learning Tracker</span>
      </span>
      <svg viewBox="0 0 320 220" className="hidden w-full max-w-[380px] md:block" aria-hidden>
        {LINES.map((line, i) => (
          <g key={line.color}>
            <path d={line.d} fill="none" stroke={line.color} strokeWidth={7} strokeLinecap="round" opacity={0.95} />
            {line.stations.map(([x, y], j) => (
              <circle
                key={j}
                cx={x}
                cy={y}
                r={7}
                fill={j < line.done ? line.color : 'var(--color-rail)'}
                stroke={line.color}
                strokeWidth={3.5}
              />
            ))}
            {i === 0 && <circle cx={line.stations[2][0]} cy={line.stations[2][1]} r={13} fill="none" stroke="var(--color-signal)" strokeWidth={3} />}
          </g>
        ))}
      </svg>
      <p className="hidden max-w-[34ch] text-body text-rail-subtle md:block">
        Pick a focus, tick topics off, and watch the line fill in. Your agent keeps the map up to date.
      </p>
    </aside>
  )
}

const LINES = [
  {
    color: 'var(--color-line-1)',
    d: 'M20 40 H140 Q160 40 170 60 L200 120 Q210 140 230 140 H300',
    stations: [
      [20, 40],
      [80, 40],
      [140, 40],
      [200, 120],
      [260, 140],
    ] as [number, number][],
    done: 2,
  },
  {
    color: 'var(--color-line-2)',
    d: 'M20 110 H300',
    stations: [
      [20, 110],
      [100, 110],
      [180, 110],
      [300, 110],
    ] as [number, number][],
    done: 1,
  },
  {
    color: 'var(--color-line-3)',
    d: 'M20 190 H110 Q130 190 140 170 L160 130 Q170 110 190 80 L220 40 H300',
    stations: [
      [20, 190],
      [100, 190],
      [220, 40],
      [300, 40],
    ] as [number, number][],
    done: 0,
  },
]

function Actions({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 pt-2">{children}</div>
}

function LinkButton({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="rounded-sm text-body-sm text-primary-hover underline-offset-2 hover:underline"
    >
      {children}
    </button>
  )
}

function useAuthMutation<T>(fn: (body: T) => Promise<AuthSession>) {
  const adopt = useAdoptSession()
  return useMutation({ mutationFn: fn, onSuccess: adopt })
}

function LoginForm({
  email,
  setEmail,
  canRegister,
  onForgot,
  onRegister,
}: {
  email: string
  setEmail: (v: string) => void
  canRegister: boolean
  onForgot: () => void
  onRegister: () => void
}) {
  const [password, setPassword] = useState('')
  const login = useAuthMutation(authApi.login)
  const submit = (e: FormEvent) => {
    e.preventDefault()
    login.mutate({ email, password })
  }
  return (
    <form className="space-y-4" onSubmit={submit} noValidate={false}>
      <TextInput
        label="Email"
        type="email"
        autoComplete="email"
        required
        autoFocus
        value={email}
        onChange={(e) => setEmail(e.target.value)}
      />
      <div>
        <TextInput
          label="Password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <div className="mt-1.5 text-right">
          <LinkButton onClick={onForgot}>Forgot password?</LinkButton>
        </div>
      </div>
      <FormError error={login.error} />
      <Actions>
        <Button type="submit" variant="primary" className="h-10 px-5" disabled={login.isPending}>
          {login.isPending ? 'Signing in…' : 'Sign in'}
        </Button>
        {canRegister && (
          <span className="text-body-sm text-ink-subtle">
            New here? <LinkButton onClick={onRegister}>Create an account</LinkButton>
          </span>
        )}
      </Actions>
    </form>
  )
}

function RegisterForm({
  email,
  setEmail,
  firstRun,
  onLogin,
}: {
  email: string
  setEmail: (v: string) => void
  firstRun: boolean
  onLogin: () => void
}) {
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const register = useAuthMutation(authApi.register)
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        register.mutate({ email, password, name })
      }}
    >
      <TextInput label="Name" autoComplete="name" autoFocus value={name} onChange={(e) => setName(e.target.value)} hint="Optional. Your agent uses it to greet you." />
      <TextInput
        label="Email"
        type="email"
        autoComplete="email"
        required
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        hint="For signing in and password reset codes."
      />
      <TextInput
        label="Password"
        type="password"
        autoComplete="new-password"
        required
        minLength={8}
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        hint="At least 8 characters."
      />
      <FormError error={register.error} />
      <Actions>
        <Button type="submit" variant="primary" className="h-10 px-5" disabled={register.isPending}>
          {register.isPending ? 'Creating…' : 'Create account'}
        </Button>
        {!firstRun && (
          <span className="text-body-sm text-ink-subtle">
            Have an account? <LinkButton onClick={onLogin}>Sign in</LinkButton>
          </span>
        )}
      </Actions>
    </form>
  )
}

function ForgotForm({
  email,
  setEmail,
  emailEnabled,
  onSent,
  onBack,
}: {
  email: string
  setEmail: (v: string) => void
  emailEnabled: boolean
  onSent: (message: string) => void
  onBack: () => void
}) {
  const forgot = useMutation({
    mutationFn: authApi.forgot,
    onSuccess: (r) =>
      onSent(
        r.email_enabled
          ? `If ${email} has an account, a code is on its way. It works for ${r.minutes} minutes; check spam if it doesn't arrive.`
          : `This tracker can't send email yet, so the code went to its server log. Ask the person who runs it for the code.`,
      ),
  })
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        forgot.mutate(email)
      }}
    >
      <TextInput
        label="Email"
        type="email"
        autoComplete="email"
        required
        autoFocus
        value={email}
        onChange={(e) => setEmail(e.target.value)}
      />
      {!emailEnabled && (
        <p className="text-body-sm text-ink-subtle">
          Email isn't set up on this tracker yet: the code will be written to the server log instead.
        </p>
      )}
      <FormError error={forgot.error} />
      <Actions>
        <Button type="submit" variant="primary" className="h-10 px-5" disabled={forgot.isPending}>
          <Mail size={15} aria-hidden /> {forgot.isPending ? 'Sending…' : 'Send code'}
        </Button>
        <BackLink onClick={onBack} />
      </Actions>
    </form>
  )
}

function ResetForm({ email, onResend, onBack }: { email: string; onResend: () => void; onBack: () => void }) {
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const reset = useAuthMutation(authApi.reset)
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        reset.mutate({ email, code, password })
      }}
    >
      <TextInput
        label="Code"
        inputMode="numeric"
        autoComplete="one-time-code"
        pattern="[0-9]{6}"
        maxLength={6}
        required
        autoFocus
        value={code}
        onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
        className="numerals text-[1.25rem] tracking-[0.3em]"
        hint={`Sent to ${email}.`}
      />
      <TextInput
        label="New password"
        type="password"
        autoComplete="new-password"
        required
        minLength={8}
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        hint="At least 8 characters. Every other sign-in ends."
      />
      <FormError error={reset.error} />
      <Actions>
        <Button type="submit" variant="primary" className="h-10 px-5" disabled={reset.isPending}>
          {reset.isPending ? 'Saving…' : 'Set new password'}
        </Button>
        <span className="flex gap-4">
          <LinkButton onClick={onResend}>Send a new code</LinkButton>
          <BackLink onClick={onBack} />
        </span>
      </Actions>
    </form>
  )
}

function BackLink({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex items-center gap-1 rounded-sm text-body-sm text-ink-subtle hover:text-ink"
    >
      <ArrowLeft size={14} aria-hidden /> Back to sign in
    </button>
  )
}
