import localFont from "next/font/local";

export const inter = localFont({
  src: [
    { path: "../public/fonts/Inter-Regular.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/Inter-Medium.woff2", weight: "500", style: "normal" },
    { path: "../public/fonts/Inter-SemiBold.woff2", weight: "600", style: "normal" },
    { path: "../public/fonts/Inter-Bold.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-inter",
  display: "swap",
});

export const jetbrainsMono = localFont({
  src: [
    { path: "../public/fonts/JetBrainsMono-Regular.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/JetBrainsMono-Medium.woff2", weight: "500", style: "normal" },
    { path: "../public/fonts/JetBrainsMono-SemiBold.woff2", weight: "600", style: "normal" },
    { path: "../public/fonts/JetBrainsMono-Bold.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-jetbrains-mono",
  display: "swap",
});

export const notoSans = localFont({
  src: [
    { path: "../public/fonts/NotoSans-Regular.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/NotoSans-Bold.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-noto-sans",
  display: "swap",
});

export const notoSansDevanagari = localFont({
  src: [
    { path: "../public/fonts/NotoSansDevanagari-Regular.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/NotoSansDevanagari-Bold.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-noto-devanagari",
  display: "swap",
});

export const notoSansTelugu = localFont({
  src: [
    { path: "../public/fonts/NotoSansTelugu-Regular.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/NotoSansTelugu-Bold.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-noto-telugu",
  display: "swap",
});

export const notoSansTamil = localFont({
  src: [
    { path: "../public/fonts/NotoSansTamil-Regular.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/NotoSansTamil-Bold.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-noto-tamil",
  display: "swap",
});

export const notoSansKannada = localFont({
  src: [
    { path: "../public/fonts/NotoSansKannada-Regular.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/NotoSansKannada-Bold.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-noto-kannada",
  display: "swap",
});

export const notoSansMalayalam = localFont({
  src: [
    { path: "../public/fonts/NotoSansMalayalam-Regular.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/NotoSansMalayalam-Bold.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-noto-malayalam",
  display: "swap",
});

export const notoSansGujarati = localFont({
  src: [
    { path: "../public/fonts/NotoSansGujarati-Regular.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/NotoSansGujarati-Bold.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-noto-gujarati",
  display: "swap",
});

export const notoSansBengali = localFont({
  src: [
    { path: "../public/fonts/NotoSansBengali-Regular.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/NotoSansBengali-Bold.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-noto-bengali",
  display: "swap",
});

export const notoSansGurmukhi = localFont({
  src: [
    { path: "../public/fonts/NotoSansGurmukhi-Regular.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/NotoSansGurmukhi-Bold.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-noto-gurmukhi",
  display: "swap",
});

export const indicFontVariables = [
  notoSans.variable,
  notoSansDevanagari.variable,
  notoSansTelugu.variable,
  notoSansTamil.variable,
  notoSansKannada.variable,
  notoSansMalayalam.variable,
  notoSansGujarati.variable,
  notoSansBengali.variable,
  notoSansGurmukhi.variable,
].join(" ");

/** Compatibility aliases pointing to MASTER.md Inter / JetBrains Mono fonts */
export const dmSans = inter;
export const ibmPlexSans = inter;
export const publicSans = inter;
export const geistMono = jetbrainsMono;
