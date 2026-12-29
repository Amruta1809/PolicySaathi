import { useMemo, useState, type FormEvent } from 'react'
import ReactMarkdown from 'react-markdown'
import {
  ArrowDownRight,
  ArrowRight,
  BadgeCheck,
  Check,
  ChevronDown,
  CircleHelp,
  Clock3,
  HeartPulse,
  MapPin,
  MessageCircle,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  X,
} from 'lucide-react'
import './App.css'

type Profile = {
  age: number
  city: string
  cover: number
  family: 'Individual' | 'Family floater'
  illness: string
}

type Plan = {
  insurer: string
  plan_name: string
  score: number
  breakdown: ScoreBreakdown
  sum_insured_inr: number | null
  room_rent_limit: string | null
  waiting_periods: string | null
  co_pay: string | null
  restoration_benefit: string | null
  maternity_cover: string | null
  pre_and_post_hospitalisation: string | null
  filled_claim_settlement_ratio: number | null
  filled_csr_year: string | null
  claim_settled_ratio_2025_26: number | null
  claim_settled_ratio_2024_25: number | null
  official_product_url: string | null
  official_policy_or_prospectus_url: string | null
}

type ScoreBreakdown = {
  Waiting: number
  Room: number
  Restore: number
  'Pre/Post': number
  Extras: number
}

type ComparisonResponse = {
  message: string
  ai_summary: string
  plans: Plan[]
  comparison: Array<Record<string, string | number | null>>
}

type ChatMessage = {
  role: 'user' | 'assistant'
  content: string
}

const COVER_OPTIONS = [
  { value: 500000, label: '₹5 lakh' },
  { value: 750000, label: '₹7.5 lakh' },
  { value: 800000, label: '₹8 lakh' },
  { value: 1000000, label: '₹10 lakh' },
]

const SCORE_COMPONENTS: Array<{
  key: keyof ScoreBreakdown
  label: string
  maximum: number
}> = [
  { key: 'Waiting', label: 'Waiting', maximum: 30 },
  { key: 'Room', label: 'Room', maximum: 25 },
  { key: 'Restore', label: 'Restore', maximum: 20 },
  { key: 'Pre/Post', label: 'Pre/post', maximum: 15 },
  { key: 'Extras', label: 'Extras', maximum: 10 },
]

const INITIAL_PROFILE: Profile = {
  age: 30,
  city: 'Pune',
  cover: 500000,
  family: 'Individual',
  illness: '',
}

const API_UNAVAILABLE_MESSAGE =
  'The Python API is not running. Start it in a second terminal with: python -m uvicorn api:api --reload --host 127.0.0.1 --port 8000'

async function postJson<T>(path: string, body: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  } catch {
    throw new Error(API_UNAVAILABLE_MESSAGE)
  }

  const isJson = response.headers.get('content-type')?.includes('application/json') ?? false
  if (!isJson) throw new Error(API_UNAVAILABLE_MESSAGE)

  const result: unknown = await response.json()
  if (!response.ok) {
    const detail =
      typeof result === 'object' &&
      result !== null &&
      'detail' in result &&
      typeof result.detail === 'string'
        ? result.detail
        : 'The request could not be completed. Please try again.'
    throw new Error(detail)
  }
  return result as T
}

function formatMoney(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value)) return 'Not listed'
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(value)
}

function formatRatio(value: number | null | undefined) {
  return value == null || !Number.isFinite(value) ? 'Not available' : `${value.toFixed(1)}%`
}

function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0])
    .join('')
    .toUpperCase()
}

