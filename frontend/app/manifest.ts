import type { MetadataRoute } from "next";
import { BRAND_NAME, SITE_DESCRIPTION } from "@/lib/brand";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: BRAND_NAME, short_name: BRAND_NAME, description: SITE_DESCRIPTION,
    start_url: "/", display: "standalone", background_color: "#18191C",
    theme_color: "#18191C",
    icons: [
      { src: "/brand/app-icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/brand/app-icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/brand/app-icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
