export type AuthMode = 'login' | 'register';

export interface LoginValues {
  email: string;
  password: string;
}

export interface RegisterValues {
  email: string;
  password: string;
}

export interface VaultBridgePortalProps {
  /** Initial active mode on mount. Defaults to `'login'`. */
  initialMode?: AuthMode;
  /** Optional handler invoked when Sign In passes validation. */
  onSignIn?: (values: LoginValues) => void | Promise<void>;
  /** Optional handler invoked when Register passes validation. */
  onRegister?: (values: RegisterValues) => void | Promise<void>;
  /** Optional extra class name applied to the outer `.border-shell` container. */
  className?: string;
}
