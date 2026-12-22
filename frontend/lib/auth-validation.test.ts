import { describe, expect, it } from "vitest";
import {
  isEmailVerificationError,
  isValidEmail,
  passwordStrength,
  validateRegistration,
} from "./auth-validation";

describe("auth-validation", () => {
  it("validates email addresses cleanly", () => {
    expect(isValidEmail("engineer@struvocivil.com")).toBe(true);
    expect(isValidEmail("  USER@Example.ORG ")).toBe(true);
    expect(isValidEmail("not-an-email")).toBe(false);
    expect(isValidEmail("a@b")).toBe(false);
    expect(isValidEmail("a b@example.com")).toBe(false);
  });

  it("scores password strength accurately", () => {
    expect(passwordStrength("short").score).toBe(0);
    expect(passwordStrength("abcdefgh").score).toBe(1);
    expect(passwordStrength("Abcdefgh").score).toBe(2);
    expect(passwordStrength("Abcdefg1").score).toBe(3);
    expect(passwordStrength("Abcdefg1!xyz").score).toBe(4);
  });

  it("enforces standard registration rules", () => {
    expect(
      validateRegistration({ name: "A", email: "a@b.co", password: "Password1", confirmPassword: "Password1" }),
    ).toMatch(/full name/i);
    expect(
      validateRegistration({ name: "Ada", email: "bad", password: "Password1", confirmPassword: "Password1" }),
    ).toMatch(/valid email/i);
    expect(
      validateRegistration({ name: "Ada", email: "a@b.co", password: "short", confirmPassword: "short" }),
    ).toMatch(/at least 8/i);
    expect(
      validateRegistration({ name: "Ada", email: "a@b.co", password: "Password1", confirmPassword: "Password2" }),
    ).toMatch(/do not match/i);
    expect(
      validateRegistration({ name: "Ada Lovelace", email: "ada@b.co", password: "Password1", confirmPassword: "Password1" }),
    ).toBeNull();
  });

  it("detects unverified email responses", () => {
    expect(isEmailVerificationError("Please verify your email address before signing in.")).toBe(true);
    expect(isEmailVerificationError("Access denied.")).toBe(false);
  });
});