function App() {
  const [profile, setProfile] = useState<Profile>(INITIAL_PROFILE)
  const [result, setResult] = useState<ComparisonResponse | null>(null)
  const [compareLoading, setCompareLoading] = useState(false)
  const [compareError, setCompareError] = useState('')
  const [activeView, setActiveView] = useState<'plans' | 'details'>('plans')
  const [chat, setChat] = useState<ChatMessage[]>([])
  const [chatDraft, setChatDraft] = useState('')
  const [chatLoading, setChatLoading] = useState(false)
  const [chatError, setChatError] = useState('')
  const [chatOpen, setChatOpen] = useState(false)

  const profileSummary = useMemo(
    () => `${profile.age} years · ${profile.city || 'Your city'} · ${COVER_OPTIONS.find((item) => item.value === profile.cover)?.label}`,
    [profile.age, profile.city, profile.cover],
  )

  function updateProfile<Key extends keyof Profile>(key: Key, value: Profile[Key]) {
    setProfile((current) => ({ ...current, [key]: value }))
  }

  async function comparePlans(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setCompareLoading(true)
    setCompareError('')
    try {
      const nextResult = await postJson<ComparisonResponse>('/compare', profile)
      setResult(nextResult)
      setActiveView('plans')
    } catch (error) {
      setCompareError(error instanceof Error ? error.message : 'Could not compare plans.')
    } finally {
      setCompareLoading(false)
    }
  }

  async function sendChat(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const question = chatDraft.trim()
    if (!question || chatLoading) return

    const nextChat = [...chat, { role: 'user' as const, content: question }]
    setChat(nextChat)
    setChatDraft('')
    setChatError('')
    setChatLoading(true)
    try {
      const response = await postJson<{ answer: string }>('/chat', {
        question,
        profile,
        history: nextChat.slice(-7, -1),
      })
      setChat([...nextChat, { role: 'assistant', content: response.answer }])
    } catch (error) {
      setChatError(error instanceof Error ? error.message : 'Could not get an answer.')
    } finally {
      setChatLoading(false)
    }
  }

  function clearChat() {
    setChat([])
    setChatError('')
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="#top" aria-label="PolicySaathi home">
          <span className="brand-mark"><ShieldCheck size={22} strokeWidth={2.2} /></span>
          <span className="brand-name">Policy<span>Saathi</span></span>
        </a>
        <div className="top-note"><span className="status-dot" /> Independent & educational</div>
      </header>

      <main id="top">
        <section className="hero">
          <div className="hero-copy">
            <div className="eyebrow"><span className="eyebrow-dot" /> HEALTH COVER, MADE CLEARER</div>
            <h1>More clarity for<br /><em>your next decision.</em></h1>
            <p className="hero-description">
              Compare plan details side by side, understand the trade-offs, and know what to verify before you decide.
            </p>
            <div className="hero-promises">
              <span><Check size={15} /> Transparent scoring</span>
              <span><Check size={15} /> Verified data only</span>
              <span><Check size={15} /> No purchase pressure</span>
            </div>
            <a className="hero-link" href="#compare">Build my comparison <ArrowDownRight size={17} /></a>
          </div>
          <div className="hero-art" aria-hidden="true">
            <div className="art-orbit orbit-one" />
            <div className="art-orbit orbit-two" />
            <div className="art-shield"><ShieldCheck size={78} strokeWidth={1.25} /></div>
            <div className="art-card art-card-top">
              <span className="art-check"><Check size={14} /></span>
              <span><strong>Clear plan details</strong><small>Side-by-side, no guesswork</small></span>
            </div>
            <div className="art-card art-card-bottom">
              <div className="mini-bars"><i /><i /><i /><i /><i /></div>
              <span><strong>Made for your profile</strong><small>Simple, transparent scoring</small></span>
              <ArrowRight size={16} />
            </div>
            <div className="art-spark spark-a"><Sparkles size={18} /></div>
            <div className="art-spark spark-b"><HeartPulse size={18} /></div>
          </div>
        </section>

        <section className="trust-strip" aria-label="What to expect">
          <div><span className="trust-icon"><ShieldCheck size={19} /></span><span><strong>Education first</strong><small>Not a buying recommendation</small></span></div>
          <div><span className="trust-icon"><BadgeCheck size={19} /></span><span><strong>Source-aware data</strong><small>Unverified details stay visible</small></span></div>
          <div><span className="trust-icon"><CircleHelp size={19} /></span><span><strong>Understand the details</strong><small>Plain-language plan explanations</small></span></div>
        </section>

        <section className="workspace" id="compare">
          <aside className="profile-panel">
            <div className="profile-heading-row">
              <div className="panel-heading">
                <div className="step-number">01</div>
                <div><p className="eyebrow">YOUR STARTING POINT</p><h2>Tell us what matters</h2></div>
              </div>
              <p className="panel-intro">We’ll use these details to find matching plans in the current dataset.</p>
            </div>

            <form className="profile-form" onSubmit={comparePlans}>
              <div className="form-field age-field">
                <label className="field-label" htmlFor="age">Your age <span>{profile.age} years</span></label>
                <input
                  id="age"
                  className="range-input"
                  type="range"
                  min={18}
                  max={100}
                  value={profile.age}
                  onChange={(event) => updateProfile('age', Number(event.target.value))}
                />
                <div className="range-limits"><span>18</span><span>100</span></div>
              </div>

              <div className="form-field">
                <label className="field-label" htmlFor="city">City</label>
                <div className="input-wrap">
                  <MapPin size={17} />
                  <input
                    id="city"
                    value={profile.city}
                    onChange={(event) => updateProfile('city', event.target.value)}
                    placeholder="e.g. Pune"
                    required
                  />
                </div>
              </div>

              <div className="form-field">
                <label className="field-label" htmlFor="cover">Sum insured</label>
                <div className="select-wrap">
                  <select
                    id="cover"
                    value={profile.cover}
                    onChange={(event) => updateProfile('cover', Number(event.target.value))}
                  >
                    {COVER_OPTIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                  </select>
                  <ChevronDown size={17} />
                </div>
              </div>

              <div className="form-field">
                <span className="field-label">Cover type</span>
                <div className="segmented" role="group" aria-label="Cover type">
                  {(['Individual', 'Family floater'] as const).map((family) => (
                    <button
                      className={profile.family === family ? 'segment active' : 'segment'}
                      key={family}
                      type="button"
                      onClick={() => updateProfile('family', family)}
                    >
                      {family}
                    </button>
                  ))}
                </div>
              </div>

              <div className="form-field">
                <label className="field-label" htmlFor="illness">Existing illness <span className="optional">Optional</span></label>
                <input
                  id="illness"
                  className="text-input"
                  value={profile.illness}
                  onChange={(event) => updateProfile('illness', event.target.value)}
                  placeholder="e.g. Diabetes"
                />
              </div>

              <div className="form-actions">
                <p className="privacy-note"><ShieldCheck size={14} /> Used for matching and chat context; AI may send context to OpenRouter.</p>
                <button className="primary-button compare-button" type="submit" disabled={compareLoading}>
                  {compareLoading ? <span className="spinner" /> : <HeartPulse size={17} />}
                  {compareLoading ? 'Finding matching plans…' : 'Compare matching plans'}
                  {!compareLoading && <ArrowRight size={17} />}
                </button>
              </div>
              {compareError && <div className="error-banner form-error" role="alert"><X size={16} />{compareError}</div>}
            </form>
          </aside>

          <section className="results-panel" aria-live="polite">
            <div className="results-heading">
              <div>
                <p className="eyebrow">02 · YOUR COMPARISON</p>
                <h2>{result ? 'Plans that match your profile' : 'Your plan shortlist starts here'}</h2>
                <p className="muted">{result ? profileSummary : 'Set your profile and compare verified plan records for your city.'}</p>
              </div>
              {result && <span className="result-count">{result.plans.length} {result.plans.length === 1 ? 'plan' : 'plans'} found</span>}
            </div>

            {!result && !compareLoading && (
              <div className="empty-state">
                <div className="empty-illustration"><Stethoscope size={32} /><span><Sparkles size={16} /></span></div>
                <h3>A clearer comparison, one step away</h3>
                <p>Choose your age, city, and cover above. We’ll show matches and explain the details to look at.</p>
                <div className="empty-points">
                  <span><Check size={15} /> Plan features</span>
                  <span><Check size={15} /> Waiting periods</span>
                  <span><Check size={15} /> Insurer-level ratios</span>
                </div>
              </div>
            )}

            {compareLoading && (
              <div className="loading-state" role="status">
                <span className="spinner large" />
                <strong>Checking plan records</strong>
                <span>Matching your profile with the available data…</span>
              </div>
            )}

            {result && result.plans.length === 0 && (
              <div className="empty-state no-match">
                <div className="empty-illustration"><MapPin size={30} /></div>
                <h3>No verified plans matched</h3>
                <p>{result.message}</p>
                <p className="muted">The current records cover Pune. You can change the city or cover filters and try again.</p>
              </div>
            )}

            {result && result.plans.length > 0 && (
              <>
                <div className="result-summary">
                  <div className="summary-mark"><Check size={18} /></div>
                  <div><strong>{result.plans.length} matching {result.plans.length === 1 ? 'plan' : 'plans'} found</strong><span>Ranked using transparent, rule-based scoring—not a suitability guarantee.</span></div>
                  <div className="summary-profile">{profile.age} yrs <i /> {profile.city} <i /> {COVER_OPTIONS.find((item) => item.value === profile.cover)?.label}</div>
                </div>
                <details className="comparison-guide">
                  <summary>How to read these results</summary>
                  <div>
                    <p><strong>Score:</strong> Points come from the listed waiting periods (up to 30), room rules (25), restoration (20), pre/post-hospitalisation (15), and extras (10). A higher score only means more points on these selected features; it does not measure claim approval, premiums, hospital networks, or overall suitability.</p>
                    <p><strong>Waiting period:</strong> A period during which some conditions or treatments may not be covered. The policy's exclusions and exact wording still apply.</p>
                    <p><strong>Room rule and co-pay:</strong> Room limits or a co-pay can affect your out-of-pocket share. Check what applies to the exact option and schedule you are quoted.</p>
                    <p><strong>Claim ratios:</strong> These are insurer-level historical figures, not plan-specific results or a promise about a future claim. The listed sources may use different definitions, so do not compare them as if they were the same metric.</p>
                    <p><strong>Restoration:</strong> This benefit may refill cover after a claim, but conditions differ—for example, when it can be used and whether it applies to the same illness. Verify the policy wording.</p>
                  </div>
                </details>
                {result.ai_summary && (
                  <div className="ai-summary">
                    <div className="ai-summary-icon"><Sparkles size={17} /></div>
                    <div><p className="eyebrow">AI TRADE-OFF SUMMARY</p><ReactMarkdown>{result.ai_summary}</ReactMarkdown></div>
                  </div>
                )}
                <div className="result-tabs">
                  <button className={activeView === 'plans' ? 'tab active' : 'tab'} onClick={() => setActiveView('plans')}>
                    Recommended plans <span>{result.plans.length}</span>
                  </button>
                  <button className={activeView === 'details' ? 'tab active' : 'tab'} onClick={() => setActiveView('details')}>
                    Side-by-side details
                  </button>
                </div>

                {activeView === 'plans' ? (
                  <div className="plan-list">
                    {result.plans.map((plan, index) => <PlanCard key={`${plan.insurer}-${plan.plan_name}`} plan={plan} rank={index + 1} />)}
                  </div>
                ) : (
                  <div className="comparison-table-wrap">
                    <table className="comparison-table">
                      <thead><tr><th>Plan detail</th>{result.plans.map((plan) => <th key={plan.plan_name}>{plan.plan_name}</th>)}</tr></thead>
                      <tbody>
                        {result.comparison.map((row, index) => (
                          <tr key={`${String(row['Compare this'])}-${index}`}>
                            <th>{String(row['Compare this'] ?? '')}</th>
                            {result.plans.map((plan) => (
                              <td key={`${plan.plan_name}-${index}`}>{String(row[plan.plan_name] ?? 'Not stated')}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                <p className="results-footnote"><CircleHelp size={15} /> Figures are educational context. Confirm current policy wording, eligibility, and quote details with the insurer.</p>
              </>
            )}
          </section>
        </section>

        <section className="assistant-widget" id="assistant" aria-label="PolicySaathi AI assistant">
          {chatOpen ? (
            <div className="chat-card" role="dialog" aria-label="PolicySaathi assistant">
              <div className="chat-header">
                <div className="chat-avatar"><ShieldCheck size={18} /></div>
                <div><strong>PolicySaathi assistant</strong><span><span className="status-dot" /> Educational support</span></div>
                <div className="chat-actions">
                  {chat.length > 0 && <button className="clear-chat" onClick={clearChat} type="button">Clear</button>}
                  <button className="close-chat" onClick={() => setChatOpen(false)} type="button" aria-label="Close assistant">
                    <X size={17} />
                  </button>
                </div>
              </div>
              <div className="chat-messages" aria-live="polite">
                {chat.length === 0 ? (
                  <div className="chat-welcome">
                    <span className="welcome-spark"><Sparkles size={16} /></span>
                    <p>Hi! I can help explain plan terms and the comparison. What would you like to understand?</p>
                    <div className="chat-suggestions">
                      {['What is a waiting period?', 'Explain room rent', 'What does restoration mean?'].map((prompt) => (
                        <button key={prompt} onClick={() => setChatDraft(prompt)} type="button">{prompt}</button>
                      ))}
                    </div>
                  </div>
                ) : chat.map((message, index) => (
                  <div className={`chat-message ${message.role}`} key={`${message.role}-${index}`}>
                    {message.role === 'assistant' && <span className="message-avatar"><ShieldCheck size={14} /></span>}
                    <div className="message-bubble"><ReactMarkdown>{message.content}</ReactMarkdown></div>
                  </div>
                ))}
                {chatLoading && <div className="chat-message assistant"><span className="message-avatar"><ShieldCheck size={14} /></span><div className="message-bubble typing"><i /><i /><i /></div></div>}
                {chatError && <div className="chat-error" role="alert">{chatError}</div>}
              </div>
              <form className="chat-composer" onSubmit={sendChat}>
                <input
                  aria-label="Ask an insurance question"
                  value={chatDraft}
                  onChange={(event) => setChatDraft(event.target.value)}
                  placeholder="Ask about a plan or insurance term…"
                />
                <button className="send-button" type="submit" aria-label="Send question" disabled={!chatDraft.trim() || chatLoading}>
                  <Send size={17} />
                </button>
              </form>
              <p className="chat-disclaimer">Answers use the available dataset. They are not policy wording or personal financial advice.</p>
            </div>
          ) : (
            <button className="chat-launcher" onClick={() => setChatOpen(true)} type="button" aria-label="Open PolicySaathi assistant">
              <MessageCircle size={25} />
            </button>
          )}
        </section>
      </main>

      <footer className="footer" id="about">
        <a className="brand footer-brand" href="#top"><span className="brand-mark"><ShieldCheck size={19} /></span><span className="brand-name">Policy<span>Saathi</span></span></a>
        <p>Thoughtful comparisons. Clearer questions. Your decision stays yours.</p>
        <span className="footer-label">Educational use only</span>
      </footer>
    </div>
  )
}

function PlanCard({ plan, rank }: { plan: Plan; rank: number }) {
  const isTop = rank === 1
  return (
    <article className={isTop ? 'plan-card top-plan' : 'plan-card'}>
      <div className="plan-card-head">
        <div className="insurer-mark">{initials(plan.insurer)}</div>
        <div className="plan-title"><span>{plan.insurer}</span><h3>{plan.plan_name}</h3></div>
        <div className={isTop ? 'rank-pill top' : 'rank-pill'}>{isTop ? <Sparkles size={13} /> : `#${rank}`} {isTop ? 'Top score' : 'Match'}</div>
      </div>
      <div className="score-row">
        <div className="score-value"><strong>{plan.score}</strong><span>/ 100</span></div>
        <div className="score-track"><span style={{ width: `${Math.min(Math.max(plan.score, 0), 100)}%` }} /></div>
        <span className="score-label">Rule-based score</span>
      </div>
      <div className="score-breakdown" aria-label="Score points by feature">
        {SCORE_COMPONENTS.map(({ key, label, maximum }) => (
          <span key={key}><strong>{label}</strong> {plan.breakdown[key]}/{maximum}</span>
        ))}
      </div>
      <div className="plan-metrics">
        <div><span>Sum insured</span><strong>{formatMoney(plan.sum_insured_inr)}</strong></div>
        <div><span>Claim-settled ratio · FY25–26</span><strong>{formatRatio(plan.claim_settled_ratio_2025_26)}</strong></div>
      </div>
      <div className="plan-highlights">
        <div><span><HeartPulse size={15} /> Room rule</span><p>{plan.room_rent_limit || 'Not stated'}</p></div>
        <div><span><Clock3 size={15} /> Waiting period</span><p>{plan.waiting_periods || 'Not stated'}</p></div>
        <div><span><RefreshCw size={15} /> Restoration</span><p>{plan.restoration_benefit || 'Not stated'}</p></div>
      </div>
      <details className="plan-details">
        <summary>More plan details <ChevronDown size={15} /></summary>
        <div className="details-grid">
          <div><span>Co-pay</span><p>{plan.co_pay || 'Not stated'}</p></div>
          <div><span>Pre/post hospitalisation</span><p>{plan.pre_and_post_hospitalisation || 'Not stated'}</p></div>
          <div><span>Maternity cover</span><p>{plan.maternity_cover || 'Not stated'}</p></div>
          <div><span>Existing dataset CSR</span><p>{formatRatio(plan.filled_claim_settlement_ratio)} {plan.filled_csr_year ? `· ${plan.filled_csr_year}` : ''}</p></div>
          <div><span>Policybazaar ratio · FY24–25</span><p>{formatRatio(plan.claim_settled_ratio_2024_25)}</p></div>
        </div>
        <div className="plan-links">
          {plan.official_product_url && <a href={plan.official_product_url} target="_blank" rel="noreferrer">Official product page <ArrowRight size={13} /></a>}
          {plan.official_policy_or_prospectus_url && <a href={plan.official_policy_or_prospectus_url} target="_blank" rel="noreferrer">Policy / prospectus <ArrowRight size={13} /></a>}
        </div>
        <p className="ratio-note">Claim ratios are insurer-level context, not plan-specific outcomes or claim guarantees. Verify the metric and current policy documents.</p>
      </details>
    </article>
  )
}

export default App
