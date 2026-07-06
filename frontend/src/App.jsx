import { useState, useRef, useCallback, useEffect, useMemo } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { INDIA_LOCATIONS, INDIA_STATES } from './data/indiaLocations'

// Where the FastAPI backend lives. In dev it's http://localhost:8080; in
// production set VITE_API_BASE_URL at build time (e.g. your Cloud Run URL), or
// leave it empty to call the same origin the frontend is served from.
const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8080'

const ACCEPTED_TYPES = ['image/jpeg', 'image/jpg', 'image/png']

// Tappable starter prompts — great for a live demo and for low-literacy users
// who'd rather pick than type.
const EXAMPLES = [
  {
    emoji: '🍅',
    label: 'Tomato — powdery spots',
    location: 'Nagpur, Maharashtra, India',
    question:
      'My tomato plants have white powdery spots on the leaves. I was planning to spray fungicide today. Is that a good idea?',
  },
  {
    emoji: '🌽',
    label: 'Maize — curling & dry',
    location: 'Belagavi, Karnataka, India',
    question:
      'My maize leaves are curling and the soil looks dry. Should I water heavily today?',
  },
  {
    emoji: '📷',
    label: 'Diagnose from a photo',
    location: 'Pune, Maharashtra, India',
    question: 'What is wrong with this leaf and what should I do about it?',
  },
]

// Typical time for a full answer (agent + weather lookup) with the fast
// models. Drives the countdown shown while loading.
const ETA_SECONDS = 15

// Shared styling for all location inputs/selects so the picker looks uniform.
const INPUT_CLS =
  'w-full rounded-2xl border border-wheat bg-cream/60 px-4 py-3.5 text-base text-bark outline-none transition placeholder:text-clay/70 focus:border-leaf focus:bg-white focus:ring-4 focus:ring-leaf/15 disabled:cursor-not-allowed disabled:opacity-50'

