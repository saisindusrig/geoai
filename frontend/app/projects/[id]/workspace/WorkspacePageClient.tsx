"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { ProjectError } from "@/components/layout/ProjectHeader";
import StudioShell from "@/components/studio/StudioShell";
import { isValidStudioId } from "@/lib/studio-registry";

export default function WorkspacePage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();

  const projectId = Number(params.id);
  const isLocalSandbox = searchParams.get("local") === "1";
  const requestedStudio = searchParams.get("studio");
  const resolvedStudio = isValidStudioId(requestedStudio) ? requestedStudio : undefined;

  if (!Number.isSafeInteger(projectId) || projectId <= 0) {
    return (
      <ProjectError
        error="Invalid project ID."
        onRetry={() => router.push("/dashboard")}
      />
    );
  }

  return (
    <StudioShell
      projectId={projectId}
      initialStudio={resolvedStudio}
      isLocalSandbox={isLocalSandbox}
    />
  );
}
