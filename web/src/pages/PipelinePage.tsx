import { useTranslation } from 'react-i18next'
import Board from '../pipeline/Board'
export default function PipelinePage() {
  const { t } = useTranslation()
  return <><h1>{t('pipeline.title')}</h1><Board /></>
}