export default function App() {
  const [question, setQuestion] = useState('')
  const [imageFile, setImageFile] = useState(null)

  // --- Location picker state -------------------------------------------------
  // Three ways to give a location: Indian PIN code (recommended), pick a
  // state → district → optional village, or type it free-form.
  const [locMode, setLocMode] = useState('pin') // 'pin' | 'pick' | 'type'
  const [pincode, setPincode] = useState('')
  const [pinLoading, setPinLoading] = useState(false)
  const [pinError, setPinError] = useState('')
  const [pinPlaces, setPinPlaces] = useState([])
  const [pinChoice, setPinChoice] = useState(0)
  const [stateSel, setStateSel] = useState('')
  const [districtSel, setDistrictSel] = useState('')
  const [village, setVillage] = useState('')
  const [location, setLocation] = useState('') // free-text mode only
  const [imagePreview, setImagePreview] = useState(null)
  const [dragging, setDragging] = useState(false)

  const [loading, setLoading] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  const [advice, setAdvice] = useState(null)
  const [responseTime, setResponseTime] = useState(null)
  const [askedQuestion, setAskedQuestion] = useState('')
  const [usedImage, setUsedImage] = useState(null)
  const [error, setError] = useState('')

  const fileInputRef = useRef(null)
  const resultRef = useRef(null)

  // The final location string sent to the backend, built from whichever
  // picker mode is active. "Village, District, State, India" gives the
  // weather geocoder the most to work with (it falls back part by part).
  const resolvedLocation = useMemo(() => {
    if (locMode === 'pin') {
      const p = pinPlaces[pinChoice]
      return p ? [p.name, p.district, p.state, 'India'].filter(Boolean).join(', ') : ''
    }
    if (locMode === 'pick') {
      if (!stateSel || !districtSel) return ''
      return [village.trim(), districtSel, stateSel, 'India'].filter(Boolean).join(', ')
    }
    return location.trim()
  }, [locMode, pinPlaces, pinChoice, stateSel, districtSel, village, location])

  // --- PIN code lookup --------------------------------------------------------
  const lookupPincode = useCallback(async (pin) => {
    setPinLoading(true)
    setPinError('')
    setPinPlaces([])
    setPinChoice(0)
    try {
      const res = await fetch(`${API_BASE}/api/pincode/${pin}`)
      const data = await res.json().catch(() => ({}))
      if (data.success && data.places?.length) {
        setPinPlaces(data.places)
      } else {
        setPinError(data.error || 'No places found for that PIN code. Please check it.')
      }
    } catch {
      setPinError('Could not look up that PIN code. Is the backend running?')
    } finally {
      setPinLoading(false)
    }
  }, [])

  // Look up automatically the moment a valid 6-digit PIN is entered.
  useEffect(() => {
    if (locMode === 'pin' && /^[1-9][0-9]{5}$/.test(pincode)) {
      lookupPincode(pincode)
    }
  }, [pincode, locMode, lookupPincode])

  // Tick a seconds counter while waiting for advice, for the countdown UI.
  useEffect(() => {
    if (!loading) return undefined
    setElapsed(0)
    const timer = setInterval(() => setElapsed((s) => s + 1), 1000)
    return () => clearInterval(timer)
  }, [loading])

  // --- Image handling -------------------------------------------------------
  const handleFile = useCallback((file) => {
    if (!file) return
    if (!ACCEPTED_TYPES.includes(file.type)) {
      setError('Please upload a JPG or PNG image.')
      return
    }
    setError('')
    setImageFile(file)
    const reader = new FileReader()
    reader.onload = (e) => setImagePreview(e.target.result)
    reader.readAsDataURL(file)
  }, [])

  const onDrop = (e) => {
    e.preventDefault()
    setDragging(false)
    handleFile(e.dataTransfer.files?.[0])
  }

  const clearImage = () => {
    setImageFile(null)
    setImagePreview(null)
    if (fileInputRef.current) fileInputRef.current.value = ''
  }

  const applyExample = (ex) => {
    setQuestion(ex.question)
    setLocMode('type')
    setLocation(ex.location)
    setError('')
    // Photo example still needs the user to attach a real image.
  }

  // --- Submit ---------------------------------------------------------------
  const canSubmit = (question.trim() || imageFile) && resolvedLocation && !loading

  const handleSubmit = async (e) => {
    e?.preventDefault()

    // Mirror the validation the Streamlit app does.
    if (!question.trim() && !imageFile) {
      setError('Please describe the problem or upload a photo (or both).')
      return
    }
    if (!resolvedLocation) {
      setError('Please select or enter your location so I can check the weather.')
      return
    }

    setError('')
    setLoading(true)
    setAdvice(null)
    setResponseTime(null)
    setAskedQuestion(question.trim() || '(photo only)')
    setUsedImage(imagePreview)

    // gently scroll the result area into view on mobile
    setTimeout(() => resultRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50)

    try {
      const form = new FormData()
      form.append('location', resolvedLocation)
      form.append('question', question.trim())
      if (imageFile) form.append('image', imageFile)

      const res = await fetch(`${API_BASE}/api/advise`, {
        method: 'POST',
        body: form,
      })

      const data = await res.json().catch(() => ({}))

      // The backend returns { advice: "...", response_time_seconds: <float> } on both success AND its own
      // handled errors (agent.py hands back friendly "⚠️ ..." strings). So we
      // just display whatever "advice" text we got.
      if (data && typeof data.advice === 'string') {
        setAdvice(data.advice)
        setResponseTime(data.response_time_seconds)
      } else {
        setError('The server responded in an unexpected way. Please try again.')
      }
    } catch (err) {
      setError(
        "Couldn't reach the advisor. Please check that the backend is running and try again.",
      )
    } finally {
      setLoading(false)
    }
  }

  // --- UI -------------------------------------------------------------------
  return (
    <div className="relative min-h-screen overflow-hidden">
      {/* Top brand bar */}
      <div className="relative z-10 border-b border-wheat/70 glass">
        <div className="mx-auto flex max-w-2xl items-center justify-between px-4 py-3">
          <div className="flex items-center gap-2">
            <span className="text-xl">🌱</span>
            <span className="font-display text-lg font-semibold tracking-tight text-leaf-deep">
              Kisaan Mitra
            </span>
          </div>
          <span className="rounded-full bg-sun/15 px-3 py-1 text-xs font-semibold text-soil ring-1 ring-sun/30">
            Agents for Good
          </span>
        </div>
      </div>

      <div className="relative z-10 mx-auto w-full max-w-2xl px-4 pb-16 pt-8 sm:pt-12">
        {/* Hero */}
        <header className="mb-8 text-center animate-rise">
          <div className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-sprout to-leaf text-3xl shadow-[0_10px_30px_-8px_rgba(77,124,15,0.55)]">
            🌱
          </div>
          <h1 className="font-display text-4xl font-bold leading-tight tracking-tight text-leaf-deep sm:text-5xl">
            Kisaan Mitra
          </h1>
          <p className="mx-auto mt-3 max-w-md text-base text-clay sm:text-lg">
            Your crop&rsquo;s problem. Today&rsquo;s weather. One clear answer.
          </p>
        </header>

        {/* Example chips */}
        <div className="mb-5 flex flex-wrap justify-center gap-2 animate-fade">
          {EXAMPLES.map((ex) => (
            <button
              key={ex.label}
              type="button"
              onClick={() => applyExample(ex)}
              className="group inline-flex items-center gap-2 rounded-full border border-wheat bg-white/70 px-4 py-2 text-sm font-medium text-bark shadow-sm transition hover:-translate-y-0.5 hover:border-sprout hover:bg-white hover:shadow-md active:translate-y-0"
            >
              <span className="text-base transition group-hover:scale-110">{ex.emoji}</span>
              {ex.label}
            </button>
          ))}
        </div>

        {/* Input card */}
        <form
          onSubmit={handleSubmit}
          className="rounded-[28px] border border-wheat bg-white/80 p-5 shadow-[var(--shadow-lift)] backdrop-blur-sm sm:p-7 animate-rise"
          style={{ animationDelay: '60ms' }}
        >
          {/* Question */}
          <Field
            id="question"
            label="Describe the problem"
            icon="💬"
          >
            <textarea
              id="question"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="e.g. My tomato leaves have yellow spots and are curling. What should I do?"
              rows={4}
              className="w-full resize-y rounded-2xl border border-wheat bg-cream/60 px-4 py-3 text-base text-bark outline-none transition placeholder:text-clay/70 focus:border-leaf focus:bg-white focus:ring-4 focus:ring-leaf/15"
            />
          </Field>

          {/* Location picker */}
          <div className="mt-5">
            <span className="mb-2 flex items-center gap-2 text-base font-semibold text-bark">
              <span aria-hidden>📍</span> Your location
              <span className="text-terracotta">*</span>
            </span>

            {/* Mode tabs */}
            <div className="mb-3 flex flex-wrap gap-2">
              {[
                { id: 'pin', label: '📮 PIN code' },
                { id: 'pick', label: '🗺️ Choose area' },
                { id: 'type', label: '✏️ Type it' },
              ].map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setLocMode(m.id)}
                  className={`rounded-full px-4 py-2 text-sm font-semibold transition ${
                    locMode === m.id
                      ? 'bg-leaf text-white shadow-sm'
                      : 'border border-wheat bg-white/70 text-clay hover:border-sprout hover:text-bark'
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            {/* PIN code mode */}
            {locMode === 'pin' && (
              <div>
                <input
                  type="text"
                  inputMode="numeric"
                  value={pincode}
                  onChange={(e) => {
                    setPincode(e.target.value.replace(/\D/g, '').slice(0, 6))
                    setPinPlaces([])
                    setPinError('')
                  }}
                  placeholder="6-digit PIN code, e.g. 440001"
                  className={INPUT_CLS}
                />
                {pinLoading && (
                  <p className="mt-2 text-sm text-clay">Looking up villages/towns for {pincode}…</p>
                )}
                {pinError && !pinLoading && (
                  <p className="mt-2 text-sm font-medium text-terracotta">⚠️ {pinError}</p>
                )}
                {pinPlaces.length > 0 && !pinLoading && (
                  <select
                    value={pinChoice}
                    onChange={(e) => setPinChoice(Number(e.target.value))}
                    className={`${INPUT_CLS} mt-2`}
                    aria-label="Choose your village or town"
                  >
                    {pinPlaces.map((p, i) => (
                      <option key={`${p.name}-${i}`} value={i}>
                        {p.name} — {p.district}, {p.state}
                      </option>
                    ))}
                  </select>
                )}
              </div>
            )}

            {/* State → district → village mode */}
            {locMode === 'pick' && (
              <div className="grid gap-3 sm:grid-cols-2">
                <select
                  value={stateSel}
                  onChange={(e) => {
                    setStateSel(e.target.value)
                    setDistrictSel('')
                  }}
                  className={INPUT_CLS}
                  aria-label="Select state or union territory"
                >
                  <option value="">Select state / UT…</option>
                  {INDIA_STATES.map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
                <select
                  value={districtSel}
                  onChange={(e) => setDistrictSel(e.target.value)}
                  disabled={!stateSel}
                  className={INPUT_CLS}
                  aria-label="Select district"
                >
                  <option value="">{stateSel ? 'Select district…' : 'Pick a state first'}</option>
                  {(INDIA_LOCATIONS[stateSel] || []).map((d) => (
                    <option key={d} value={d}>{d}</option>
                  ))}
                </select>
                <input
                  type="text"
                  value={village}
                  onChange={(e) => setVillage(e.target.value)}
                  placeholder="Village / town (optional)"
                  className={`${INPUT_CLS} sm:col-span-2`}
                />
              </div>
            )}

            {/* Free-text mode */}
            {locMode === 'type' && (
              <input
                id="location"
                type="text"
                value={location}
                onChange={(e) => setLocation(e.target.value)}
                placeholder="e.g. Shirpur, Dhule, Maharashtra"
                className={INPUT_CLS}
              />
            )}

            {/* Confirmation of what will be used */}
            {resolvedLocation && (
              <p className="mt-2 inline-flex items-center gap-1.5 rounded-full bg-leaf/10 px-3 py-1.5 text-sm font-medium text-leaf-dark ring-1 ring-leaf/20">
                📍 Using: {resolvedLocation}
              </p>
            )}
          </div>

          {/* Image upload / drag-drop */}
          <div className="mt-5">
            <span className="mb-2 flex items-center gap-2 text-base font-semibold text-bark">
              <span aria-hidden>📷</span> Photo of the plant / leaf
              <span className="font-normal text-clay">optional</span>
            </span>

            {!imagePreview ? (
              <div
                onClick={() => fileInputRef.current?.click()}
                onDragOver={(e) => {
                  e.preventDefault()
                  setDragging(true)
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={onDrop}
                role="button"
                tabIndex={0}
                onKeyDown={(e) =>
                  (e.key === 'Enter' || e.key === ' ') && fileInputRef.current?.click()
                }
                className={`flex cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed px-4 py-9 text-center transition ${
                  dragging
                    ? 'scale-[1.01] border-leaf bg-leaf/10'
                    : 'border-wheat bg-cream/50 hover:border-sprout hover:bg-sprout/5'
                }`}
              >
                <div className="text-3xl transition" aria-hidden>
                  🌿📷
                </div>
                <p className="text-base font-semibold text-bark">Tap to take or upload a photo</p>
                <p className="text-sm text-clay">or drag &amp; drop · JPG / PNG</p>
              </div>
            ) : (
              <div className="group relative overflow-hidden rounded-2xl border border-wheat shadow-sm">
                <img
                  src={imagePreview}
                  alt="Uploaded plant"
                  className="max-h-72 w-full object-cover"
                />
                <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/50 to-transparent px-4 py-3">
                  <span className="text-sm font-medium text-white">Photo attached ✓</span>
                </div>
                <button
                  type="button"
                  onClick={clearImage}
                  className="absolute right-3 top-3 rounded-full bg-black/55 px-3 py-1.5 text-sm font-medium text-white backdrop-blur transition hover:bg-black/75"
                >
                  ✕ Remove
                </button>
              </div>
            )}
            <input
              ref={fileInputRef}
              type="file"
              accept="image/jpeg,image/jpg,image/png"
              className="hidden"
              onChange={(e) => handleFile(e.target.files?.[0])}
            />
          </div>

          {/* Submit */}
          <button
            type="submit"
            disabled={!canSubmit}
            className="group mt-6 flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-leaf to-leaf-dark px-6 py-4 text-lg font-bold text-white shadow-[0_10px_30px_-10px_rgba(77,124,15,0.7)] transition hover:from-leaf-dark hover:to-leaf-deep hover:shadow-[0_14px_36px_-10px_rgba(77,124,15,0.8)] active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none"
          >
            {loading ? (
              <>
                <Spinner />
                Getting your advice… {elapsed}s
              </>
            ) : (
              <>
                <span className="transition group-hover:scale-110">🔍</span> Get Advice
              </>
            )}
          </button>

          {/* Inline validation / network error */}
          {error && (
            <p className="mt-4 flex items-center justify-center gap-2 rounded-2xl bg-terracotta/10 px-4 py-3 text-center text-base font-medium text-terracotta ring-1 ring-terracotta/20 animate-fade">
              <span aria-hidden>⚠️</span> {error}
            </p>
          )}
        </form>

        {/* Result area */}
        <div ref={resultRef} className="scroll-mt-4">
          {loading && <LoadingCard elapsed={elapsed} />}

          {advice && !loading && (
            <section className="mt-8 animate-rise" aria-live="polite">
              {/* Farmer's message bubble */}
              <div className="mb-4 flex justify-end gap-2">
                <div className="max-w-[82%]">
                  <div className="rounded-2xl rounded-br-md bg-gradient-to-br from-sun/20 to-sun/10 px-4 py-3 text-base text-bark ring-1 ring-sun/20">
                    {askedQuestion}
                  </div>
                  {usedImage && (
                    <img
                      src={usedImage}
                      alt="Your photo"
                      className="ml-auto mt-2 h-24 w-24 rounded-xl object-cover ring-1 ring-wheat"
                    />
                  )}
                </div>
                <div className="mt-1 flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-soil/15 text-lg">
                  👨‍🌾
                </div>
              </div>

              {/* Advisor card */}
              <div className="flex items-start gap-3">
                <div className="mt-1 flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-sprout to-leaf text-xl shadow-md">
                  🌱
                </div>
                <div className="max-w-full flex-1 overflow-hidden rounded-2xl rounded-tl-md border border-wheat bg-white shadow-[var(--shadow-soft)]">
                  {/* header ribbon */}
                  <div className="flex items-center gap-2 border-b border-wheat bg-gradient-to-r from-leaf/8 to-transparent px-5 py-3">
                    <span className="text-sm font-bold uppercase tracking-wide text-leaf-dark">
                      Your advice
                    </span>
                    <span className="inline-flex items-center gap-1 rounded-full bg-sky/10 px-2.5 py-1 text-xs font-semibold text-sky">
                      🌦️ weather-aware
                    </span>
                    {responseTime && (
                      <span className="ml-auto inline-flex items-center gap-1 rounded-full bg-leaf/10 px-2.5 py-1 text-xs font-semibold text-leaf-dark">
                        ⚡ {responseTime}s
                      </span>
                    )}
                  </div>
                  <div className="advice-prose px-5 py-4 text-base text-bark">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{advice}</ReactMarkdown>
                  </div>
                </div>
              </div>

              <button
                onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
                className="mx-auto mt-6 block rounded-full border border-wheat bg-white/70 px-5 py-2 text-sm font-medium text-clay transition hover:border-sprout hover:text-bark"
              >
                ↑ Ask another question
              </button>
            </section>
          )}
        </div>

        {/* Footer / disclaimer */}
        <footer className="mt-14 border-t border-wheat/70 pt-6 text-center text-sm text-clay">
          <p className="flex flex-wrap items-center justify-center gap-x-2">
            <span>⚡ Powered by Gemini + Open-Meteo</span>
            <span className="text-wheat">•</span>
            <span>Hackathon prototype</span>
          </p>
          <p className="mt-1.5">
            Advice is AI-generated — verify with a local expert before major action.
          </p>
        </footer>
      </div>
    </div>
  )
}

/* ---------- small presentational helpers ---------- */

function Field({ id, label, icon, required, className = '', children }) {
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-2 flex items-center gap-2 text-base font-semibold text-bark">
        <span aria-hidden>{icon}</span>
        {label}
        {required && <span className="text-terracotta">*</span>}
      </label>
      {children}
    </div>
  )
}

function LoadingCard({ elapsed }) {
  const remaining = Math.max(ETA_SECONDS - elapsed, 0)
  // Ease toward (but never reach) 100% so the bar keeps moving even when the
  // answer takes longer than the estimate.
  const pct = Math.min((elapsed / ETA_SECONDS) * 100, 96)

  return (
    <section className="mt-8 animate-fade">
      <div className="flex items-start gap-3">
        <div className="mt-1 flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-sprout to-leaf text-xl shadow-md">
          🌱
        </div>
        <div className="flex-1 rounded-2xl rounded-tl-md border border-wheat bg-white p-5 shadow-[var(--shadow-soft)]">
          <div className="mb-3 flex items-center justify-between gap-2 text-sm font-medium text-clay">
            <span className="flex items-center gap-2">
              <span className="flex gap-1">
                <Dot /> <Dot delay="150ms" /> <Dot delay="300ms" />
              </span>
              Reading your crop &amp; checking the forecast…
            </span>
            <span className="shrink-0 tabular-nums">
              {remaining > 0
                ? `~${remaining}s remaining`
                : 'almost there…'}
            </span>
          </div>

          {/* Progress toward the typical response time */}
          <div className="mb-4 h-1.5 w-full overflow-hidden rounded-full bg-cream">
            <div
              className="h-full rounded-full bg-gradient-to-r from-sprout to-leaf transition-all duration-1000 ease-linear"
              style={{ width: `${pct}%` }}
            />
          </div>

          <div className="space-y-2.5">
            <div className="skeleton h-4 w-1/3" />
            <div className="skeleton h-3 w-full" />
            <div className="skeleton h-3 w-[92%]" />
            <div className="skeleton h-3 w-[78%]" />
            <div className="skeleton mt-4 h-4 w-1/4" />
            <div className="skeleton h-3 w-[88%]" />
            <div className="skeleton h-3 w-[70%]" />
          </div>
        </div>
      </div>
    </section>
  )
}

function Dot({ delay = '0ms' }) {
  return (
    <span
      className="inline-block h-2 w-2 animate-bounce rounded-full bg-sprout"
      style={{ animationDelay: delay }}
    />
  )
}

// Small inline spinner for the button's loading state.
function Spinner() {
  return (
    <svg className="h-5 w-5 animate-spin text-white" viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path className="opacity-90" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
    </svg>
  )
}
