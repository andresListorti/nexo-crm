import { useTranslation } from 'react-i18next'
export default function ContactsPage() { const { t } = useTranslation(); return <h1>{t('contacts.title')}</h1> }
