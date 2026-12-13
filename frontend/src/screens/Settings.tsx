import { useQuery } from '@tanstack/react-query'
import { Check } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Button, FormError, Select, TextArea, TextInput } from '../components/Form'
import { ScreenHeader } from '../components/Layout'
import { ErrorState, SkeletonRows } from '../components/States'
import { api, type LearnerProfile, type ProfileFields } from '../lib/api'
import { MODES } from '../lib/planModes'
import { LEVELS, timeZones } from '../lib/settings'
import { useWrite } from '../lib/useWrite'
import { useSession } from '../lib/session'
import { AccountSection, AgentTokensSection } from '../components/AccountSettings'
import { CalendarSection } from '../components/CalendarSettings'
import { HowILearnSection } from '../components/HowILearn'

export function SettingsScreen() {
  const profile = useQuery({ queryKey: ['profile'], queryFn: api.profile })
  const session = useSession()
  const [saved, setSaved] = useState(false)
  const [howSaved, setHowSaved] = useState(false)
  return (
    <>
      <ScreenHeader title="Settings" />
      <div className="max-w-[720px] pt-8">
        <p className="text-body-sm text-ink-subtle">
          Your agent reads these before it plans a day or builds a roadmap, and so does Plan with AI. Your agent can
          change them too; every change shows on Changes and can be undone.
        </p>
        {profile.isPending ? (
          <SkeletonRows rows={5} />
        ) : profile.isError ? (
          <ErrorState error={profile.error} onRetry={() => void profile.refetch()} />
        ) : (
          // Remount when the saved profile changes (an agent edit or an undo) so the form shows it.
          <ProfileForm key={profile.data.updated_at ?? ''} profile={profile.data} saved={saved} setSaved={setSaved} />
        )}
        <div className="mt-12 space-y-12 pb-10">
          {profile.data && (
            <div className="border-t border-hairline pt-8">
              {/* Remount when the saved page changes (an agent's note or an undo) so the editor shows it. */}
              <HowILearnSection
                key={profile.data.how_i_learn}
                profile={profile.data}
                saved={howSaved}
                setSaved={setHowSaved}
              />
            </div>
          )}
          <CalendarSection />
          {session.data?.user && (
            <>
              <AccountSection user={session.data.user} />
              <AgentTokensSection />
            </>
          )}
        </div>
      </div>
    </>
  )
}

function ProfileForm({
  profile,
  saved,
  setSaved,
}: {
  profile: LearnerProfile
  saved: boolean
  setSaved: (saved: boolean) => void
}) {
  const [name, setName] = useState(profile.name ?? '')
  const [hours, setHours] = useState(String(profile.default_hours))
  const [studyWindow, setWindow] = useState(profile.preferred_window ?? '')
  const [modes, setModes] = useState<string[]>(profile.preferred_modes)
  const [level, setLevel] = useState(profile.level || 'intermediate')
  const [timezone, setTimezone] = useState(profile.timezone)
  const [notes, setNotes] = useState(profile.notes ?? '')
  const save = useWrite((body: ProfileFields) => api.updateProfile(body), () => setSaved(true))

  const deviceZone = Intl.DateTimeFormat().resolvedOptions().timeZone
  const levels = LEVELS.some((l) => l.value === level) ? LEVELS : [...LEVELS, { value: level, label: level }]
  const toggle = (mode: string) => {
    setSaved(false)
    setModes((m) => (m.includes(mode) ? m.filter((x) => x !== mode) : [...m, mode]))
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const next: ProfileFields = {
      name: name.trim(),
      default_hours: Number(hours),
      preferred_window: studyWindow.trim(),
      preferred_modes: modes,
      level,
      timezone: timezone.trim(),
      notes,
    }
    // Send only what changed, so Changes names it.
    const changed = Object.fromEntries(
      Object.entries(next).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(profile[k as keyof LearnerProfile] ?? '')),
    ) as ProfileFields
    if (Object.keys(changed).length === 0) setSaved(true)
    else save.mutate(changed)
  }

  return (
    <form onSubmit={submit} onChange={() => setSaved(false)} className="mt-6 space-y-5">
      <TextInput label="Name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />
      <div className="grid gap-5 sm:grid-cols-2">
        <TextInput
          label="Hours a day"
          type="number"
          min={0.25}
          max={16}
          step={0.25}
          required
          value={hours}
          onChange={(e) => setHours(e.target.value)}
          hint="The default length of a day's plan."
        />
        <TextInput
          label="Usual time"
          value={studyWindow}
          onChange={(e) => setWindow(e.target.value)}
          placeholder="e.g. 19:00–21:00"
          hint="When you usually study. Plans start here."
        />
      </div>
      <fieldset>
        <legend className="text-body-sm font-medium text-ink">Ways you like to study</legend>
        <p className="mt-0.5 text-caption text-ink-subtle">Plans lean on these. Pick any.</p>
        <div className="mt-2 flex flex-wrap gap-2">
          {MODES.map((m) => {
            const on = modes.includes(m.value)
            return (
              <button
                key={m.value}
                type="button"
                aria-pressed={on}
                onClick={() => toggle(m.value)}
                className={`inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-body-sm transition-colors duration-150 ${
                  on
                    ? 'border-primary bg-primary/10 font-medium text-ink'
                    : 'border-hairline-strong text-ink-muted hover:border-ink-subtle hover:text-ink'
                }`}
              >
                {on && <Check size={14} aria-hidden />}
                {m.label}
              </button>
            )
          })}
        </div>
      </fieldset>
      <div className="grid gap-5 sm:grid-cols-2">
        <Select label="Level" value={level} options={levels} onChange={setLevel} />
        <div>
          <TextInput
            label="Time zone"
            list="time-zones"
            required
            value={timezone}
            onChange={(e) => setTimezone(e.target.value)}
            hint={
              timezone === deviceZone ? (
                'Decides when your day starts.'
              ) : (
                <>
                  Decides when your day starts.{' '}
                  <button type="button" className="text-primary underline-offset-2 hover:underline" onClick={() => setTimezone(deviceZone)}>
                    Use {deviceZone}
                  </button>
                </>
              )
            }
          />
          <datalist id="time-zones">
            {timeZones().map((z) => (
              <option key={z} value={z} />
            ))}
          </datalist>
        </div>
      </div>
      <TextArea
        label="Notes for your agent"
        rows={4}
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        hint="Anything that helps it plan: your background, what you are aiming for, what to avoid."
      />
      <FormError error={save.error} />
      <div className="flex items-center gap-3">
        <Button type="submit" variant="primary" disabled={save.isPending}>
          {save.isPending ? 'Saving…' : 'Save settings'}
        </Button>
        {saved && (
          <span role="status" className="text-body-sm text-ink-subtle">
            Saved. You can undo it on Changes.
          </span>
        )}
      </div>
    </form>
  )
}
