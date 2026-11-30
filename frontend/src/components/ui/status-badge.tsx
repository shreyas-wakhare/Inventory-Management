import { cn } from "@/lib/utils";

type BadgeTone = "emerald" | "sky" | "amber" | "rose" | "slate" | "indigo";

const TONE_STYLES: Record<BadgeTone, string> = {
  emerald: "border-emerald-200 bg-emerald-50 text-emerald-800",
  sky: "border-sky-200 bg-sky-50 text-sky-800",
  amber: "border-amber-200 bg-amber-50 text-amber-800",
  rose: "border-rose-200 bg-rose-50 text-rose-800",
  slate: "border-slate-200 bg-slate-100 text-slate-700",
  indigo: "border-indigo-200 bg-indigo-50 text-indigo-800",
};

interface StatusBadgeProps {
  label: string;
  tone?: BadgeTone;
  className?: string;
}

export function StatusBadge({ label, tone = "slate", className }: StatusBadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium",
        TONE_STYLES[tone],
        className,
      )}
    >
      {label}
    </span>
  );
}

export function getProductTypeTone(productType: string): BadgeTone {
  return productType === "Asset" ? "indigo" : "sky";
}

export function getAssetStatusTone(status: string): BadgeTone {
  switch (status) {
    case "AVAILABLE":
      return "emerald";
    case "DELIVERED":
      return "amber";
    case "RETURNED":
      return "sky";
    case "MAINTENANCE":
      return "rose";
    default:
      return "slate";
  }
}

export function getStockStatusTone(status: string): BadgeTone {
  return status === "OPEN" ? "emerald" : "slate";
}

export function getDeliveryDestinationTone(destinationType: string): BadgeTone {
  return destinationType === "TO_PROJECT" ? "indigo" : "amber";
}

export function getCollectionSourceTone(sourceType: string): BadgeTone {
  return sourceType === "FROM_PROJECT" ? "sky" : "emerald";
}
