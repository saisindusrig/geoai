/** Pure client-side validation & password strength guidance for auth forms. */

export type PasswordStrength = {
  score: 0 | 1 | 2 | 3 | 4;
  label: "Too short" | "Weak" | "Fair" | "Good" | "Strong";
  checks: {
    length: boolean;
    upper: boolean;
    lower: boolean;
    number: boolean;
    symbol: boolean;
  };
};

const EMAIL_RE = /^[^@\s]{1,64}@[^@\s.]+\.[^@\s]{2,}$/;

export function isValidEmail(email: string): boolean {
  return EMAIL_RE.test(email.trim().toLowerCase());
}

export function passwordStrength(password: string): PasswordStrength {
  const checks = {
    length: password.length >= 8,
    upper: /[A-Z]/.test(password),
    lower: /[a-z]/.test(password),
    number: /\d/.test(password),
    symbol: /[^A-Za-z0-9]/.test(password),
  };
  if (password.length < 8) {
    return { score: 0, label: "Too short", checks };
  }
  const variety = [checks.upper, checks.lower, checks.number, checks.symbol].filter(Boolean).length;
  const bonus = password.length >= 12 ? 1 : 0;
  const raw = Math.min(4, Math.max(1, variety + bonus - (variety >= 3 && password.length < 12 ? 0 : 0)));
  if (raw <= 1) return { score: 1, label: "Weak", checks };
  if (raw === 2) return { score: 2, label: "Fair", checks };
  if (raw === 3) return { score: 3, label: "Good", checks };
  return { score: 4, label: "Strong", checks };
}

export type RegistrationInput = {
  name: string;
  email: string;
  password: string;
  confirmPassword: string;
};

export function validateRegistration(input: RegistrationInput): string | null {
  if (input.name.trim().length < 2) {
    return "Enter your full name (at least 2 characters).";
  }
  if (!isValidEmail(input.email)) {
    return "Enter a valid email address.";
  }
  if (input.password.length < 8) {
    return "Choose a password with at least 8 characters.";
  }
  if (input.password !== input.confirmPassword) {
    return "Passwords do not match.";
  }
  return null;
}

export function isEmailVerificationError(message: string): boolean {
  return /verify your email/i.test(message);
}
