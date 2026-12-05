import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import TransitionLink from '../layout/TransitionLink'
import PageHeader from '../layout/PageHeader'
import { useTranslation } from 'react-i18next'
import { useApi } from '../api/client'
import { errorMessage } from '../api/hooks'
import type { Contact, Page } from '../api/types'
import '../contacts/contacts.css'

function SearchBox({ q }: { q: string }) {
  const { t } = useTranslation()
  const [, setParams] = useSearchParams()
  const [draft, setDraft] = useState({ q, value: q })
  if (draft.q !== q) setDraft({ q, value: q })
  const search = draft.q === q ? draft.value : q
  useEffect(() => {
    if (search === q) return
    const timer = setTimeout(() => setParams({ q: search, offset: '0' }), 300)
    return () => clearTimeout(timer)
  }, [search, q, setParams])
  return <label className="contacts-search">{t('contacts.search')}<input type="search" value={search} onChange={event => setDraft({ q, value: event.target.value })} /></label>
}

export default function ContactsPage() {
  const { t } = useTranslation()
  const api = useApi()
  const [params, setParams] = useSearchParams()
  const q = params.get('q') || ''
  const rawOffset = Number(params.get('offset') || 0)
  const offset = Number.isSafeInteger(rawOffset) && rawOffset >= 0 ? rawOffset : 0
  const contacts = useQuery({ queryKey: ['contacts', q, offset], queryFn: () => api<Page<Contact>>('/api/v1/contacts', { query: { q: q || undefined, limit: 25, offset } }), retry: false })
  const total = contacts.data?.total ?? 0
  return <section className="contacts-page">
    <PageHeader title={t('contacts.title')} />
    <SearchBox q={q} />
    {contacts.isPending && <p role="status">{t('common.loading')}</p>}
    {contacts.error && <p role="alert">{errorMessage(contacts.error, t)}</p>}
    {contacts.data && <>
      <div className="contacts-table-wrap"><table><caption>{t('contacts.title')}</caption><thead><tr>{['name', 'email', 'phone', 'language'].map(key => <th scope="col" key={key}>{t(`contacts.${key}`)}</th>)}</tr></thead>
        <tbody>{contacts.data.items.map(contact => <tr key={contact.id}>
          <td><TransitionLink className="contact-name-link" to={`/contacts/${contact.id}`}>{contact.first_name} {contact.last_name}</TransitionLink></td><td>{contact.email || t('contacts.noValue')}</td><td>{contact.phone || t('contacts.noValue')}</td><td>{t(`contacts.languages.${contact.preferred_language}`)}</td>
        </tr>)}</tbody></table></div>
      {contacts.data.items.length === 0 && <p>{t('contacts.empty')}</p>}
      <div className="contacts-pagination">
        <button disabled={offset === 0 || contacts.isFetching} onClick={() => setParams({ q, offset: String(Math.max(0, offset - 25)) })}>{t('contacts.previous')}</button>
        <span role="status">{t('contacts.range', { start: contacts.data.items.length ? offset + 1 : 0, end: Math.min(offset + contacts.data.items.length, total), total })}</span>
        <button disabled={offset + 25 >= total || contacts.isFetching} onClick={() => setParams({ q, offset: String(offset + 25) })}>{t('contacts.next')}</button>
      </div>
    </>}
  </section>
}
