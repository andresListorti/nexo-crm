import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Suggestion } from '../../api/types'

function text(value: unknown): string { return typeof value === 'string' ? value : '' }
function points(value: unknown): string[] { return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [] }

export default function SuggestionCard({ suggestion, reveal = false, canWrite, pending, onAccept, onReject }: {
  suggestion: Suggestion
  reveal?: boolean
  canWrite: boolean
  pending: boolean
  onAccept: (editedText?: string) => void
  onReject: () => void
}) {
  const { t } = useTranslation()
  const { output, kind } = suggestion
  const originalBody = text(output.body)
  const [body, setBody] = useState(originalBody)
  const list = kind === 'summary' ? points(output.key_points) : points(output.reasons)

  return <article className="ai-suggestion" data-reveal={reveal} aria-label={t(`ai.kinds.${kind}`)} aria-busy={pending}>
    <h3>{t(`ai.kinds.${kind}`)}</h3>
    <p className="ai-review-note">{t('ai.reviewNote')}</p>
    {kind === 'summary' && <p className="ai-output">{text(output.summary)}</p>}
    {kind === 'score' && <p className="ai-score">{typeof output.score === 'number' ? output.score : ''}/100</p>}
    {kind !== 'followup' && <ul>{list.map((point, index) => <li key={index}>{point}</li>)}</ul>}
    {kind === 'followup' && <>
      {suggestion.channel && <p>{t(`ai.channels.${suggestion.channel}`)}</p>}
      {text(output.subject) && <p className="ai-output">{text(output.subject)}</p>}
      <label>{t('ai.followupBody')}
        <textarea value={body} onChange={(event) => setBody(event.target.value)} maxLength={4000} disabled={pending} readOnly={!canWrite} />
      </label>
    </>}
    <small>{t('ai.providerModel', { provider: suggestion.provider, model: suggestion.model }).replaceAll(' \u00b7 ', '\n')}</small>
    {canWrite && <div className="ai-actions">
      <button type="button" disabled={pending} onClick={() => onAccept(kind === 'followup' && body !== originalBody ? body : undefined)}>{t('ai.accept')}</button>
      <button type="button" disabled={pending} onClick={onReject}>{t('ai.reject')}</button>
    </div>}
  </article>
}
