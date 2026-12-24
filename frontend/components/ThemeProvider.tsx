"use client";

import { useEffect } from "react";
import { usePathname } from "next/navigation";
import { ThemeProvider as NextThemesProvider, useTheme } from "next-themes";
import { isMarketingThemePath } from "@/lib/theme";
import { useUserPreferences } from "@/lib/user-preferences";

const LEGACY_THEME_STORAGE_KEY = "planning-portal-theme";
const SYSTEM_THEME_STORAGE_KEY = "struvocivil-system-theme";

function SystemThemeSync({ isMarketing }: { isMarketing: boolean }) {
  const { theme, setTheme } = useTheme();
  const { preferences } = useUserPreferences();

  useEffect(() => {
    const lang = preferences.language || "en";
    if (document.documentElement.lang !== lang) {
      document.documentElement.lang = lang;
    }
  }, [preferences.language]);

  useEffect(() => {
    try {
      window.localStorage.removeItem(LEGACY_THEME_STORAGE_KEY);
    } catch {
      // Ignore storage errors in restricted browsing contexts.
    }
    if (theme !== "system") {
      setTheme("system");
    }
  }, [theme, setTheme]);

  useEffect(() => {
    const root = document.documentElement;
    if (isMarketing) {
      root.classList.remove("dark");
      root.classList.add("light");
      root.style.colorScheme = "light";
      return;
    }

    if (typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const next = mq.matches ? "dark" : "light";
      root.classList.remove("light", "dark");
      root.classList.add(next);
      root.style.colorScheme = next;
    };
    apply();
    if (typeof mq.addEventListener === "function") {
      mq.addEventListener("change", apply);
      return () => mq.removeEventListener("change", apply);
    }
    mq.addListener(apply);
    return () => mq.removeListener(apply);
  }, [isMarketing]);

  return null;
}

export default function ThemeProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isMarketing = isMarketingThemePath(pathname);

  return (
    <NextThemesProvider
      attribute="class"
      defaultTheme="system"
      forcedTheme={isMarketing ? "light" : undefined}
      enableSystem
      enableColorScheme
      storageKey={SYSTEM_THEME_STORAGE_KEY}
      disableTransitionOnChange
    >
      <SystemThemeSync isMarketing={isMarketing} />
      {children}
    </NextThemesProvider>
  );
}
