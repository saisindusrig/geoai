"use client";

import { useEffect } from "react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { ProjectError } from "@/components/layout/ProjectHeader";
import StudioShell from "@/components/studio/StudioShell";
import { isValidStudioId } from "@/lib/studio-registry";

export default function StudioRoutePage() {
  const params = useParams<{ id: string; studioId: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();

  const projectId = Number(params.id);
  const rawStudioId = params.studioId;
  const isLocalSandbox = searchParams.get("local") === "1";
  const validStudio = isValidStudioId(rawStudioId);

  useEffect(() => {
    if (!validStudio && Number.isSafeInteger(projectId) && projectId > 0) {
      router.replace(`/projects/${projectId}/studios/architecture`);
    }
  }, [validStudio, projectId, router]);

  if (!Number.isSafeInteger(projectId) || projectId <= 0) {
    return (
      <ProjectError
        error="Invalid project ID."
        onRetry={() => router.push("/dashboard")}
      />
    );
  }

  if (!validStudio) {
    return null;
  }

  return (
    <StudioShell
      projectId={projectId}
      initialStudio={rawStudioId}
      isLocalSandbox={isLocalSandbox}
    />
  );
}
