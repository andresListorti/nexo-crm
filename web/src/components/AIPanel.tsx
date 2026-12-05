import { useTranslation } from 'react-i18next'
export default function AIPanel({ contactId }: { contactId: string }) { const { t } = useTranslation(); return <section aria-label={t('ai.title')} data-contact-id={contactId}><h1>{t('ai.title')}</h1></section> }
