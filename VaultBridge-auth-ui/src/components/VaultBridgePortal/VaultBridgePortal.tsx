"use client";

import { useEffect, useRef, useState, type CSSProperties, type FocusEvent, type FormEvent } from 'react';
import { EmeraldCurtainInfo } from './EmeraldCurtainInfo';
import { FloatingField } from './FloatingField';
import { MailIcon } from './Icons';
import type { AuthMode, VaultBridgePortalProps, LoginValues, RegisterValues } from './types';
import { validateFieldValue, type FieldValidationRule } from './validation';

type LoginField = keyof LoginValues;
type RegisterField = keyof RegisterValues;

const LOGIN_RULES: Record<LoginField, FieldValidationRule> = {
  email: { required: true, type: 'email' },
  password: { required: true, type: 'password' },
};

const REGISTER_RULES: Record<RegisterField, FieldValidationRule> = {
  email: { required: true, type: 'email' },
  password: { required: true, type: 'password', minLength: 12 },
};

/**
 * VaultBridge — Sign In / Register portal (Phase 1 authentication UI).
 *
 * Default submissions display simulated front-end preview notices until
 * `onSignIn` / `onRegister` handlers are connected.
 */
export function VaultBridgePortal({
  initialMode = 'login',
  onSignIn,
  onRegister,
  className,
}: VaultBridgePortalProps) {
  const [mode, setMode] = useState<AuthMode>(initialMode);

  const [loginValues, setLoginValues] = useState<LoginValues>({ email: '', password: '' });
  const [loginErrors, setLoginErrors] = useState<Partial<Record<LoginField, string>>>({});
  const [loginDirty, setLoginDirty] = useState<Partial<Record<LoginField, boolean>>>({});

  const [registerValues, setRegisterValues] = useState<RegisterValues>({
    email: '',
    password: '',
  });
  const [regErrors, setRegErrors] = useState<Partial<Record<RegisterField, string>>>({});
  const [regDirty, setRegDirty] = useState<Partial<Record<RegisterField, boolean>>>({});

  const [showLoginPw, setShowLoginPw] = useState(false);
  const [showRegPw, setShowRegPw] = useState(false);
  const [toastMessage, setToastMessage] = useState('');
  const [toastVisible, setToastVisible] = useState(false);

  const cardRef = useRef<HTMLElement | null>(null);
  const loginEmailRef = useRef<HTMLInputElement | null>(null);
  const loginPasswordRef = useRef<HTMLInputElement | null>(null);
  const regEmailRef = useRef<HTMLInputElement | null>(null);
  const regPasswordRef = useRef<HTMLInputElement | null>(null);
  const toastTimerRef = useRef<number | null>(null);
  const focusTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current);
      }
      if (focusTimerRef.current !== null) {
        window.clearTimeout(focusTimerRef.current);
      }
    };
  }, []);

  const showToast = (message: string) => {
    setToastMessage(message);
    setToastVisible(true);
    if (toastTimerRef.current !== null) {
      window.clearTimeout(toastTimerRef.current);
    }
    toastTimerRef.current = window.setTimeout(() => {
      setToastVisible(false);
    }, 3200);
  };

  const switchMode = (nextMode: AuthMode) => {
    if (nextMode === mode) return;
    const active = document.activeElement;
    const focusInsidePortal = Boolean(active && cardRef.current?.contains(active));
    if (focusInsidePortal && active instanceof HTMLElement) {
      active.blur();
    }

    setLoginErrors({});
    setLoginDirty({});
    setRegErrors({});
    setRegDirty({});
    setMode(nextMode);

    if (!focusInsidePortal && active && active !== document.body) return;
    if (focusTimerRef.current !== null) {
      window.clearTimeout(focusTimerRef.current);
    }
    const isReduced =
      typeof window !== 'undefined' &&
      (window.matchMedia('(prefers-reduced-motion: reduce)').matches ||
        window.matchMedia('(max-width: 720px)').matches);
    const delay = isReduced ? 20 : 950;
    focusTimerRef.current = window.setTimeout(() => {
      const target = nextMode === 'register' ? regEmailRef.current : loginEmailRef.current;
      target?.focus({ preventScroll: true });
    }, delay);
  };

  const shouldIgnoreBlur = (event: FocusEvent<HTMLInputElement>) => {
    const related = event.relatedTarget as HTMLElement | null;
    return Boolean(related?.closest('.switch-btn'));
  };

  const handleLoginChange = (field: LoginField, value: string) => {
    setLoginValues((prev) => ({ ...prev, [field]: value }));
    setLoginDirty((prev) => ({ ...prev, [field]: true }));
    if (loginErrors[field]) {
      setLoginErrors((prev) => ({
        ...prev,
        [field]: validateFieldValue(value, LOGIN_RULES[field]),
      }));
    }
  };

  const handleLoginBlur = (field: LoginField, event: FocusEvent<HTMLInputElement>) => {
    if (shouldIgnoreBlur(event) || !loginDirty[field]) return;
    setLoginErrors((prev) => ({
      ...prev,
      [field]: validateFieldValue(loginValues[field], LOGIN_RULES[field]),
    }));
  };

  const handleRegisterChange = (field: RegisterField, value: string) => {
    setRegisterValues((prev) => ({ ...prev, [field]: value }));
    setRegDirty((prev) => ({ ...prev, [field]: true }));
    if (regErrors[field]) {
      setRegErrors((prev) => ({
        ...prev,
        [field]: validateFieldValue(value, REGISTER_RULES[field]),
      }));
    }
  };

  const handleRegisterBlur = (field: RegisterField, event: FocusEvent<HTMLInputElement>) => {
    if (shouldIgnoreBlur(event) || !regDirty[field]) return;
    setRegErrors((prev) => ({
      ...prev,
      [field]: validateFieldValue(registerValues[field], REGISTER_RULES[field]),
    }));
  };

  const handleLoginSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const nextErrors: Partial<Record<LoginField, string>> = {
      email: validateFieldValue(loginValues.email, LOGIN_RULES.email),
      password: validateFieldValue(loginValues.password, LOGIN_RULES.password),
    };
    setLoginErrors(nextErrors);

    if (nextErrors.email || nextErrors.password) {
      const firstInvalid = nextErrors.email ? loginEmailRef.current : loginPasswordRef.current;
      firstInvalid?.focus();
      showToast('Please fill in the highlighted fields.');
      return;
    }

    const trimmedEmail = loginValues.email.trim();
    if (onSignIn) {
      try {
        await onSignIn({ email: trimmedEmail, password: loginValues.password });
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Sign in failed. Please try again.');
      }
      return;
    }
    showToast(`Demo preview: sign-in form validated for ${trimmedEmail} (no backend connected).`);
  };

  const handleRegisterSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const nextErrors: Partial<Record<RegisterField, string>> = {
      email: validateFieldValue(registerValues.email, REGISTER_RULES.email),
      password: validateFieldValue(registerValues.password, REGISTER_RULES.password),
    };
    setRegErrors(nextErrors);

    if (nextErrors.email || nextErrors.password) {
      const firstInvalid = nextErrors.email ? regEmailRef.current : regPasswordRef.current;
      firstInvalid?.focus();
      showToast('Please fill in all required fields accurately.');
      return;
    }

    const trimmedEmail = registerValues.email.trim();
    if (onRegister) {
      try {
        await onRegister({
          email: trimmedEmail,
          password: registerValues.password,
        });
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Registration failed. Please try again.');
      }
      return;
    }
    showToast(`Demo preview: registration validated for ${trimmedEmail} (no backend connected).`);
  };

  const isRegister = mode === 'register';

  return (
    <>
      <div className={className ? `border-shell ${className}` : 'border-shell'}>
        <main
          ref={cardRef}
          className={`auth-card${isRegister ? ' active' : ''}`}
          aria-label="VaultBridge authentication portal"
        >
          <div className="curved-shape" aria-hidden="true" />
          <div className="curved-shape2" aria-hidden="true" />

          {/* Sign In Pane */}
          <section className="form-box login" aria-label="Sign in" inert={isRegister}>
            <span className="eyebrow anim" style={{ '--D': 0, '--S': 17 } as CSSProperties}>
              VaultBridge · Secure Access
            </span>
            <h1 className="form-title anim" style={{ '--D': 1, '--S': 18 } as CSSProperties}>
              Sign In
            </h1>

            <form onSubmit={handleLoginSubmit} noValidate>
              <FloatingField
                inputRef={loginEmailRef}
                id="login-email"
                name="email"
                label="Email"
                type="email"
                value={loginValues.email}
                onChange={(v) => handleLoginChange('email', v)}
                onBlur={(e) => handleLoginBlur('email', e)}
                error={loginErrors.email}
                autoComplete="email"
                required
                icon={<MailIcon className="input-icon" />}
                staggerD={2}
                staggerS={19}
              />

              <FloatingField
                inputRef={loginPasswordRef}
                id="login-password"
                name="password"
                label="Password"
                value={loginValues.password}
                onChange={(v) => handleLoginChange('password', v)}
                onBlur={(e) => handleLoginBlur('password', e)}
                error={loginErrors.password}
                autoComplete="current-password"
                required
                showPasswordToggle
                isPasswordVisible={showLoginPw}
                onTogglePassword={() => setShowLoginPw((prev) => !prev)}
                staggerD={3}
                staggerS={20}
              />

              <button
                type="submit"
                className="btn-submit anim"
                style={{ '--D': 4, '--S': 21 } as CSSProperties}
              >
                Sign In
              </button>

              <p className="switch-row anim" style={{ '--D': 5, '--S': 22 } as CSSProperties}>
                Don&apos;t have an account?
                <button type="button" className="switch-btn" onClick={() => switchMode('register')}>
                  Sign Up
                </button>
              </p>
            </form>
          </section>

          <EmeraldCurtainInfo
            variant="login"
            badge="VaultBridge"
            heading={
              <>
                Welcome{' '}
                <br />
                <em>Back!</em>
              </>
            }
            copy="Sign in to your VaultBridge vault. Your files are decrypted only on your device."
            staggerOffset={[0, 1, 2]}
            isHidden={isRegister}
            onSwitch={switchMode}
          />

          {/* Register Pane */}
          <section className="form-box register" aria-label="Create account" inert={!isRegister}>
            <span className="eyebrow anim" style={{ '--D': 17, '--S': 0 } as CSSProperties}>
              VaultBridge · New Vault
            </span>
            <h1 className="form-title anim" style={{ '--D': 18, '--S': 1 } as CSSProperties}>
              Register
            </h1>

            <form onSubmit={handleRegisterSubmit} noValidate>
              <FloatingField
                inputRef={regEmailRef}
                id="reg-email"
                name="email"
                label="Email"
                type="email"
                value={registerValues.email}
                onChange={(v) => handleRegisterChange('email', v)}
                onBlur={(e) => handleRegisterBlur('email', e)}
                error={regErrors.email}
                autoComplete="email"
                required
                icon={<MailIcon className="input-icon" />}
                staggerD={19}
                staggerS={2}
              />

              <FloatingField
                inputRef={regPasswordRef}
                id="reg-password"
                name="password"
                label="Password"
                value={registerValues.password}
                onChange={(v) => handleRegisterChange('password', v)}
                onBlur={(e) => handleRegisterBlur('password', e)}
                error={regErrors.password}
                autoComplete="new-password"
                required
                minLength={12}
                showPasswordToggle
                isPasswordVisible={showRegPw}
                onTogglePassword={() => setShowRegPw((prev) => !prev)}
                staggerD={21}
                staggerS={4}
              />

              <button
                type="submit"
                className="btn-submit anim"
                style={{ '--D': 22, '--S': 5 } as CSSProperties}
              >
                Register
              </button>

              <p className="switch-row anim" style={{ '--D': 23, '--S': 6 } as CSSProperties}>
                Already have an account?
                <button type="button" className="switch-btn" onClick={() => switchMode('login')}>
                  Sign In
                </button>
              </p>
            </form>
          </section>

          <EmeraldCurtainInfo
            variant="register"
            badge="VaultBridge"
            heading={<em>Welcome!</em>}
            copy="Welcome to VaultBridge. Your files are encrypted on your device before upload. Keep your password and recovery key safe, because we cannot recover them for you."
            staggerOffset={[0, 1, 2]}
            isHidden={!isRegister}
            onSwitch={switchMode}
          />
        </main>
      </div>

      <div className={`ie-toast${toastVisible ? ' show' : ''}`} role="status" aria-live="polite">
        <span className="ie-toast-dot" aria-hidden="true" />
        <span>{toastMessage}</span>
      </div>
    </>
  );
}
