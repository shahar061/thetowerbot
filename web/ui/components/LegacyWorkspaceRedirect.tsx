"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export function LegacyWorkspaceRedirect({ destination }: { destination: string }): React.JSX.Element {
  const router = useRouter();
  useEffect(() => { router.replace(destination); }, [router, destination]);
  return <p role="status" className="p-6 text-sm text-muted-foreground">Opening page…</p>;
}
