import { useTranslation } from 'react-i18next'
import { errorMessage, useCan } from '../api/hooks'
import PageHeader from '../layout/PageHeader'
import TransitionLink from '../layout/TransitionLink'
import { useMarkDone, useReminderDigest, useReminders, useSnooze } from './hooks'
import '../components/ai/ai.css'
import './reminders.css'

export default function RemindersPage() {
  const { t, i18n } = useTranslation()
  const reminders = useReminders(); const digest = useReminderDigest()
  const done = useMarkDone(); const snooze = useSnooze(); const canWrite = useCan('reminders:write')
  const lang = i18n.language.startsWith('es') ? 'es' : 'en'
  const today = reminders.data?.today ?? ''
  // Date-only arithmetic stays independent of browser timezone and DST.
  const end = today ? new Date(Date.parse(`${today}T00:00:00Z`) + 7 * 86400000).toISOString().slice(0, 10) : ''
  const groups = [
    { key: 'overdue', items: reminders.data?.items.filter(item => item.due_on < today) ?? [] },
    { key: 'today', items: reminders.data?.items.filter(item => item.due_on === today) ?? [] },
    { key: 'upcoming', items: reminders.data?.items.filter(item => item.due_on > today && item.due_on <= end) ?? [] },
    { key: 'later', items: reminders.data?.items.filter(item => item.due_on > end) ?? [] },
  ]
  const dateFormat = new Intl.DateTimeFormat(lang, { dateStyle: 'medium', timeZone: 'UTC' })
  return <div className="reminders-page">
    <PageHeader title={t('nav.reminders')} />
    <div className="reminders-content">
      {[reminders.error, digest.error, done.error, snooze.error].filter(Boolean).map((error, index) => <p role="alert" key={index}>{errorMessage(error, t)}</p>)}
      {reminders.isPending && <p role="status">{t('reminders.loading')}</p>}
      {digest.data && <section className="ai-panel" aria-labelledby="reminder-digest-title">
        <h2 id="reminder-digest-title">{t('reminders.digestTitle')}</h2>
        <p className="ai-review-note">{t('reminders.digestNote')}</p>
        <p className="ai-output reminders-digest-body">{digest.data.body}</p>
      </section>}
      {reminders.data?.items.length === 0 && <p className="reminders-empty">{t('reminders.empty')}</p>}
      {groups.filter(group => group.items.length > 0).map(group => <section className={`reminders-group reminders-group-${group.key}`} key={group.key} aria-labelledby={`reminders-${group.key}`}>
        <h2 id={`reminders-${group.key}`}>{t(`reminders.${group.key}`)}</h2>
        <ul className="reminders-list">{group.items.map(item => <li className="reminder" key={item.id}>
          <div className="reminder-details">
            <h3>{item.label?.[lang] ?? t('reminders.taskDue')}</h3>
            {item.task_body && <p>{item.task_body}</p>}
            {item.contact && <TransitionLink to={`/contacts/${item.contact.id}`}>{item.deal?.title ?? item.contact.name}</TransitionLink>}
            <time dateTime={item.due_on}>{dateFormat.format(new Date(`${item.due_on}T00:00:00Z`))}</time>
          </div>
          {canWrite && <div className="reminder-actions">
            <button disabled={done.isPending || snooze.isPending} onClick={() => { snooze.reset(); done.mutate({ id: item.id }) }}>{t('reminders.done')}</button>
            <select aria-label={t('reminders.snooze')} value="" disabled={done.isPending || snooze.isPending} onChange={event => {
              const days = Number(event.target.value)
              if (days === 1 || days === 3 || days === 7) { done.reset(); snooze.mutate({ id: item.id, days }) }
            }}>
              <option value="" disabled>{t('reminders.snooze')}</option>
              <option value="1">{t('reminders.oneDay')}</option>
              <option value="3">{t('reminders.threeDays')}</option>
              <option value="7">{t('reminders.oneWeek')}</option>
            </select>
          </div>}
        </li>)}</ul>
      </section>)}
    </div>
  </div>
}
