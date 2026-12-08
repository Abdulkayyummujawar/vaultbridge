import type { CSSProperties, ReactNode } from 'react';
import type { AuthMode } from './types';

export interface EmeraldCurtainInfoProps {
  variant: AuthMode;
  badge: string;
  heading: ReactNode;
  copy: string;
  staggerOffset: [number, number, number];
  isHidden: boolean;
  onSwitch?: (mode: AuthMode) => void;
}

/** Editorial gold-and-emerald curtain copy panel. */
export function EmeraldCurtainInfo({
  variant,
  badge,
  heading,
  copy,
  staggerOffset,
  isHidden,
  onSwitch,
}: EmeraldCurtainInfoProps) {
  const isLogin = variant === 'login';
  const styleFor = (idx: number): CSSProperties =>
    (isLogin
      ? { '--D': staggerOffset[idx], '--S': 17 + staggerOffset[idx] }
      : { '--D': 17 + staggerOffset[idx], '--S': staggerOffset[idx] }) as CSSProperties;

  return (
    <aside className={`info-content ${variant}`} inert={isHidden}>
      <span className="gold-badge anim" style={styleFor(0)}>
        {badge}
      </span>
      <h2 className="gold-heading anim" style={styleFor(1)}>
        {heading}
      </h2>
      <p className="info-copy anim" style={styleFor(2)}>
        {copy}
      </p>

      {onSwitch ? (
        <div className="mobile-mode-tabs" role="tablist" aria-label="Authentication mode">
          <button
            type="button"
            role="tab"
            aria-selected={isLogin}
            className={`mobile-tab${isLogin ? ' is-active' : ''}`}
            onClick={() => onSwitch('login')}
          >
            Sign In
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={!isLogin}
            className={`mobile-tab${!isLogin ? ' is-active' : ''}`}
            onClick={() => onSwitch('register')}
          >
            Register
          </button>
        </div>
      ) : null}

      <svg
        className="mobile-diagonal-edge"
        viewBox="0 0 400 26"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <defs>
          <linearGradient id={`ieGoldEdge-${variant}`} x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#a87f24" stopOpacity="0.55" />
            <stop offset="45%" stopColor="#f6e6b4" stopOpacity="0.95" />
            <stop offset="100%" stopColor="#d4af37" stopOpacity="0.7" />
          </linearGradient>
        </defs>
        <polygon points="0,26 400,2 400,26" fill="#fdfcf9" />
        <polyline
          points="0,25.2 400,1.5"
          fill="none"
          stroke={`url(#ieGoldEdge-${variant})`}
          strokeWidth="2"
        />
      </svg>
    </aside>
  );
}
