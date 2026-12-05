import { useTranslation } from 'react-i18next'
export default function PipelinePage() { const { t } = useTranslation(); return <h1>{t('pipeline.title')}</h1> }
