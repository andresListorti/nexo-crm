import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { ApiError, useApi } from '../api/client'
import { errorMessage, useCan } from '../api/hooks'
import type { Channel, Suggestion } from '../api/types'
import SuggestionCard from './ai/SuggestionCard'
import './ai/ai.css'

export default function AIPanel({ contactId }: { contactId: string }) {
  const canUseAI = useCan('ai:use')
  return canUseAI ? <AIContent key={contactId} contactId={contactId} /> : null
}

function AIContent({ contactId }: { contactId: string }) {
  const { t } = useTranslation()
  const api = useApi()
  const client = useQueryClient()
  const canWrite = useCan('contacts:write')
  const [channel, setChannel] = useState<Channel>('email')
  const [generatedIds, setGeneratedIds] = useState<Set<string>>(() => new Set())
  const [actionError, setActionError] = useState<unknown>(null)
  const queryKey = ['ai', contactId, 'proposed']
  const suggestions = useQuery({
    queryKey,
    queryFn: () => api<Suggestion[]>(`/api/v1/contacts/${contactId}/ai/suggestions`, { query: { status: 'proposed' } }),
    retry: false,
  })
  const generate = useMutation({
    mutationFn: (kind: Suggestion['kind']) => api<Suggestion>(`/api/v1/contacts/${contactId}/ai/${kind}`, {
      method: 'POST', ...(kind === 'followup' ? { body: { channel } } : {}),
    }),
    onMutate: () => setActionError(null),
    onError: setActionError,
    onSuccess: (suggestion) => {
      setGeneratedIds(ids => new Set(ids).add(suggestion.id))
      return client.invalidateQueries({ queryKey })
    },
  })
  const decide = useMutation({
    mutationFn: ({ id, accept, editedText }: { id: string; accept: boolean; editedText?: string }) =>
      api<Suggestion>(`/api/v1/ai/suggestions/${id}/${accept ? 'accept' : 'reject'}`, {
        method: 'POST', ...(accept ? { body: editedText === undefined ? {} : { edited_text: editedText } } : {}),
      }),
    onMutate: () => setActionError(null),
    onError: setActionError,
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: ['timeline', contactId] }),
      ])
    },
  })
  const error = actionError ?? suggestions.error
  const message = error instanceof ApiError && (error.status === 429 || error.status === 502)
    ? t(error.status === 429 ? 'ai.rateLimited' : 'ai.providerUnavailable')
    : error instanceof ApiError && error.status === 409 && error === generate.error
      ? t('ai.consentRequired', { channel: t(`ai.channels.${channel}`) })
      : errorMessage(error, t)

  return <section className="ai-panel" aria-label={t('ai.title')}>
    <h2>{t('ai.title')}</h2>
    <div className="ai-actions">
      <button type="button" disabled={generate.isPending} onClick={() => generate.mutate('summary')}>{t('ai.summarize')}</button>
      <button type="button" disabled={generate.isPending} onClick={() => generate.mutate('score')}>{t('ai.scoreLead')}</button>
      <label>{t('ai.channel')}
        <select value={channel} disabled={generate.isPending} onChange={(event) => setChannel(event.target.value as Channel)}>
          {(['email', 'sms', 'call'] as const).map((value) => <option key={value} value={value}>{t(`ai.channels.${value}`)}</option>)}
        </select>
      </label>
      <button type="button" disabled={generate.isPending} onClick={() => generate.mutate('followup')}>{t('ai.draftFollowup')}</button>
    </div>
    {error != null && <p role="alert">{message}</p>}
    {suggestions.isError && <button type="button" disabled={suggestions.isFetching} onClick={() => void suggestions.refetch()}>{t('ai.retry')}</button>}
    {suggestions.isPending && <p role="status">{t('ai.loading')}</p>}
    {suggestions.data?.length === 0 && <p>{t('ai.empty')}</p>}
    <div className="ai-suggestions">
      {suggestions.data?.map((suggestion) => <SuggestionCard key={suggestion.id}
        suggestion={suggestion} reveal={generatedIds.has(suggestion.id)} canWrite={canWrite} pending={decide.isPending}
        onAccept={(editedText) => decide.mutate({ id: suggestion.id, accept: true, editedText })}
        onReject={() => decide.mutate({ id: suggestion.id, accept: false })} />)}
    </div>
  </section>
}
