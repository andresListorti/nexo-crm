import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useApi } from '../api/client'
import { errorMessage, useCan } from '../api/hooks'
import type { Channel, ConsentHistory } from '../api/types'

const channels: Channel[] = ['email', 'sms', 'call']
export default function ConsentCard({ contactId }: { contactId: string }) {
  const { t } = useTranslation()
  const api = useApi()
  const client = useQueryClient()
  const canWrite = useCan('contacts:write')
  const [channel, setChannel] = useState<Channel>('email')
  const [status, setStatus] = useState<'granted' | 'revoked'>('granted')
  const [source, setSource] = useState('')
  const consents = useQuery({ queryKey: ['consents', contactId], queryFn: () => api<ConsentHistory>(`/api/v1/contacts/${contactId}/consents`), retry: false })
  const save = useMutation({ mutationFn: () => api(`/api/v1/contacts/${contactId}/consents`, { method: 'POST', body: { channel, status, source: source.trim() } }), onSuccess: async () => { setSource(''); await client.invalidateQueries({ queryKey: ['consents', contactId] }) } })
  return <section className="contacts-card" aria-label={t('contacts.consent.title')}>
    <h2>{t('contacts.consent.title')}</h2>
    {consents.isPending && <p role="status">{t('common.loading')}</p>}
    {consents.error && <p role="alert">{errorMessage(consents.error, t)}</p>}
    {consents.data && <dl className="contacts-details consent-statuses">{channels.map(item => <div key={item}><dt>{t(`contacts.channels.${item}`)}</dt><dd className="consent-chip" data-status={consents.data.current[item] || 'none'}>{t(`contacts.consent.${consents.data.current[item] || 'none'}`)}</dd></div>)}</dl>}
    {canWrite && <form aria-label={t('contacts.consent.form')} onSubmit={event => { event.preventDefault(); if (source.trim() && !save.isPending) save.mutate() }}>
      <label>{t('contacts.consent.channel')}<select value={channel} onChange={event => setChannel(event.target.value as Channel)}>{channels.map(item => <option key={item} value={item}>{t(`contacts.channels.${item}`)}</option>)}</select></label>
      <label>{t('contacts.consent.status')}<select value={status} onChange={event => setStatus(event.target.value as 'granted' | 'revoked')}><option value="granted">{t('contacts.consent.granted')}</option><option value="revoked">{t('contacts.consent.revoked')}</option></select></label>
      <label>{t('contacts.consent.source')}<input required maxLength={100} value={source} onChange={event => setSource(event.target.value)} /></label>
      <button disabled={save.isPending || !source.trim()}>{t('contacts.consent.save')}</button>
      {save.error && <p role="alert">{errorMessage(save.error, t)}</p>}
    </form>}
  </section>
}
