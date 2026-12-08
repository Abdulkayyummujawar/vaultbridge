export interface FieldValidationRule {
  required?: boolean;
  type?: 'text' | 'email' | 'password';
  minLength?: number;
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** Returns an inline validation message or an empty string when valid. */
export function validateFieldValue(value: string, rule: FieldValidationRule): string {
  if (rule.required && value.trim().length === 0) {
    return 'This field is required.';
  }
  if (rule.type === 'email' && value.trim().length > 0 && !EMAIL_PATTERN.test(value.trim())) {
    return 'Enter a valid email address.';
  }
  if (rule.minLength !== undefined && value.length > 0 && value.length < rule.minLength) {
    return `Must be at least ${rule.minLength} characters.`;
  }
  return '';
}
