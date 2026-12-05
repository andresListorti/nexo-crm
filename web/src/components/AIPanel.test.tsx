import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, expect, test, vi } from 'vitest'
import type { Suggestion } from '../api/types'
import i18n from '../i18n'
import AIPanel from './AIPanel'

vi.mock('../auth/AuthProvider', () => ({ useAuth: () => ({ status: 'signedIn', getToken: async () => 'fixture', signOut: vi.fn() }) }))

const summary: Suggestion = {
  id: 'suggestion-1', contact_id: 'contact-1', kind: 'summary', channel: null,
  language: 'en', output: { summary: '<script>plain text</script>', key_points: ['Requested information'] },
  provider: 'fake', model: 'fixture-model', prompt_version: 'v1', status: 'proposed',
  created_at: '2026-12-05T12:00:00Z', decided_at: null,
}
const followup: Suggestion = { ...summary, kind: 'followup', channel: 'email', output: { subject: 'Next steps', body: 'Original draft', language: 'en' } }
let suggestions: Suggestion[]
let permissions: string[]
let failure: number | undefined
let decisionFailure: number | undefined
let listFailure: boolean
let finishGeneration: (() => void) | undefined
const fetchMock = vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
  const url = new URL(String(input))
  const path = url.pathname
  if (path.endsWith('/me')) return Response.json({ permissions })
  if (init?.method === 'POST') {
    if (path.endsWith('/accept') || path.endsWith('/reject')) {
      if (decisionFailure) return Response.json({ detail: 'No granted consent for channel email' }, { status: decisionFailure })
      suggestions = []
      return Response.json({ ...summary, status: path.endsWith('/accept') ? 'accepted' : 'rejected' })
    }
    if (finishGeneration) await new Promise<void>((resolve) => { finishGeneration = resolve })
    if (failure) return Response.json({ detail: 'No granted consent for channel email' }, { status: failure })
    suggestions = [path.endsWith('/score') ? { ...summary, kind: 'score', output: { score: 82, reasons: ['Active interest'] } } : summary]
    return Response.json(suggestions[0], { status: 201 })
  }
  expect(url.searchParams.get('status')).toBe('proposed')
  if (listFailure) return Response.json({}, { status: 503 })
  return Response.json(suggestions)
})

beforeEach(async () => {
  suggestions = []
  permissions = ['ai:use', 'contacts:write']
  failure = undefined
  decisionFailure = undefined
  listFailure = false
  finishGeneration = undefined
  fetchMock.mockClear()
  vi.stubGlobal('fetch', fetchMock)
  await i18n.changeLanguage('en')
})

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  client.setQueryData(['timeline', 'contact-1'], [])
  render(<QueryClientProvider client={client}><AIPanel contactId="contact-1" /></QueryClientProvider>)
  return client
}

test('generates a summary, renders escaped output and provider metadata', async () => {
  mount()
  await userEvent.click(await screen.findByRole('button', { name: 'Summarize' }))
  expect(await screen.findByText('<script>plain text</script>')).toBeInTheDocument()
  expect(screen.getByText('Requested information')).toBeInTheDocument()
  expect(screen.getByText(/fake.*fixture-model/)).toBeInTheDocument()
  expect(screen.getByText('AI suggestion — review before saving')).toBeInTheDocument()
  expect(document.querySelector('script')).toBeNull()
})

