import { useDraggable } from '@dnd-kit/core'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import type { Deal, Stage } from '../api/types'

export default function DealCard({ deal, stages, canMove, pending, onMove }: {
  deal: Deal; stages: Stage[]; canMove: boolean; pending: boolean
  onMove: (id: string, stageKey: string) => void
}) {
  const { t, i18n } = useTranslation()
  const lang = i18n.resolvedLanguage?.startsWith('es') ? 'es' : 'en'
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, isDragging } = useDraggable({ id: deal.id, disabled: !canMove || pending })
  // API dates are calendar dates; construct locally to avoid shifting a day west of UTC.
  const close = deal.expected_close ? new Date(`${deal.expected_close}T00:00:00`) : null
  return <article ref={node => {
    setNodeRef(node)
    // CSSOM assignment is permitted by style-src 'self'; JSX style attributes are not.
    node?.style.setProperty('view-transition-name', `deal-${Array.from(deal.id, char => char.codePointAt(0)!.toString(16)).join('-')}`)
    node?.style.setProperty('view-transition-class', 'pipeline-deal')
  }} data-outcome={deal.outcome ?? undefined} className={`pipeline-card${isDragging ? ' pipeline-card-dragging' : ''}`} aria-label={deal.title}>
    <h3 aria-label={deal.title}>{canMove ? <button ref={setActivatorNodeRef} type="button" {...attributes} {...listeners} disabled={pending} className="pipeline-drag-handle" aria-label={t('pipeline.drag', { title: deal.title })}><span>{deal.title}</span><span className="pipeline-drag-caption">{t('pipeline.dragHandle')}</span></button> : deal.title}</h3>
    <Link to={`/contacts/${deal.contact_id}`}>{t('pipeline.viewContact')}</Link>
    <p className="pipeline-amount">{new Intl.NumberFormat(lang, { style: 'currency', currency: deal.currency }).format(deal.amount_cents / 100)}</p>
    {close && <p>{t('pipeline.expectedClose')}: <time dateTime={deal.expected_close!}>{new Intl.DateTimeFormat(lang).format(close)}</time></p>}
    {deal.outcome && <p className={`pipeline-badge pipeline-badge-${deal.outcome}`}>{t(`pipeline.${deal.outcome}`)}</p>}
    {canMove && <div className="pipeline-move-controls">
      <label>{t('pipeline.moveTo')}<select aria-label={t('pipeline.moveTo')} value={deal.stage_key} disabled={pending} onChange={e => onMove(deal.id, e.target.value)}>
        {stages.map(stage => <option key={stage.key} value={stage.key}>{stage.label[lang]}</option>)}
      </select></label>
    </div>}
  </article>
}

export function DealOverlay({ deal, stages }: { deal: Deal; stages: Stage[] }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.resolvedLanguage?.startsWith('es') ? 'es' : 'en'
  const close = deal.expected_close ? new Date(`${deal.expected_close}T00:00:00`) : null
  return <article className="pipeline-card pipeline-card-overlay" data-outcome={deal.outcome ?? undefined} aria-hidden="true">
    <h3>{deal.title}<span className="pipeline-drag-caption">{t('pipeline.dragHandle')}</span></h3>
    <span className="pipeline-overlay-contact">{t('pipeline.viewContact')}</span>
    <p className="pipeline-amount">{new Intl.NumberFormat(lang, { style: 'currency', currency: deal.currency }).format(deal.amount_cents / 100)}</p>
    {close && <p>{t('pipeline.expectedClose')}: <time dateTime={deal.expected_close!}>{new Intl.DateTimeFormat(lang).format(close)}</time></p>}
    {deal.outcome && <p className={`pipeline-badge pipeline-badge-${deal.outcome}`}>{t(`pipeline.${deal.outcome}`)}</p>}
    <div className="pipeline-move-controls"><div className="pipeline-overlay-move">{t('pipeline.moveTo')}<span>{stages.find(stage => stage.key === deal.stage_key)?.label[lang]}</span></div></div>
  </article>
}
