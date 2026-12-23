import type { Metadata } from "next";
import ContactPageView from "@/components/contact/ContactPageView";
import "@/components/public/public-pages.css";

export const metadata: Metadata = {
  title: "Contact",
  description:
    "How to reach your StruvoCivil deployment administrator and find answers across the public Help Center, Walkthrough, and policy pages.",
};

export default function ContactPage() {
  return <ContactPageView />;
}
