"use client";

import { Suspense, useEffect } from "react";
import { useSearchParams } from "next/navigation";

function TripFrame() {
  const params = useSearchParams();
  const stay = params.get("stay");
  const src = stay ? `/reservation.html?stay=${encodeURIComponent(stay)}` : "/reservation.html";

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin) return;
      const data = event.data as { type?: string; stay?: string } | null;
      if (!data || typeof data.stay !== "string") return;
      if (data.type === "arbio-stay") {
        window.sessionStorage.setItem("arbio-stay", data.stay);
        window.history.replaceState(null, "", `/stay?stay=${encodeURIComponent(data.stay)}`);
        window.dispatchEvent(new CustomEvent("stay-changed", { detail: data.stay }));
      }
      if (data.type === "open-help") {
        window.dispatchEvent(new CustomEvent("open-help", { detail: { stay: data.stay } }));
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  return <iframe src={src} title="Your trip" className="block h-dvh w-full border-0 bg-white" />;
}

export default function StayPage() {
  return (
    <Suspense fallback={<p className="px-4 py-10 text-lg">Opening your trip…</p>}>
      <TripFrame />
    </Suspense>
  );
}
