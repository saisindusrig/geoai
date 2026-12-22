import { Inter, JetBrains_Mono } from "next/font/google";

export const inter = Inter({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-inter",
  display: "swap",
});

export const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-jetbrains-mono",
  display: "swap",
});

/** Compatibility aliases pointing to MASTER.md Inter / JetBrains Mono fonts */
export const dmSans = inter;
export const ibmPlexSans = inter;
export const publicSans = inter;
export const geistMono = jetbrainsMono;
