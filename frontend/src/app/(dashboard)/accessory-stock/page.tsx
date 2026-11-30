import { Suspense } from "react";
import { AccessoryStockView } from "@/features/accessory-stock";

export default function AccessoryStockPage() {
  return (
    <Suspense
      fallback={
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500">
          Loading accessory stock balances...
        </div>
      }
    >
      <AccessoryStockView />
    </Suspense>
  );
}
