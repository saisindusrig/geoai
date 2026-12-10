import { Suspense } from "react";
import AppLoading from "@/app/loading";
import LoginPageInner from "./LoginPageInner";

export default function LoginPage() {
  return (
    <Suspense fallback={<AppLoading />}>
      <LoginPageInner />
    </Suspense>
  );
}
