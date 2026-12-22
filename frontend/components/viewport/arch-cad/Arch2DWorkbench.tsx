"use client";

import Studio2DWorkbench, {
  project3DModelToCadOps,
  type Studio2DWorkbenchProps,
} from "@/components/viewport/Studio2DWorkbench";

export { project3DModelToCadOps };

export type Arch2DWorkbenchProps = Omit<Studio2DWorkbenchProps, "studioId">;

export default function Arch2DWorkbench(props: Arch2DWorkbenchProps) {
  return <Studio2DWorkbench studioId="architecture" {...props} />;
}
