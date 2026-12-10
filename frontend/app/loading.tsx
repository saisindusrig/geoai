import BrandLogo from "@/components/brand/BrandLogo";
export default function AppLoading() {
 return <div role="status" className="flex min-h-[40vh] flex-1 flex-col items-center justify-center gap-4 p-8">
  <BrandLogo variant="icon" className="w-16 rounded-full" decorative />
  <p className="text-sm text-muted-foreground">Loading StruvoCivil…</p>
 </div>;
}
