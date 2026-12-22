import { notFound, redirect } from "next/navigation";
import {
  ExamplesTopic,
  UnitsMoneyPricesTopic,
  UploadingFilesTopic,
  WhatYouCanBuildTopic,
} from "@/components/help/topics/HelpTopicsCore";
import {
  ControlsTopic,
  DownloadsTopic,
  EngineersTopic,
  FaqTopic,
  StatusesTopic,
} from "@/components/help/topics/HelpTopicsReference";
import { HELP_TOPICS, type HelpTopicSlug } from "@/lib/help-topics";

export function generateStaticParams() {
  return HELP_TOPICS.filter((t) => t.slug !== "quick-start").map((t) => ({
    topic: t.slug,
  }));
}

export default async function HelpTopicPage({
  params,
}: {
  params: Promise<{ topic: string }>;
}) {
  const { topic } = await params;
  if (topic === "quick-start") {
    redirect("/help");
  }

  switch (topic as HelpTopicSlug) {
    case "what-you-can-build":
      return <WhatYouCanBuildTopic />;
    case "examples":
      return <ExamplesTopic />;
    case "uploading-files":
      return <UploadingFilesTopic />;
    case "units-money-prices":
      return <UnitsMoneyPricesTopic />;
    case "statuses":
      return <StatusesTopic />;
    case "downloads":
      return <DownloadsTopic />;
    case "controls":
      return <ControlsTopic />;
    case "faq":
      return <FaqTopic />;
    case "engineers":
      return <EngineersTopic />;
    default:
      notFound();
  }
}
