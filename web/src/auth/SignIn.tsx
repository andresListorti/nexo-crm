import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useAuth } from './AuthProvider'
import { errorMessage } from '../api/hooks'
export default function SignIn() {
  const { t } = useTranslation(); const auth = useAuth()
  const [token, setToken] = useState(''); const [error, setError] = useState<unknown>(); const [pending, setPending] = useState(false)
  return <main className="sign-in"><h1>{t('common.product')}</h1><form onSubmit={async event => {
    event.preventDefault(); setPending(true); setError(undefined)
    try { await auth.signIn(token); setToken('') } catch (err) { setError(err); setToken('') } finally { setPending(false) }
  }}><h2>{t('auth.signIn')}</h2>{auth.mode === 'dev' && <><p>{t('auth.instructions')}</p><label htmlFor="dev-token">{t('auth.devToken')}</label><textarea id="dev-token" value={token} onChange={event => setToken(event.target.value)} required autoComplete="off" spellCheck={false} /></>}{(error ?? auth.error) !== undefined && <p role="alert">{errorMessage(error ?? auth.error, t)}</p>}<button disabled={pending}>{t('auth.signIn')}</button></form></main>
}
