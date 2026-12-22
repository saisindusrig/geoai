"use client";

import Link from "next/link";
import { ArrowRight, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";

export function DemoProjectLink({ variant = "button" }: { variant?: "button" | "text" }) {
  if (variant === "text") {
    return (
      <Link href="/projects/new" className="text-primary hover:underline">
        Start a project
      </Link>
    );
  }

  return (
    <Link href="/projects/new">
      <Button size="lg" variant="outline" className="gap-2 h-11 px-8">
        <Plus className="h-4 w-4" />
        Start a project
        <ArrowRight className="h-4 w-4" />
      </Button>
    </Link>
  );
}
