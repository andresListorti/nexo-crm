import { Outlet } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useAuth } from '../auth/AuthProvider'
import { errorMessage, usePack } from '../api/hooks'
import TransitionLink from './TransitionLink'
import { withViewTransition } from '../lib/viewTransition'
import { useReminderCount } from '../reminders/hooks'
import '../reminders/reminders.css'
export default function Shell() {
  const { t, i18n } = useTranslation(); const { signOut } = useAuth(); const pack = usePack()
  const lang = i18n.language.startsWith('es') ? 'es' : 'en'
  const count = useReminderCount().data?.open ?? 0
  return <div className="shell">
    <aside className="shell-rail">
      <strong className="shell-wordmark">{t('common.product')}</strong>
      <nav aria-label={t('nav.main')}>
        <TransitionLink to="/pipeline">{t('nav.pipeline')}</TransitionLink>
        <TransitionLink to="/contacts">{t('nav.contacts')}</TransitionLink>
        <TransitionLink to="/reminders" aria-label={count > 0 ? t('reminders.navWithCount', { count }) : t('nav.reminders')}>
          {t('nav.reminders')}{count > 0 && <span className="reminder-count" aria-hidden="true">{count}</span>}
        </TransitionLink>
      </nav>
    </aside>
    <header className="shell-toolbar">
      <span className="shell-pack">{pack.data?.name[lang]}</span>
      <button onClick={() => withViewTransition(() => { void i18n.changeLanguage(lang === 'en' ? 'es' : 'en') })}>{t('common.switchLanguage')}</button>
      <button onClick={() => signOut()}>{t('auth.signOut')}</button>
    </header>
    <main className="shell-main">{pack.error && <p role="alert">{errorMessage(pack.error, t)}</p>}<Outlet /></main>
  </div>
}
