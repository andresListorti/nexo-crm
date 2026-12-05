import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './en.json'
import es from './es.json'
const saved = localStorage.getItem('nexo.lang')
const language = saved === 'en' || saved === 'es' ? saved : navigator.language.toLowerCase().startsWith('es') ? 'es' : 'en'
function sync(lang: string) { const value = lang.startsWith('es') ? 'es' : 'en'; document.documentElement.lang = value; localStorage.setItem('nexo.lang', value) }
i18n.on('languageChanged', sync)
void i18n.use(initReactI18next).init({ resources: { en: { translation: en }, es: { translation: es } }, lng: language, fallbackLng: 'en', interpolation: { escapeValue: false } })
sync(language)
export default i18n
