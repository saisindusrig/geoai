import { DM_Sans, Geist_Mono, IBM_Plex_Sans } from "next/font/google";

export const dmSans = DM_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-dm-sans",
  display: "swap",
});

export const ibmPlexSans = IBM_Plex_Sans({
  subsets: ["latin"],
  weight: ["500", "600", "700"],
  variable: "--font-ibm-plex-sans",
  display: "swap",
});

export const geistMono = Geist_Mono({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-geist-mono",
  display: "swap",
});

/** @deprecated use `dmSans` */
export const inter = dmSans;

/** @deprecated use `dmSans` */
export const publicSans = dmSans;

/** @deprecated use `geistMono` */
export const jetbrainsMono = geistMono;
