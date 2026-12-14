import { useState } from 'react'
import { useI18n } from '../i18n/I18nContext.jsx'

function EyeIcon({ className = 'h-5 w-5' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        d="M2.036 12.322a1 1 0 0 1 0-.644C3.423 7.51 7.36 4.5 12 4.5c4.638 0 8.573 3.007 9.963 7.178a1 1 0 0 1 0 .644C20.577 16.49 16.64 19.5 12 19.5c-4.638 0-8.573-3.007-9.964-7.178Z"
      />
      <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z" />
    </svg>
  )
}

function EyeOffIcon({ className = 'h-5 w-5' }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        d="M3.98 8.223A10.477 10.477 0 0 0 1.934 12c1.292 4.042 5.284 7.5 10.066 7.5 1.674 0 3.247-.39 4.652-1.084M6.228 6.228A10.451 10.451 0 0 1 12 4.5c4.756 0 8.773 3.477 9.963 7.872M9.878 9.878l4.242 4.242M9.878 9.878 6.228 6.228m3.65 3.65 7.072 7.072M6.228 6.228 3 3m13.542 13.542L21 21"
      />
    </svg>
  )
}

export default function PasswordInput({
  id,
  name,
  value,
  onChange,
  className = '',
  autoComplete,
  required = false,
  minLength,
  maxLength = 128,
  placeholder,
  ...rest
}) {
  const { t } = useI18n()
  const [visible, setVisible] = useState(false)
  const toggleLabel = visible ? t('login.hidePassword') : t('login.showPassword')

  return (
    <div className="relative">
      <input
        id={id}
        name={name}
        type={visible ? 'text' : 'password'}
        autoComplete={autoComplete}
        value={value}
        onChange={onChange}
        required={required}
        minLength={minLength}
        maxLength={maxLength}
        placeholder={placeholder}
        className={`${className} pr-11`}
        {...rest}
      />
      <button
        type="button"
        onClick={() => setVisible((v) => !v)}
        className="absolute inset-y-0 right-0 flex w-11 items-center justify-center rounded-r-xl text-crece-muted hover:text-crece-ink dark:text-zinc-400 dark:hover:text-zinc-100"
        aria-label={toggleLabel}
        aria-pressed={visible}
      >
        {visible ? <EyeOffIcon /> : <EyeIcon />}
      </button>
    </div>
  )
}
