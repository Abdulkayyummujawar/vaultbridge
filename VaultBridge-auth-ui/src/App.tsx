import { VaultBridgePortal } from './components/VaultBridgePortal';
import type { LoginValues, RegisterValues } from './components/VaultBridgePortal';

const API_BASE = '/api/v1';

/** Random base64 material: the server only stores these zero-knowledge blobs. */
function randomB64(bytes: number): string {
  const arr = new Uint8Array(bytes);
  crypto.getRandomValues(arr);
  let binary = '';
  arr.forEach((b) => {
    binary += String.fromCharCode(b);
  });
  return btoa(binary);
}

interface TokenPair {
  access_token: string;
  refresh_token: string;
}

async function postJson(path: string, body: unknown): Promise<TokenPair> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const message =
      (data as { error?: { message?: string } } | null)?.error?.message ??
      `Request failed (HTTP ${res.status})`;
    throw new Error(message);
  }
  return data as TokenPair;
}

function persistSession(pair: TokenPair): void {
  localStorage.setItem('access', pair.access_token);
  localStorage.setItem('refresh', pair.refresh_token);
}

export default function App() {
  const handleSignIn = async ({ email, password }: LoginValues) => {
    const pair = await postJson('/auth/login', { email, password });
    persistSession(pair);
    window.location.href = '/app';
  };

  const handleRegister = async ({ email, password }: RegisterValues) => {
    const pair = await postJson('/auth/register', {
      email,
      password,
      kdf_salt: randomB64(16),
      wrapped_master_key: randomB64(32),
      wrapped_master_key_nonce: randomB64(12),
    });
    persistSession(pair);
    window.location.href = '/app';
  };

  return (
    <div className="ie-stage-shell">
      <VaultBridgePortal onSignIn={handleSignIn} onRegister={handleRegister} />
    </div>
  );
}
