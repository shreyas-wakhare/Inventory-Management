import { Suspense } from "react";
import { AssetUnitsView } from "@/features/asset-units";

export default function AssetUnitsPage() {
  return (
    <Suspense
      fallback={
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500">
          Loading serialized asset units...
        </div>
      }
    >
      <AssetUnitsView />
    </Suspense>
  );
}