test('follow-up consent 409 shows API detail and allows retry', async () => {
  failure = 409
  mount()
  await userEvent.click(await screen.findByRole('button', { name: 'Draft follow-up' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('No granted consent for Email. Record consent before drafting a follow-up.')
  for (const name of ['Summarize', 'Score lead', 'Draft follow-up']) expect(screen.getByRole('button', { name })).toBeEnabled()
  failure = undefined
  await userEvent.click(screen.getByRole('button', { name: 'Summarize' }))
  expect(await screen.findByText('Requested information')).toBeInTheDocument()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('accept sends edited text and invalidates the contact timeline', async () => {
  suggestions = [followup]
  const client = mount()
  const draft = await screen.findByRole('textbox', { name: 'Follow-up body' })
  await userEvent.clear(draft)
  await userEvent.type(draft, 'Reviewed draft')
  await userEvent.click(screen.getByRole('button', { name: 'Accept' }))
  await waitFor(() => expect(client.getQueryState(['timeline', 'contact-1'])?.isInvalidated).toBe(true))
  const call = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/suggestion-1/accept'))
  expect(JSON.parse(String(call?.[1]?.body))).toEqual({ edited_text: 'Reviewed draft' })
  await waitFor(() => expect(screen.queryByRole('textbox')).not.toBeInTheDocument())
})

test('accept unchanged draft omits edited_text', async () => {
  suggestions = [followup]
  mount()
  await userEvent.click(await screen.findByRole('button', { name: 'Accept' }))
  await waitFor(() => expect(screen.queryByRole('textbox')).not.toBeInTheDocument())
  const call = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/accept'))
  expect(JSON.parse(String(call?.[1]?.body))).toEqual({})
})

test('reject removes suggestion and invalidates timeline', async () => {
  suggestions = [summary]
  const client = mount()
  await userEvent.click(await screen.findByRole('button', { name: 'Reject' }))
  await waitFor(() => expect(screen.queryByText('Requested information')).not.toBeInTheDocument())
  expect(client.getQueryState(['timeline', 'contact-1'])?.isInvalidated).toBe(true)
  expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith('/suggestion-1/reject'))).toBe(true)
})

test.each(['Accept', 'Reject'])('failed %s retains draft and allows retry without invalidating timeline', async (action) => {
  suggestions = [followup]
  decisionFailure = 409
  const client = mount()
  const draft = await screen.findByRole('textbox', { name: 'Follow-up body' })
  await userEvent.clear(draft)
  await userEvent.type(draft, 'Keep my edits')
  await userEvent.click(screen.getByRole('button', { name: action }))
  expect(await screen.findByRole('alert')).toHaveTextContent('No granted consent for channel email')
  expect(draft).toHaveValue('Keep my edits')
  expect(screen.getByRole('button', { name: action })).toBeEnabled()
  expect(client.getQueryState(['timeline', 'contact-1'])?.isInvalidated).toBe(false)
  decisionFailure = undefined
  await userEvent.click(screen.getByRole('button', { name: action }))
  await waitFor(() => expect(screen.queryByRole('textbox')).not.toBeInTheDocument())
})

test('failed suggestion load shows a safe error and explicit retry', async () => {
  listFailure = true
  suggestions = [summary]
  mount()
  expect(await screen.findByRole('alert')).toHaveTextContent('Something went wrong. Please try again.')
  listFailure = false
  await userEvent.click(screen.getByRole('button', { name: 'Retry loading suggestions' }))
  expect(await screen.findByText('Requested information')).toBeInTheDocument()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('viewer sees no panel and does not request suggestions', async () => {
  permissions = []
  const client = mount()
  await waitFor(() => expect(client.getQueryCache().find({ queryKey: ['me'] })?.state.status).toBe('success'))
  expect(screen.queryByRole('region')).not.toBeInTheDocument()
  expect(fetchMock.mock.calls).toHaveLength(1)
})

test('AI user without contacts write can generate but cannot decide', async () => {
  permissions = ['ai:use']
  suggestions = [followup]
  mount()
  expect(await screen.findByRole('button', { name: 'Summarize' })).toBeEnabled()
  expect(await screen.findByText('Next steps')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Accept' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Reject' })).not.toBeInTheDocument()
})

test.each([429, 502])('AI error %i has a translated message', async (status) => {
  failure = status
  mount()
  await userEvent.click(await screen.findByRole('button', { name: 'Summarize' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(status === 429 ? 'Too many AI requests. Try again later.' : 'AI provider unavailable. Try again later.')
})

test('call follow-up uses the backend channel value and disables generation while pending', async () => {
  finishGeneration = () => {}
  mount()
  await userEvent.selectOptions(await screen.findByRole('combobox', { name: 'Follow-up channel' }), 'call')
  await userEvent.click(screen.getByRole('button', { name: 'Draft follow-up' }))
  for (const name of ['Summarize', 'Score lead', 'Draft follow-up']) expect(screen.getByRole('button', { name })).toBeDisabled()
  const call = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/followup'))
  expect(JSON.parse(String(call?.[1]?.body))).toEqual({ channel: 'call' })
  finishGeneration?.()
  await waitFor(() => expect(screen.getByRole('button', { name: 'Draft follow-up' })).toBeEnabled())
})

test('score renders score and reasons and switches language without reload', async () => {
  mount()
  await userEvent.click(await screen.findByRole('button', { name: 'Score lead' }))
  expect(await screen.findByText('82/100')).toBeInTheDocument()
  expect(screen.getByText('Active interest')).toBeInTheDocument()
  await i18n.changeLanguage('es')
  expect(await screen.findByRole('button', { name: 'Resumir' })).toBeInTheDocument()
})


test('only user-generated suggestions opt into the reveal animation and keep CSP-safe markup', async () => {
  suggestions = [summary]
  mount()
  expect(await screen.findByRole('article', { name: 'Summary' })).toHaveAttribute('data-reveal', 'false')
  await userEvent.click(screen.getByRole('button', { name: 'Score lead' }))
  expect(await screen.findByText('82/100')).toBeInTheDocument()
  expect(screen.getByText('82/100').closest('article')).toHaveAttribute('data-reveal', 'true')
  expect(document.querySelector('.ai-panel [style]')).toBeNull()
})
