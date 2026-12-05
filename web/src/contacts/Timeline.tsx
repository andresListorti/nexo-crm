import { useState } from 'react'
import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useApi } from '../api/client'
import { errorMessage, useCan } from '../api/hooks'
import type { Activity, Page } from '../api/types'

export default function Timeline({ contactId }: { contactId: string }) {
  const { t, i18n } = useTranslation()
  const api = useApi()
  const client = useQueryClient()
  const canWrite = useCan('contacts:write')
  const [body, setBody] = useState('')
  const timeline = useInfiniteQuery({ queryKey: ['timeline', contactId], initialPageParam: 0,
    queryFn: ({ pageParam }) => api<Page<Activity>>(`/api/v1/contacts/${contactId}/timeline`, { query: { limit: 25, offset: pageParam } }),
    getNextPageParam: (last, pages) => {
      const count = pages.reduce((sum, page) => sum + page.items.length, 0)
      return last.items.length && count < last.total ? count : undefined
    }, retry: false })
  const addNote = useMutation({ mutationFn: () => api<Activity>('/api/v1/activities', { method: 'POST', body: { type: 'note', contact_id: contactId, body: body.trim() } }), onSuccess: async () => {
    setBody('')
    await client.invalidateQueries({ queryKey: ['timeline', contactId] })
  } })
  const activities = [...new Map(timeline.data?.pages.flatMap(page => page.items).map(activity => [activity.id, activity]) ?? []).values()].sort((a, b) => b.created_at.localeCompare(a.created_at))
  return <section className="contacts-card" aria-label={t('contacts.timeline.title')}>
    <h2>{t('contacts.timeline.title')}</h2>
    {timeline.isPending && <p role="status">{t('common.loading')}</p>}
    {timeline.error && <p role="alert">{errorMessage(timeline.error, t)}</p>}
    {timeline.data && <>{activities.length === 0 && <p>{t('contacts.timeline.empty')}</p>}
      <ol className="contacts-timeline" aria-label={t('contacts.timeline.title')}>{activities.map(activity => <li key={activity.id} data-activity-type={activity.type}>
        <span>{t(`contacts.activityTypes.${activity.type}`)}</span>{' '}<time dateTime={activity.created_at}>{new Intl.DateTimeFormat(i18n.resolvedLanguage, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(activity.created_at))}</time>
        {activity.consent_warning && <span className="contacts-warning">{t('contacts.timeline.warning')}</span>}
        <p className="contacts-note">{activity.body}</p>
      </li>)}</ol>
      {timeline.hasNextPage && <button disabled={timeline.isFetchingNextPage} onClick={() => void timeline.fetchNextPage()}>{t('contacts.loadMore')}</button>}
    </>}
    {canWrite && <form aria-label={t('contacts.timeline.add')} onSubmit={event => { event.preventDefault(); if (body.trim() && !addNote.isPending) addNote.mutate() }}>
      <label>{t('contacts.timeline.note')}<textarea required maxLength={10000} value={body} onChange={event => setBody(event.target.value)} /></label>
      <button disabled={addNote.isPending || !body.trim()}>{t('contacts.timeline.add')}</button>
      {addNote.error && <p role="alert">{errorMessage(addNote.error, t)}</p>}
    </form>}
  </section>
}
