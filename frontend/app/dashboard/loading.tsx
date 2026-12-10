import BrandLogo from "@/components/brand/BrandLogo";
import { ContentSkeleton } from "@/components/ui/loading-feedback";

export default function DashboardLoading() {
  return (
    <div className="space-y-4 p-4">
      <BrandLogo variant="icon" className="w-12 rounded-full" decorative />
      <ContentSkeleton label="Loading projects…" />
    </div>
  );
}
