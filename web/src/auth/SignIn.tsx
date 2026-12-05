import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useAuth } from './AuthProvider'
import { errorMessage } from '../api/hooks'
import hero from '../assets/shallows-hero.webp'
export default function SignIn() {
  const { t } = useTranslation(); const auth = useAuth()
  const [wordmark, ...descriptor] = t('common.product').split(' ')
  const [token, setToken] = useState(''); const [error, setError] = useState<unknown>(); const [pending, setPending] = useState(false)
  return <main className="sign-in"><div className="sign-in-hero"><div className="sign-in-photo"><img src={hero} alt="" fetchPriority="high" /></div><h1 aria-label={t('common.product')}>{wordmark}{descriptor.length > 0 && <span className="sign-in-descriptor"> {descriptor.join(' ')}</span>}</h1></div><div className="sign-in-panel"><form onSubmit={async event => {
    event.preventDefault(); setPending(true); setError(undefined)
    try { await auth.signIn(token); setToken('') } catch (err) { setError(err); setToken('') } finally { setPending(false) }
  }}><h2>{t('auth.signIn')}</h2>{auth.mode === 'dev' && <><p>{t('auth.instructions')}</p><label htmlFor="dev-token">{t('auth.devToken')}</label><textarea id="dev-token" value={token} onChange={event => setToken(event.target.value)} required autoComplete="off" spellCheck={false} /></>}{(error ?? auth.error) !== undefined && <p role="alert">{errorMessage(error ?? auth.error, t)}</p>}<button disabled={pending}>{t('auth.signIn')}</button></form></div></main>
}
