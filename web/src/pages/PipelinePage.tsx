import { useTranslation } from 'react-i18next'
import Board from '../pipeline/Board'
import PageHeader from '../layout/PageHeader'
export default function PipelinePage() {
  const { t } = useTranslation()
  return <><PageHeader title={t('pipeline.title')} /><Board /></>
}
