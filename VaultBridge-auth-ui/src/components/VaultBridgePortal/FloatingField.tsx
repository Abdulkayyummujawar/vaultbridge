import type { CSSProperties, FocusEvent, ReactNode, Ref } from 'react';
import { AlertCircleIcon, EyeClosedIcon, EyeOpenIcon } from './Icons';

export interface FloatingFieldProps {
  id: string;
  name: string;
  label: string;
  type?: 'text' | 'email' | 'password';
  value: string;
  onChange: (value: string) => void;
  onBlur?: (event: FocusEvent<HTMLInputElement>) => void;
  autoComplete?: string;
  required?: boolean;
  minLength?: number;
  icon?: ReactNode;
  showPasswordToggle?: boolean;
  isPasswordVisible?: boolean;
  onTogglePassword?: () => void;
  error?: string;
  staggerD: number;
  staggerS: number;
  inputRef?: Ref<HTMLInputElement>;
}

/** Underlined floating-label input with trailing icon or password toggle and error slot. */
export function FloatingField({
  id,
  name,
  label,
  type = 'text',
  value,
  onChange,
  onBlur,
  autoComplete,
  required,
  minLength,
  icon,
  showPasswordToggle = false,
  isPasswordVisible = false,
  onTogglePassword,
  error = '',
  staggerD,
  staggerS,
  inputRef,
}: FloatingFieldProps) {
  const errorId = `${id}-error`;
  const resolvedType = showPasswordToggle ? (isPasswordVisible ? 'text' : 'password') : type;
  const hasError = error.length > 0;
  const staggerStyle = { '--D': staggerD, '--S': staggerS } as CSSProperties;

  return (
    <div className="field-group anim" style={staggerStyle}>
      <div className="input-box">
        <input
          ref={inputRef}
          id={id}
          name={name}
          type={resolvedType}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onBlur={onBlur}
          placeholder=" "
          autoComplete={autoComplete}
          required={required}
          minLength={minLength}
          aria-invalid={hasError ? 'true' : undefined}
          aria-describedby={errorId}
        />
        <label htmlFor={id}>{label}</label>
        {showPasswordToggle ? (
          <button
            type="button"
            className="toggle-pw"
            onClick={onTogglePassword}
            aria-label={isPasswordVisible ? 'Hide password' : 'Show password'}
            aria-pressed={isPasswordVisible}
          >
            {isPasswordVisible ? <EyeClosedIcon /> : <EyeOpenIcon />}
          </button>
        ) : (
          icon
        )}
      </div>

      <div className={`field-error${hasError ? ' is-visible' : ''}`} id={errorId} role="alert">
        {hasError ? <AlertCircleIcon /> : null}
        <span>{error}</span>
      </div>
    </div>
  );
}
