"use client";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import SettingsDialog from "@/components/settings-dialog";

function RouteDialog() {
  const params = useSearchParams();
  const router = useRouter();
  return <SettingsDialog initial={params.get("s") || "profile"} onClose={() => router.replace("/")} />;
}
export default function SettingsPage() {
  return (
    <Suspense>
      <RouteDialog />
    </Suspense>
  );
}
