import BrandLogo from "@/components/brand/BrandLogo";
import { ContentSkeleton } from "@/components/ui/loading-feedback";

export default function DashboardLoading() {
  return (
    <div className="space-y-4 p-4">
      <BrandLogo variant="icon" animate="loading" className="w-16" decorative />
      <ContentSkeleton label="Loading projects…" />
    </div>
  );
}
