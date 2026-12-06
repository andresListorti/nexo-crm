import { useEffect } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useAuth } from './auth/AuthProvider'
import SignIn from './auth/SignIn'
import Shell from './layout/Shell'
import PipelinePage from './pages/PipelinePage'
import ContactsPage from './pages/ContactsPage'
import ContactPage from './pages/ContactPage'
import RemindersPage from './reminders/RemindersPage'
export default function App() {
  const { status } = useAuth(); const { t } = useTranslation(); const queryClient = useQueryClient()
  useEffect(() => { if (status === 'signedOut') queryClient.clear() }, [status, queryClient])
  if (status === 'loading') return <p role="status">{t('common.loading')}</p>
  if (status === 'signedOut') return <SignIn />
  return <Routes><Route element={<Shell />}><Route index element={<Navigate to="/pipeline" replace />} /><Route path="pipeline" element={<PipelinePage />} /><Route path="contacts" element={<ContactsPage />} /><Route path="contacts/:id" element={<ContactPage />} /><Route path="reminders" element={<RemindersPage />} /><Route path="*" element={<h1>{t('errors.notFound')}</h1>} /></Route></Routes>
}
