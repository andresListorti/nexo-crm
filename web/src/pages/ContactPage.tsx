import { useTranslation } from 'react-i18next'
import { useParams } from 'react-router-dom'
import AIPanel from '../components/AIPanel'
export default function ContactPage() { const { t } = useTranslation(); const { id } = useParams(); return <><h1>{t('contact.title')}</h1>{id && <AIPanel contactId={id} />}</> }
