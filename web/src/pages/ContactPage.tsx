import { useTranslation } from 'react-i18next'
import { useParams } from 'react-router-dom'
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { useApi } from '../api/client'
import { errorMessage, useCan, usePack } from '../api/hooks'
import type { Contact, Deal, Page } from '../api/types'
import AIPanel from '../components/AIPanel'
import ConsentCard from '../contacts/ConsentCard'
import Timeline from '../contacts/Timeline'
import PageHeader from '../layout/PageHeader'
import '../contacts/contacts.css'

function ContactDeals({ contactId }: { contactId: string }) {
  const api = useApi()
  const { t, i18n } = useTranslation()
  const pack = usePack()
  const canRead = useCan('deals:read')
  const deals = useInfiniteQuery({ queryKey: ['contact-deals', contactId], initialPageParam: 0, queryFn: ({ pageParam }) => api<Page<Deal>>('/api/v1/deals', { query: { contact_id: contactId, limit: 25, offset: pageParam } }), getNextPageParam: (last, pages) => {
    const count = pages.reduce((sum, page) => sum + page.items.length, 0)
    return last.items.length && count < last.total ? count : undefined
  }, enabled: canRead, retry: false })
  if (!canRead) return null
  const lang = i18n.resolvedLanguage === 'es' ? 'es' : 'en'
  return <section className="contacts-card" aria-label={t('contacts.deals')}><h2>{t('contacts.deals')}</h2>
    {deals.isPending && <p role="status">{t('common.loading')}</p>}
    {deals.error && <p role="alert">{errorMessage(deals.error, t)}</p>}
    {deals.data && <>{deals.data.pages[0].total === 0 && <p>{t('contacts.noDeals')}</p>}<ul className="contact-deals">{deals.data.pages.flatMap(page => page.items).map(deal => <li key={deal.id}>
      <span className="contact-deal-title">{deal.title}</span>
      <span className="contact-deal-meta"><span className="contact-deal-amount">{new Intl.NumberFormat(lang, { style: 'currency', currency: deal.currency }).format(deal.amount_cents / 100)}</span>{pack.data?.pipeline.find(stage => stage.key === deal.stage_key)?.label[lang]}</span>
    </li>)}</ul></>}
    {deals.hasNextPage && <button disabled={deals.isFetchingNextPage} onClick={() => void deals.fetchNextPage()}>{t('contacts.loadMore')}</button>}
  </section>
}

export default function ContactPage() {
  const { t, i18n } = useTranslation()
  const { id } = useParams()
  const api = useApi()
  const pack = usePack()
  const contact = useQuery({ queryKey: ['contact', id], queryFn: () => api<Contact>(`/api/v1/contacts/${id}`), enabled: Boolean(id), retry: false })
  const lang = i18n.resolvedLanguage === 'es' ? 'es' : 'en'
  if (!id) return <p role="alert">{t('errors.notFound')}</p>
  if (contact.isPending) return <p role="status">{t('common.loading')}</p>
  if (contact.error) return <p role="alert">{errorMessage(contact.error, t)}</p>
  const data = contact.data
  return <div className="contacts-page contact-page" key={id}>
    <div className="contact-layout">
      <div className="contact-identity">
        <PageHeader title={`${data.first_name} ${data.last_name}`} />
        <dl className="contacts-details">
          <dt>{t('contacts.email')}</dt><dd>{data.email || t('contacts.noValue')}</dd>
          <dt>{t('contacts.phone')}</dt><dd>{data.phone || t('contacts.noValue')}</dd>
          <dt>{t('contacts.language')}</dt><dd>{t(`contacts.languages.${data.preferred_language}`)}</dd>
          {pack.data?.fields.contact.map(field => {
            const value = data.custom[field.key]
            const date = field.type === 'date' && typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(value) : null
            const display = value == null ? t('contacts.noValue') : typeof value === 'boolean' ? t(value ? 'contacts.yes' : 'contacts.no') : date && !Number.isNaN(date.getTime()) ? new Intl.DateTimeFormat(lang, { timeZone: 'UTC' }).format(date) : typeof value === 'object' ? JSON.stringify(value) : String(value)
            return <div key={field.key}><dt>{field.label[lang]}</dt><dd>{display}</dd></div>
          })}
        </dl>
        {pack.error && <p role="alert">{errorMessage(pack.error, t)}</p>}
        <ContactDeals contactId={id} />
        <ConsentCard contactId={id} />
      </div>
      <div className="contact-history">
        <Timeline contactId={id} />
        <AIPanel contactId={id} />
      </div>
    </div>
  </div>
}
