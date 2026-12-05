import { NavLink, Outlet } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useAuth } from '../auth/AuthProvider'
import { errorMessage, usePack } from '../api/hooks'
export default function Shell() {
  const { t, i18n } = useTranslation(); const { signOut } = useAuth(); const pack = usePack()
  const lang = i18n.language.startsWith('es') ? 'es' : 'en'
  return <div className="shell"><header><strong>{t('common.product')}</strong><span>{pack.data?.name[lang]}</span><button onClick={() => void i18n.changeLanguage(lang === 'en' ? 'es' : 'en')}>{t('common.switchLanguage')}</button><button onClick={() => signOut()}>{t('auth.signOut')}</button></header><nav aria-label={t('nav.main')}><NavLink to="/pipeline">{t('nav.pipeline')}</NavLink><NavLink to="/contacts">{t('nav.contacts')}</NavLink></nav><main>{pack.error && <p role="alert">{errorMessage(pack.error, t)}</p>}<Outlet /></main></div>
}
